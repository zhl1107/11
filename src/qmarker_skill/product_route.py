from __future__ import annotations

from pathlib import Path
from typing import Any

from .deep_research import audit_research, load_appraised_evidence
from .health_functions import (
    complete_negative_search,
    function_for_row,
    load_extract_function_matrix,
    load_function_matrices,
    load_research_scope,
)
from .input_parser import load_project, record_list
from .utils import load_yaml, markdown_value, resolve_config, write_text


TRUE = "true"
FALSE = "false"
UNKNOWN = "unknown"

MATURITY_ORDER = {
    "database_prediction": 1,
    "molecular_docking": 1,
    "network_pharmacology": 1,
    "biochemical": 2,
    "cell": 3,
    "animal": 4,
    "human_observational": 5,
    "observational_human": 5,
    "controlled_human_trial": 6,
    "human_clinical": 6,
    "randomized_controlled_trial": 7,
    "systematic_review": 8,
    "meta_analysis": 8,
}


def _source_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def _state(value: Any) -> str:
    if isinstance(value, bool):
        return TRUE if value else FALSE
    normalized = str(value or "").strip().lower()
    return normalized if normalized in {TRUE, FALSE, UNKNOWN} else UNKNOWN


def _stated_state(
    evidence: dict[str, Any], key: str, inferred_sources: list[str] | None = None
) -> tuple[str, list[str]]:
    sources = _source_list((evidence.get("evidence_sources") or {}).get(key))
    sources.extend(item for item in (inferred_sources or []) if item not in sources)
    stated = _state(evidence.get(key))
    return (stated if stated != UNKNOWN and sources else UNKNOWN), sources


def _route_status(checks: dict[str, str]) -> str:
    if checks and all(value == TRUE for value in checks.values()):
        return TRUE
    if any(value == FALSE for value in checks.values()):
        return FALSE
    return UNKNOWN


def _matrix_sources(row: dict[str, Any] | None) -> list[str]:
    return _source_list((row or {}).get("key_sources"))


def _highest_level(rows: list[dict[str, Any]]) -> str | None:
    levels = [
        str(row.get("evidence_level") or row.get("study_design") or "")
        for row in rows
    ]
    levels = [level for level in levels if level]
    return max(levels, key=lambda level: MATURITY_ORDER.get(level, 0)) if levels else None


def _function_rows(
    studies: list[dict[str, Any]], function_id: str, function_name: str
) -> list[dict[str, Any]]:
    return [
        row
        for row in studies
        if row.get("appraisal_status") != "insufficient"
        and (
        str(row.get("function_id") or "") == function_id
        or str(row.get("official_function_name") or "") == function_name
        or str(row.get("target_function_or_claim") or "") == function_name
        )
    ]


def _explicit_function_route(
    evidence: dict[str, Any],
    selected_function: str,
    target_object: str,
) -> dict[str, Any] | None:
    for row in evidence.get("function_routes") or []:
        if (
            str(row.get("selected_function") or "") == selected_function
            and str(row.get("candidate_or_extract") or "extract") == target_object
            and str(row.get("product_route") or "") == "health_food"
        ):
            return row
    return None


def _strict_explicit_match(
    evidence: dict[str, Any],
    *,
    state_key: str,
    search_status_key: str,
    source_keys: tuple[str, ...],
) -> tuple[str, list[str], str]:
    source_map = evidence.get("evidence_sources") or {}
    sources: list[str] = []
    for key in source_keys:
        for source in _source_list(source_map.get(key)):
            if source not in sources:
                sources.append(source)
    stated = _state(evidence.get(state_key))
    search_status = str(evidence.get(search_status_key) or "search_incomplete").strip()
    if stated == TRUE:
        return (TRUE if sources else UNKNOWN), sources, search_status
    if stated == FALSE:
        complete = search_status == "searched_no_eligible_match" and bool(sources)
        return (FALSE if complete else UNKNOWN), sources, search_status
    return UNKNOWN, sources, search_status


def evaluate_product_route(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    rules = load_yaml(resolve_config(project_path, "product_route_rules.yaml"))
    scope = load_research_scope(project_path)
    evidence = context["inputs"].get("route_evidence") or {}
    if isinstance(evidence, list):
        evidence = evidence[0] if evidence else {}
    if "study_evidence" in context["inputs"]:
        audit_research(project_path)
        studies = load_appraised_evidence(project_path)
    else:
        studies = []

    snapshot = rules.get("current_regulatory_catalog_snapshot") or {}
    metadata = snapshot.get("metadata", rules.get("metadata", {}))
    allowed = set(
        snapshot.get("allowed_health_functions", rules.get("allowed_health_functions") or [])
    )
    scope_by_name = {
        item["official_function_name"]: item for item in scope["functions"]
    }
    fixed_allowed = set(scope_by_name)
    config_sources = _source_list(metadata.get("official_source"))
    config_current = bool(
        allowed
        and config_sources
        and metadata.get("as_of")
        and metadata.get("status") in {"current", "verified", "officially_verified"}
    )
    regulatory_config_state = TRUE if config_current else UNKNOWN

    matrices = load_function_matrices(project_path)
    extract_matrix = load_extract_function_matrix(project_path)
    candidate_matches: dict[str, list[dict[str, Any]]] = {}
    for candidate, matrix in matrices.items():
        for row in matrix:
            if row.get("health_function_support_state") == TRUE:
                candidate_matches.setdefault(row["official_function_name"], []).append(
                    {"candidate": candidate, **row}
                )
    extract_matches = {
        row["official_function_name"]: row
        for row in extract_matrix
        if row.get("health_function_support_state") == TRUE
    }

    requested_function = str(
        evidence.get("selected_function")
        or evidence.get("target_function_or_claim")
        or ""
    ).strip()
    if not requested_function:
        scored_functions: list[tuple[float, str]] = []
        for function_name in fixed_allowed:
            extract_score = float(
                (extract_matches.get(function_name) or {}).get("function_score") or 0
            )
            candidate_score = max(
                [
                    float(row.get("function_score") or 0)
                    for row in candidate_matches.get(function_name, [])
                ]
                or [0.0]
            )
            scored_functions.append((max(extract_score, candidate_score), function_name))
        requested_function = (
            max(scored_functions)[1] if scored_functions and max(scored_functions)[0] > 0 else ""
        )
    selected_function = requested_function or None
    function_config = scope_by_name.get(requested_function)
    function_id = str((function_config or {}).get("function_id") or "")
    target_object = str(evidence.get("candidate_or_extract") or "extract").strip()
    exact_candidate_support = candidate_matches.get(requested_function, [])
    exact_extract_support = extract_matches.get(requested_function)
    exact_studies = (
        _function_rows(studies, function_id, requested_function)
        if selected_function
        else []
    )

    explicit_route = (
        _explicit_function_route(evidence, requested_function, target_object)
        if selected_function
        else None
    )
    explicit_sources = _source_list((explicit_route or {}).get("sources"))
    if explicit_route:
        function_state = _state(explicit_route.get("function_match_state"))
        if function_state != UNKNOWN and not explicit_sources:
            function_state = UNKNOWN
        health_search_status = str(
            explicit_route.get("search_status") or "search_incomplete"
        )
        if (
            function_state == FALSE
            and health_search_status != "searched_no_eligible_match"
        ):
            function_state = UNKNOWN
    else:
        function_state = UNKNOWN
        health_search_status = "search_incomplete"

    global_state, global_sources, global_search_status = _strict_explicit_match(
        evidence,
        state_key="health_function_match_state",
        search_status_key="health_function_search_status",
        source_keys=(
            "health_function_match_state",
            "health_function_matches",
            "health_function_search_status",
        ),
    )
    if not selected_function and global_state == FALSE:
        function_state = FALSE
        health_search_status = global_search_status
        explicit_sources.extend(global_sources)

    object_support: dict[str, Any] | None = None
    if target_object == "extract":
        object_support = exact_extract_support
    else:
        object_support = next(
            (
                row
                for row in exact_candidate_support
                if str(row.get("candidate")) == target_object
            ),
            None,
        )
    if object_support:
        function_state = TRUE
        health_search_status = "searched_eligible_match"
    elif function_state == TRUE:
        function_state = UNKNOWN
        health_search_status = "search_incomplete"
    elif function_state == FALSE and selected_function:
        search_rows = record_list(context["inputs"].get("search_log"))
        exact_negative = [
            row
            for row in search_rows
            if (function_for_row(row, scope) or {}).get("function_id") == function_id
            and complete_negative_search(row)
            and (
                target_object == "extract"
                and str(row.get("compound_name") or "") in {
                    "",
                    "whole_extract",
                    "project_level",
                    "extract",
                }
                or target_object != "extract"
                and target_object.casefold()
                in f"{row.get('compound_name', '')} {row.get('query', '')} {row.get('scope', '')}".casefold()
            )
        ]
        if not exact_negative:
            function_state = UNKNOWN
            health_search_status = "search_incomplete"
    elif not explicit_route and selected_function:
        exact_rows = [
            row
            for matrix in matrices.values()
            for row in matrix
            if row.get("official_function_name") == selected_function
        ]
        if target_object == "extract":
            exact_rows = [
                row
                for row in extract_matrix
                if row.get("official_function_name") == selected_function
            ]
        if exact_rows and all(row.get("match_state") == FALSE for row in exact_rows):
            function_state = FALSE
            health_search_status = "searched_no_eligible_match"
    if not selected_function and matrices and all(
        matrix
        and len(matrix) == len(scope["functions"])
        and all(row.get("match_state") == FALSE for row in matrix)
        for matrix in matrices.values()
    ):
        function_state = FALSE
        health_search_status = "searched_no_eligible_match"

    permitted = bool(
        selected_function
        and selected_function in fixed_allowed
        and selected_function in allowed
    )
    if function_state == TRUE and (not permitted or not config_current):
        route_function_state = UNKNOWN
    else:
        route_function_state = function_state
    function_sources = list(
        dict.fromkeys(
            [
                *explicit_sources,
                *_matrix_sources(object_support),
            ]
        )
    )

    function_specific_rows = [
        row
        for row in exact_studies
        if (
            target_object == "extract"
            and row.get("evidence_object_type")
            in {"plant_extract", "standardized_extract"}
        )
        or (
            target_object != "extract"
            and row.get("evidence_object_type") == "compound"
            and str(row.get("compound_name") or "") == target_object
        )
    ]
    safety_rows = [
        row
        for row in studies
        if row.get("domain") == "safety"
        and (
            target_object == "extract"
            and row.get("evidence_object_type")
            in {"plant_extract", "standardized_extract"}
            or target_object != "extract"
            and row.get("evidence_object_type") == "compound"
            and str(row.get("compound_name") or "") == target_object
        )
    ]
    function_specific_highest_level = _highest_level(function_specific_rows)
    if not function_specific_highest_level and object_support:
        levels = object_support.get("evidence_level") or []
        if isinstance(levels, str):
            levels = [levels]
        function_specific_highest_level = _highest_level(
            [{"evidence_level": level} for level in levels]
        )
    function_specific_safety_level = _highest_level(safety_rows)

    regulatory_state = UNKNOWN
    regulatory_sources: list[str] = []
    if explicit_route:
        regulatory_state = _state(
            explicit_route.get("function_specific_regulatory_status")
        )
        regulatory_sources = _source_list(explicit_route.get("regulatory_sources"))
        if regulatory_state != UNKNOWN and not regulatory_sources:
            regulatory_state = UNKNOWN

    food_state, food_sources = _stated_state(evidence, "food_suitability")
    safety_state, safety_sources = _stated_state(evidence, "safety_readiness")
    standard_state, standard_sources = _stated_state(
        evidence, "standardization_feasible"
    )
    commercial_state, commercial_sources = _stated_state(
        evidence, "commercial_meaningful"
    )
    if function_specific_safety_level and safety_state == UNKNOWN:
        safety_state = TRUE
        safety_sources = [
            str(row.get("url"))
            for row in safety_rows
            if row.get("url")
        ]
    health_checks = {
        "regulatory_framework_verified": regulatory_config_state,
        "regulatory_list_configured": regulatory_config_state,
        "specific_function_direct_support": route_function_state,
        "function_specific_regulatory_status": regulatory_state,
        "food_suitability": food_state,
        "function_specific_safety": safety_state,
        "standardization_feasible": standard_state,
        "commercial_meaningful": commercial_state,
    }
    health_evidence = {
        "regulatory_framework_verified": config_sources,
        "regulatory_list_configured": config_sources,
        "specific_function_direct_support": function_sources,
        "function_specific_regulatory_status": regulatory_sources,
        "food_suitability": food_sources,
        "function_specific_safety": safety_sources,
        "standardization_feasible": standard_sources,
        "commercial_meaningful": commercial_sources,
    }
    health_viable = _route_status(health_checks)

    cosmetic_allowed = set(rules.get("cosmetic_claims") or [])
    cosmetic_matches = sorted(
        cosmetic_allowed & set(evidence.get("cosmetic_claim_matches") or [])
    )
    claim_state, claim_sources, cosmetic_search_status = _strict_explicit_match(
        evidence,
        state_key="cosmetic_claim_match_state",
        search_status_key="cosmetic_claim_search_status",
        source_keys=(
            "cosmetic_claim_match_state",
            "cosmetic_claim_matches",
            "cosmetic_claim_search_status",
        ),
    )
    if claim_state == UNKNOWN and cosmetic_matches and claim_sources:
        claim_state = TRUE
        cosmetic_search_status = "searched_eligible_match"
    if claim_state == TRUE and not cosmetic_matches:
        claim_state = UNKNOWN
    topical_state, topical_sources = _stated_state(evidence, "topical_safety")
    cosmetic_checks = {
        "claim_match": claim_state,
        "topical_safety": topical_state,
        "standardization_feasible": standard_state,
        "commercial_meaningful": commercial_state,
    }
    cosmetic_evidence = {
        "claim_match": claim_sources,
        "topical_safety": topical_sources,
        "standardization_feasible": standard_sources,
        "commercial_meaningful": commercial_sources,
    }
    cosmetic_viable = _route_status(cosmetic_checks)

    if health_viable == TRUE:
        route, recommendation = "health_food", "validate_then_proceed"
    elif health_viable == FALSE and cosmetic_viable == TRUE:
        route, recommendation = "cosmetic", "validate_then_proceed"
    elif health_viable == FALSE and cosmetic_viable == FALSE:
        route, recommendation = "research_only", "research_only"
    elif regulatory_config_state == UNKNOWN:
        route, recommendation = (
            "regulatory_review_required",
            "collect_more_evidence",
        )
    else:
        route, recommendation = "collect_more_evidence", "collect_more_evidence"

    result = {
        "project_id": context["manifest"].get("project_id"),
        "selected_route": route,
        "recommendation": recommendation,
        "selected_function": selected_function,
        "candidate_or_extract": target_object,
        "supporting_candidate": [
            {
                "candidate": row.get("candidate"),
                "function_score": row.get("function_score"),
                "highest_evidence_level": row.get("evidence_level"),
                "key_sources": row.get("key_sources") or [],
            }
            for row in exact_candidate_support
        ],
        "supporting_extract": exact_extract_support,
        "function_specific_highest_level": function_specific_highest_level,
        "function_specific_direct_evidence": route_function_state,
        "function_specific_safety_level": function_specific_safety_level,
        "function_specific_regulatory_status": regulatory_state,
        "health_food": {
            "viable": health_viable,
            "matches": [selected_function] if route_function_state == TRUE else [],
            "function_match_state": route_function_state,
            "function_search_status": health_search_status,
            "checks": health_checks,
            "evidence_sources": health_evidence,
        },
        "cosmetic": {
            "viable": cosmetic_viable,
            "matches": cosmetic_matches,
            "claim_match_state": claim_state,
            "claim_search_status": cosmetic_search_status,
            "checks": cosmetic_checks,
            "evidence_sources": cosmetic_evidence,
        },
        "regulatory_config": metadata,
        "project_research_scope": {
            "mode": scope["mode"],
            "scope_version": scope["scope_version"],
            "allow_other_health_functions": scope[
                "allow_other_health_functions"
            ],
            "function_count": len(scope["functions"]),
            "scope_source": scope.get("scope_source"),
        },
        "current_regulatory_catalog_snapshot": snapshot,
        "regulatory_catalog_differences": {
            "catalog_functions_outside_project_scope": sorted(
                allowed - fixed_allowed
            ),
            "note": "Catalog changes do not expand the fixed project research scope.",
        },
        "logic_version": 5,
    }
    lines = [
        "# Product route report",
        "",
        f"- Selected route: `{route}`",
        f"- Recommendation: `{recommendation}`",
        f"- Selected function: {markdown_value(selected_function)}",
        f"- Evidence object: {markdown_value(target_object)}",
        f"- Function-specific highest level: {markdown_value(function_specific_highest_level)}",
        f"- Function-specific direct support: `{route_function_state}`",
        f"- Function-specific safety level: {markdown_value(function_specific_safety_level)}",
        f"- Function-specific regulatory status: `{regulatory_state}`",
        "",
        "## Health food route",
        "",
        f"- Viability: `{health_viable}`",
    ]
    for key, state in health_checks.items():
        lines.append(
            f"- {key}: `{state}`; sources: {markdown_value(health_evidence.get(key))}"
        )
    lines.extend(
        [
            "",
            "## Cosmetic route",
            "",
            f"- Viability: `{cosmetic_viable}`",
            f"- Matched claims: {markdown_value(cosmetic_matches)}",
        ]
    )
    for key, state in cosmetic_checks.items():
        lines.append(
            f"- {key}: `{state}`; sources: {markdown_value(cosmetic_evidence.get(key))}"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "`unknown` means the exact function, evidence object, or route gate has not been fully verified. It is not equivalent to `false`.",
        ]
    )
    write_text(
        project_path / "outputs" / "product_route_report.md", "\n".join(lines)
    )
    return result
