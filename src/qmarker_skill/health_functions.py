from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .deep_research import parse_source_records
from .evidence_attribution import canonical_compound_key
from .input_parser import load_project, record_list
from .research_potential import assess_research_potential
from .utils import QMarkerError, dump_json, load_yaml, resolve_config, write_csv


FUNCTION_EVIDENCE_ROLES = {
    "compound_direct_function_evidence",
    "standardized_extract_direct_function_evidence",
    "plant_extract_direct_function_evidence",
    "mechanism_support_only",
    "indirect_or_extrapolated",
}
DIRECT_ROLE_OBJECT = {
    "compound_direct_function_evidence": "compound",
    "standardized_extract_direct_function_evidence": "standardized_extract",
    "plant_extract_direct_function_evidence": "plant_extract",
}
MECHANISM_ROLES = {
    "mechanism_support_only",
    "supporting_mechanism",
    "mechanism_only",
    "auxiliary_mechanism",
}
INDIRECT_ROLES = {"indirect_or_extrapolated"}
DIRECT_FUNCTION_LEVELS = {
    "systematic_review",
    "meta_analysis",
    "randomized_controlled_trial",
    "controlled_human_trial",
    "human_clinical",
    "human_observational",
    "observational_human",
    "animal",
}
LOW_ONLY_LEVELS = {
    "network_pharmacology",
    "molecular_docking",
    "database_prediction",
    "cell",
    "biochemical",
}
COMPLETE_NO_MATCH = {"searched_no_eligible_match", "complete_no_eligible_match"}
MATRIX_FIELDS = [
    "compound_name",
    "candidate_or_extract",
    "function_id",
    "official_function_name",
    "research_signal_state",
    "health_function_support_state",
    "regulatory_route_support_state",
    "match_state",
    "research_status",
    "evidence_level",
    "direct_evidence_count",
    "supporting_mechanisms",
    "key_sources",
    "limitations",
    "function_score",
    "research_potential_level",
    "research_potential_score",
    "research_potential_dimensions",
    "evidence_stage",
    "evidence_consistency",
    "compound_direct_support",
    "compound_specific_secondary_support",
    "extract_level_support",
    "class_level_support",
    "mechanism_support",
    "direct_compound_studies",
    "extract_background_studies",
    "class_background_studies",
    "mechanism_only_studies",
    "misattributed_records_removed",
    "positive_evidence_count",
    "null_evidence_count",
    "negative_evidence_count",
    "contradictory_evidence_count",
    "highest_evidence_level",
    "highest_direct_evidence_level",
    "highest_background_evidence_level",
    "research_rationale",
    "key_findings",
    "main_uncertainties",
    "recommended_next_experiment",
    "recommended_experiment_design",
    "function_recommendation",
    "claim_readiness",
]


def load_research_scope(project: str | Path) -> dict[str, Any]:
    raw = load_yaml(resolve_config(Path(project).resolve(), "research_scope.yaml"))
    scope = raw.get("research_scope", raw)
    functions = scope.get("functions") or []
    required_search_fields = {
        "search_terms_zh",
        "search_terms_en",
        "endpoint_terms",
        "model_terms",
        "exclusion_terms",
    }
    if (
        scope.get("mode") != "fixed_health_function_allowlist"
        or scope.get("scope_version") != "user_defined_24_functions"
        or scope.get("allow_other_health_functions") is not False
        or len(functions) != 24
        or any(not required_search_fields <= set(item) for item in functions)
    ):
        raise QMarkerError(
            "research_scope.yaml must contain the fixed 24-function allowlist and search vocabulary."
        )
    return scope


def _lookup(scope: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in scope["functions"]:
        for term in [
            item["function_id"],
            item["official_function_name"],
            *(item.get("aliases") or []),
        ]:
            result[str(term).strip().casefold()] = item
    return result


def function_for_row(
    row: dict[str, Any], scope: dict[str, Any]
) -> dict[str, Any] | None:
    lookup = _lookup(scope)
    for field in (
        "function_id",
        "official_function_name",
        "health_direction",
        "target_function_or_claim",
    ):
        value = str(row.get(field) or "").strip().casefold()
        if value in lookup:
            return lookup[value]
    return None


def _source(row: dict[str, Any]) -> str:
    return str(
        row.get("url")
        or row.get("source_url")
        or row.get("doi")
        or row.get("source_id")
        or row.get("study_id")
        or ""
    )


def _positive_finding(row: dict[str, Any]) -> bool:
    direction = str(row.get("finding_direction") or "").strip().lower()
    if direction == "positive":
        return True
    return not direction and "SYNTHETIC" in _source(row).upper()


def _role(row: dict[str, Any]) -> str:
    role = str(row.get("function_evidence_role") or "").strip().lower()
    if role in FUNCTION_EVIDENCE_ROLES or role in MECHANISM_ROLES:
        return role
    topic = str(row.get("topic") or "").strip().lower()
    if topic in {"mechanism", "pathway", "target"}:
        return "mechanism_support_only"
    return "unclassified"


def _object_type(row: dict[str, Any]) -> str:
    value = str(row.get("evidence_object_type") or "").strip().lower()
    if value:
        return {
            "isolated_compound": "compound",
            "single_compound": "compound",
            "monomer": "compound",
            "whole_extract": "plant_extract",
        }.get(value, value)
    role = _role(row)
    return DIRECT_ROLE_OBJECT.get(role, "")


def _function_endpoint_present(row: dict[str, Any]) -> bool:
    return bool(
        str(
            row.get("function_endpoint")
            or row.get("endpoint")
            or row.get("primary_endpoint")
            or ""
        ).strip()
    )


def is_direct_function_evidence(
    row: dict[str, Any],
    *,
    object_type: str,
    compound_keys: set[str] | None = None,
) -> bool:
    role = _role(row)
    expected_role = {
        "compound": "compound_direct_function_evidence",
        "plant_extract": "plant_extract_direct_function_evidence",
        "standardized_extract": "standardized_extract_direct_function_evidence",
    }.get(object_type)
    if role != expected_role or _object_type(row) != object_type:
        return False
    if object_type == "compound" and compound_keys is not None:
        if canonical_compound_key(row.get("compound_name")) not in {
            canonical_compound_key(item) for item in compound_keys
        }:
            return False
    if str(row.get("directness") or "").strip().lower() != "direct":
        return False
    if str(row.get("appraisal_status") or "usable_with_caution") not in {
        "ready",
        "usable_with_caution",
    }:
        return False
    level = str(row.get("evidence_level") or row.get("evidence_type") or "").lower()
    if level not in DIRECT_FUNCTION_LEVELS or level in LOW_ONLY_LEVELS:
        return False
    if level in {"systematic_review", "meta_analysis"} or "review" in str(
        row.get("study_design") or ""
    ).lower():
        return False
    dose = str(
        row.get("dose_exposure")
        or row.get("dose_or_concentration")
        or row.get("concentration")
        or ""
    ).strip()
    if not dose or dose.lower() in {
        "not_reported",
        "not_applicable",
        "未报告",
        "不适用",
    }:
        return False
    return bool(_source(row) and _function_endpoint_present(row))


def _quality(row: dict[str, Any]) -> float:
    try:
        value = float(row.get("quality_score") or 0)
    except (TypeError, ValueError):
        value = 0
    if value == 0:
        value = {
            "systematic_review": 9.2,
            "meta_analysis": 9.0,
            "randomized_controlled_trial": 8.8,
            "controlled_human_trial": 7.8,
            "human_clinical": 7.5,
            "human_observational": 6.2,
            "observational_human": 6.2,
            "animal": 4.8,
            "cell": 0.0,
            "biochemical": 0.0,
            "network_pharmacology": 0.0,
            "molecular_docking": 0.0,
            "database_prediction": 0.0,
        }.get(str(row.get("evidence_level") or row.get("evidence_type") or ""), 0.0)
    elif value <= 1:
        value *= 10
    return max(0.0, min(10.0, value))


def _structured_source_field(value: Any) -> bool:
    if isinstance(value, list):
        return all(isinstance(item, dict) for item in value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return False
        return isinstance(parsed, list) and all(isinstance(item, dict) for item in parsed)
    return False


def complete_negative_search(
    row: dict[str, Any],
    *,
    require_ledger: bool = False,
    valid_search_run_ids: set[str] | None = None,
) -> bool:
    status = str(row.get("search_status") or row.get("status") or "").strip().lower()
    required = (
        "query",
        "database_or_search_engine",
        "searched_at",
        "results_screened",
        "excluded_sources",
    )
    try:
        screened = int(row.get("results_screened"))
    except (TypeError, ValueError):
        return False
    complete = (
        status in COMPLETE_NO_MATCH
        and screened >= 0
        and all(row.get(field) not in (None, "") for field in required)
        and _structured_source_field(row.get("included_sources"))
    )
    if require_ledger:
        return complete and str(row.get("search_run_id") or "") in (
            valid_search_run_ids or set()
        )
    return complete


def _searches_for_function(
    searches: list[dict[str, Any]], function: dict[str, Any]
) -> list[dict[str, Any]]:
    function_id = function["function_id"]

    def includes(value: Any) -> bool:
        if isinstance(value, list):
            return function_id in {str(item).strip().upper() for item in value}
        text = str(value or "").strip()
        if not text:
            return False
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            parsed = [item.strip() for item in text.replace(";", ",").split(",")]
        if not isinstance(parsed, list):
            parsed = [parsed]
        return function_id in {str(item).strip().upper() for item in parsed}

    return [
        row
        for row in searches
        if str(row.get("function_id") or "").strip().upper()
        == function_id
        or str(row.get("official_function_name") or "").strip()
        == function["official_function_name"]
        or includes(row.get("screened_function_ids"))
    ]


def _matrix_record(
    *,
    name: str,
    candidate_or_extract: str,
    function: dict[str, Any],
    linked: list[dict[str, Any]],
    searches: list[dict[str, Any]],
    object_type: str,
    compound_keys: set[str] | None,
    prioritized: bool,
    extract_background: list[dict[str, Any]] | None = None,
    require_search_ledger: bool = False,
    valid_search_run_ids: set[str] | None = None,
) -> dict[str, Any]:
    extract_background = extract_background or []
    direct_all = [
        row
        for row in linked
        if is_direct_function_evidence(
            row, object_type=object_type, compound_keys=compound_keys
        )
    ]
    direct = [
        row
        for row in direct_all
        if _positive_finding(row)
    ]
    mechanisms = [
        row
        for row in linked
        if _role(row) in MECHANISM_ROLES and _source(row)
    ]
    indirect = [
        row
        for row in linked
        if _role(row) in INDIRECT_ROLES
        or str(row.get("directness") or "").lower() == "indirect"
        or str(row.get("evidence_level") or row.get("evidence_type") or "").lower()
        in LOW_ONLY_LEVELS
    ]
    def explicitly_no_signal(row: dict[str, Any]) -> bool:
        exact = str(row.get("function_id") or "").strip().upper() == function["function_id"]
        value = row.get("no_signal_function_ids")
        if isinstance(value, list):
            no_signal = {str(item).strip().upper() for item in value}
        else:
            text = str(value or "").strip()
            try:
                parsed = json.loads(text) if text else []
            except (json.JSONDecodeError, TypeError):
                parsed = [item.strip() for item in text.replace(";", ",").split(",")]
            if not isinstance(parsed, list):
                parsed = [parsed]
            no_signal = {str(item).strip().upper() for item in parsed}
        return exact or function["function_id"] in no_signal

    negative_searches = [
        row
        for row in searches
        if explicitly_no_signal(row)
        if complete_negative_search(
            row,
            require_ledger=require_search_ledger,
            valid_search_run_ids=valid_search_run_ids,
        )
    ]
    any_signal = bool(
        [
            row for row in [*linked, *extract_background]
            if _source(row)
            and str(row.get("appraisal_status") or "usable") != "insufficient"
        ]
    )
    if any_signal:
        research_signal_state = "true"
    elif negative_searches:
        research_signal_state = "false"
    else:
        research_signal_state = "unknown"
    if direct:
        support_state = "true"
    elif negative_searches:
        support_state = "false"
    else:
        support_state = "unknown"
    regulatory_true = [
        row
        for row in linked
        if str(row.get("domain") or "").lower() == "regulatory"
        and str(row.get("regulatory_route_support_state") or "").lower() == "true"
        and _source(row)
    ]
    regulatory_false = [
        row
        for row in linked
        if str(row.get("domain") or "").lower() == "regulatory"
        and str(row.get("regulatory_route_support_state") or "").lower() == "false"
        and str(row.get("search_status") or "").lower()
        in COMPLETE_NO_MATCH
        and _source(row)
    ]
    regulatory_state = (
        "true"
        if regulatory_true
        else "false"
        if regulatory_false
        else "unknown"
    )
    legacy_score = (
        round(max(_quality(row) for row in direct), 3)
        if support_state == "true"
        else 0.0
    )
    limitations: list[str] = []
    if support_state == "unknown":
        limitations.append("search_not_completed")
    elif support_state == "false":
        limitations.append("searched_no_eligible_evidence")
    if mechanisms and not direct:
        limitations.append("mechanism_only_cannot_establish_function_match")
    if indirect and not direct:
        limitations.append("indirect_evidence_cannot_establish_direct_support")
    if object_type == "plant_extract" and direct:
        limitations.append("plant_extract_effect_cannot_be_attributed_to_a_compound")
    if object_type == "compound" and direct:
        limitations.append("compound_effect_does_not_prove_complex_extract_effect")
    research_status = (
        "direct_evidence_appraised"
        if direct
        else "searched_no_eligible_match"
        if negative_searches
        else "screening_not_prioritized"
        if not prioritized
        else "search_incomplete"
    )
    potential = assess_research_potential(
        linked,
        extract_background,
        prioritized=prioritized,
        completed_search=bool(negative_searches),
        compound_name=name,
        compound_aliases=list(compound_keys or []),
        function_id=function["function_id"],
        function_name=function["official_function_name"],
    )
    return {
        "compound_name": name,
        "candidate_or_extract": candidate_or_extract,
        "function_id": function["function_id"],
        "official_function_name": function["official_function_name"],
        "research_signal_state": research_signal_state,
        "health_function_support_state": support_state,
        "regulatory_route_support_state": regulatory_state,
        "match_state": support_state,
        "research_status": research_status,
        "evidence_level": sorted(
            {
                str(row.get("evidence_level") or row.get("evidence_type"))
                for row in direct
            }
        )
        or ["information_missing"],
        "direct_evidence_count": len(direct),
        "supporting_mechanisms": [
            str(row.get("supports") or row.get("summary") or row.get("result") or "")
            for row in mechanisms
        ],
        "key_sources": sorted({_source(row) for row in direct if _source(row)}),
        "limitations": limitations,
        "function_score": legacy_score,
        **potential,
    }


def build_function_matrices(
    project: str | Path,
    candidates: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    search_rows: list[dict[str, Any]] | None = None,
    *,
    priority_names: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    project_path = Path(project).resolve()
    scope = load_research_scope(project_path)
    if search_rows is None:
        search_rows = record_list(load_project(project_path)["inputs"].get("search_log"))
    from .research_ledger import audit_search_ledger
    from .web_access import is_synthetic_fixture

    require_search_ledger = not is_synthetic_fixture(project_path)
    ledger_audit = audit_search_ledger(project_path)
    valid_search_run_ids = (
        {
            str(row.get("search_run_id"))
            for row in record_list(
                load_project(project_path)["inputs"].get("search_runs")
            )
            if row.get("search_status") != "legacy_summary_only"
        }
        if ledger_audit["status"] == "pass"
        else set()
    )
    screening_top_m = int(scope.get("screening_top_m", 20))
    prioritized_keys = {
        canonical_compound_key(name)
        for name in (
            priority_names
            if priority_names is not None
            else [row["canonical_name"] for row in candidates[:screening_top_m]]
        )[:screening_top_m]
    }
    matrices: dict[str, list[dict[str, Any]]] = {}
    all_rows: list[dict[str, Any]] = []
    extract_rows = [
        row
        for row in [*studies, *activities]
        if _object_type(row) in {"plant_extract", "standardized_extract"}
        or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
    ]
    for candidate in candidates:
        name = candidate["canonical_name"]
        keys = {
            canonical_compound_key(name),
            *[
                canonical_compound_key(alias)
                for alias in candidate.get("aliases", [])
            ],
        }
        candidate_rows = [
            row
            for row in [*studies, *activities]
            if canonical_compound_key(row.get("compound_name")) in keys
        ]
        candidate_searches = [
            row
            for row in search_rows
            if canonical_compound_key(row.get("compound_name")) in keys
            or name.casefold()
            in f"{row.get('query', '')} {row.get('scope', '')}".casefold()
        ]
        matrix = []
        for function in scope["functions"]:
            linked = [
                row
                for row in candidate_rows
                if (function_for_row(row, scope) or {}).get("function_id")
                == function["function_id"]
            ]
            searches = _searches_for_function(candidate_searches, function)
            extract_background = [
                row
                for row in extract_rows
                if (function_for_row(row, scope) or {}).get("function_id")
                == function["function_id"]
                and _object_type(row) in {"plant_extract", "standardized_extract"}
            ]
            record = _matrix_record(
                name=name,
                candidate_or_extract="compound",
                function=function,
                linked=linked,
                searches=searches,
                object_type="compound",
                compound_keys=keys,
                prioritized=canonical_compound_key(name) in prioritized_keys
                or bool(linked),
                extract_background=extract_background,
                require_search_ledger=require_search_ledger,
                valid_search_run_ids=valid_search_run_ids,
            )
            matrix.append(record)
            all_rows.append(record)
        matrices[name] = matrix

    extract_searches = [
        row
        for row in search_rows
        if str(row.get("compound_name") or "") in {"whole_extract", "project_level", ""}
        and str(row.get("scope") or "").lower()
        in {"plant_extract_screening", "extract_function_screening", "efficacy"}
    ]
    extract_matrix = []
    for function in scope["functions"]:
        linked = [
            row
            for row in extract_rows
            if (function_for_row(row, scope) or {}).get("function_id")
            == function["function_id"]
        ]
        object_type = (
            "standardized_extract"
            if any(_object_type(row) == "standardized_extract" for row in linked)
            else "plant_extract"
        )
        extract_matrix.append(
            _matrix_record(
                name="whole_extract",
                candidate_or_extract=object_type,
                function=function,
                linked=linked,
                searches=_searches_for_function(extract_searches, function),
                object_type=object_type,
                compound_keys=None,
                prioritized=True,
                require_search_ledger=require_search_ledger,
                valid_search_run_ids=valid_search_run_ids,
            )
        )
    outputs = project_path / "outputs"
    dump_json(outputs / "health_function_matrix.json", matrices)
    write_csv(outputs / "health_function_matrix.csv", all_rows, MATRIX_FIELDS)
    dump_json(outputs / "extract_health_function_matrix.json", extract_matrix)
    write_csv(
        outputs / "extract_health_function_matrix.csv", extract_matrix, MATRIX_FIELDS
    )
    return matrices


def load_function_matrices(
    project: str | Path,
) -> dict[str, list[dict[str, Any]]]:
    path = Path(project).resolve() / "outputs" / "health_function_matrix.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_extract_function_matrix(project: str | Path) -> list[dict[str, Any]]:
    path = Path(project).resolve() / "outputs" / "extract_health_function_matrix.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))
