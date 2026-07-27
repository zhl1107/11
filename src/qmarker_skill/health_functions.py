from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .input_parser import load_project, record_list
from .utils import QMarkerError, dump_json, load_yaml, resolve_config, write_csv


MATRIX_FIELDS = [
    "compound_name",
    "function_id",
    "official_function_name",
    "match_state",
    "evidence_level",
    "direct_evidence_count",
    "supporting_mechanisms",
    "key_sources",
    "limitations",
    "function_score",
]
COMPLETE_NO_MATCH = {"searched_no_eligible_match", "complete_no_eligible_match"}
COMPLETE_SEARCH = {"complete", "searched_eligible_match", *COMPLETE_NO_MATCH}
MECHANISM_ROLES = {"supporting_mechanism", "mechanism_only", "auxiliary_mechanism"}


def load_research_scope(project: str | Path) -> dict[str, Any]:
    raw = load_yaml(resolve_config(Path(project).resolve(), "research_scope.yaml"))
    scope = raw.get("research_scope", raw)
    functions = scope.get("functions") or []
    if (
        scope.get("mode") != "fixed_health_function_allowlist"
        or scope.get("scope_version") != "user_defined_24_functions"
        or scope.get("allow_other_health_functions") is not False
        or len(functions) != 24
    ):
        raise QMarkerError("research_scope.yaml must contain the fixed user_defined_24_functions allowlist.")
    return scope


def _lookup(scope: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in scope["functions"]:
        for term in [item["function_id"], item["official_function_name"], *(item.get("aliases") or [])]:
            result[str(term).strip().casefold()] = item
    return result


def function_for_row(row: dict[str, Any], scope: dict[str, Any]) -> dict[str, Any] | None:
    lookup = _lookup(scope)
    for field in ("function_id", "official_function_name", "health_direction", "target_function_or_claim"):
        value = str(row.get(field) or "").strip().casefold()
        if value in lookup:
            return lookup[value]
    return None


def _source(row: dict[str, Any]) -> str:
    return str(row.get("url") or row.get("source_url") or row.get("doi") or row.get("source_id") or row.get("study_id") or "")


def _complete_search_row(row: dict[str, Any]) -> bool:
    required = (
        "query",
        "database_or_search_engine",
        "searched_at",
        "results_screened",
        "included_sources",
        "excluded_sources",
    )
    return all(row.get(field) not in (None, "") for field in required)


def _quality(row: dict[str, Any]) -> float:
    try:
        value = float(row.get("quality_score") or 0)
    except (TypeError, ValueError):
        value = 0
    if value == 0:
        value = {
            "human_clinical": 8.5,
            "randomized_controlled_trial": 9.0,
            "controlled_human_trial": 8.0,
            "human_observational": 6.5,
            "observational_human": 6.5,
            "animal": 5.0,
            "cell": 3.5,
            "biochemical": 2.5,
            "network_pharmacology": 1.0,
            "molecular_docking": 0.8,
            "database_prediction": 0.8,
        }.get(str(row.get("evidence_level") or row.get("evidence_type") or ""), 0.0)
    elif value <= 1:
        value *= 10
    return max(0.0, min(10.0, value))


def build_function_matrices(
    project: str | Path,
    candidates: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    search_rows: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    project_path = Path(project).resolve()
    scope = load_research_scope(project_path)
    if search_rows is None:
        search_rows = record_list(load_project(project_path)["inputs"].get("search_log"))
    matrices: dict[str, list[dict[str, Any]]] = {}
    all_rows: list[dict[str, Any]] = []
    for candidate in candidates:
        name = candidate["canonical_name"]
        keys = {name_key(name), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        candidate_studies = [row for row in studies if name_key(row.get("compound_name")) in keys]
        candidate_activities = [row for row in activities if name_key(row.get("compound_name")) in keys]
        candidate_searches = [
            row for row in search_rows
            if name_key(row.get("compound_name")) in keys
            or name.casefold() in f"{row.get('query', '')} {row.get('scope', '')}".casefold()
        ]
        matrix: list[dict[str, Any]] = []
        for function in scope["functions"]:
            fid = function["function_id"]
            linked_studies = [row for row in candidate_studies if (function_for_row(row, scope) or {}).get("function_id") == fid]
            linked_activities = [row for row in candidate_activities if (function_for_row(row, scope) or {}).get("function_id") == fid]
            linked = [*linked_studies, *linked_activities]
            direct = [
                row for row in linked
                if str(
                    row.get("function_evidence_role")
                    or ("supporting_mechanism" if str(row.get("topic") or "").lower() in {"mechanism", "pathway", "target"} else "direct")
                ).lower() not in MECHANISM_ROLES
                and str(row.get("appraisal_status") or "usable") != "insufficient"
                and _source(row)
            ]
            mechanisms = [
                row for row in linked
                if str(
                    row.get("function_evidence_role")
                    or ("supporting_mechanism" if str(row.get("topic") or "").lower() in {"mechanism", "pathway", "target"} else "")
                ).lower() in MECHANISM_ROLES
                and _source(row)
            ]
            searched = [
                row for row in candidate_searches
                if str(row.get("function_id") or "").strip().upper() == fid
                or str(row.get("official_function_name") or "").strip() == function["official_function_name"]
            ]
            statuses = {
                str(row.get("search_status") or row.get("status") or "").strip().lower()
                for row in searched
                if _complete_search_row(row)
            }
            if direct:
                state = "true"
            elif statuses & COMPLETE_NO_MATCH:
                state = "false"
            else:
                state = "unknown"
            best = max([_quality(row) for row in direct] or [0.0])
            mechanism_bonus = min(1.0, len(mechanisms) * 0.25) if direct else 0.0
            score = round(min(10.0, best + mechanism_bonus), 3) if state == "true" else 0.0
            levels = sorted({str(row.get("evidence_level") or row.get("evidence_type") or "unspecified") for row in direct})
            sources = sorted({_source(row) for row in linked if _source(row)})
            limitations = []
            if state == "unknown":
                limitations.append("search_not_completed")
            elif state == "false":
                limitations.append("searched_no_eligible_evidence")
            if mechanisms and not direct:
                limitations.append("mechanism_only_cannot_establish_function_match")
            record = {
                "compound_name": name,
                "function_id": fid,
                "official_function_name": function["official_function_name"],
                "match_state": state,
                "evidence_level": levels or ["information_missing"],
                "direct_evidence_count": len(direct),
                "supporting_mechanisms": [str(row.get("supports") or row.get("summary") or row.get("result") or "") for row in mechanisms],
                "key_sources": sources,
                "limitations": limitations,
                "function_score": score,
            }
            matrix.append(record)
            all_rows.append(record)
        matrices[name] = matrix
    outputs = project_path / "outputs"
    dump_json(outputs / "health_function_matrix.json", matrices)
    write_csv(outputs / "health_function_matrix.csv", all_rows, MATRIX_FIELDS)
    return matrices


def load_function_matrices(project: str | Path) -> dict[str, list[dict[str, Any]]]:
    path = Path(project).resolve() / "outputs" / "health_function_matrix.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
