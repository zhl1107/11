from __future__ import annotations

from pathlib import Path
from typing import Any

from .deep_research import audit_research, load_appraised_evidence
from .health_functions import load_function_matrices, load_research_scope
from .input_parser import load_project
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
    "human_clinical": 6,
    "observational_human": 5,
    "controlled_human_trial": 6,
    "randomized_controlled_trial": 7,
}


def _maturity_at_least(actual: str, required: str) -> bool:
    return MATURITY_ORDER.get(actual, 0) >= MATURITY_ORDER.get(required, 0)


def _source_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def _stated_state(evidence: dict[str, Any], key: str, inferred_sources: list[str] | None = None) -> tuple[str, list[str]]:
    sources = _source_list((evidence.get("evidence_sources") or {}).get(key))
    sources.extend(item for item in (inferred_sources or []) if item not in sources)
    value = evidence.get(key)
    if isinstance(value, bool) and sources:
        return (TRUE if value else FALSE), sources
    return UNKNOWN, sources


def _explicit_match_state(
    evidence: dict[str, Any],
    *,
    state_key: str,
    matches_key: str,
    search_status_key: str,
    permitted_matches: list[str],
    framework_ready: bool = True,
    framework_sources: list[str] | None = None,
) -> tuple[str, list[str], str]:
    source_map = evidence.get("evidence_sources") or {}
    sources: list[str] = []
    for key in (state_key, matches_key, search_status_key):
        for source in _source_list(source_map.get(key)):
            if source not in sources:
                sources.append(source)
    for source in framework_sources or []:
        if source not in sources:
            sources.append(source)
    raw_state = evidence.get(state_key)
    if isinstance(raw_state, bool):
        explicit = TRUE if raw_state else FALSE
    elif str(raw_state or "").strip().lower() in {TRUE, FALSE}:
        explicit = str(raw_state).strip().lower()
    else:
        explicit = UNKNOWN
    search_status = str(evidence.get(search_status_key) or "not_researched").strip().lower()
    candidate_sources = [source for source in sources if source not in (framework_sources or [])]
    if not framework_ready:
        return UNKNOWN, sources, search_status
    if explicit == TRUE:
        return (TRUE if permitted_matches and candidate_sources else UNKNOWN), sources, search_status
    if explicit == FALSE:
        complete_negative = search_status == "searched_no_eligible_match" and bool(candidate_sources)
        return (FALSE if complete_negative else UNKNOWN), sources, search_status
    return UNKNOWN, sources, search_status


def _route_status(checks: dict[str, str]) -> str:
    if checks and all(value == TRUE for value in checks.values()):
        return TRUE
    if any(value == FALSE for value in checks.values()):
        return FALSE
    return UNKNOWN


def _study_sources(studies: list[dict[str, Any]], domain: str) -> list[str]:
    return [
        str(row.get("url") or row.get("study_id"))
        for row in studies
        if row.get("domain") == domain and row.get("appraisal_status") != "insufficient" and (row.get("url") or row.get("study_id"))
    ]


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
    allowed = set(snapshot.get("allowed_health_functions", rules.get("allowed_health_functions") or []))
    fixed_allowed = {item["official_function_name"] for item in scope["functions"]}
    config_sources = _source_list(metadata.get("official_source"))
    config_current = bool(allowed and config_sources and metadata.get("as_of") and metadata.get("status") in {"current", "verified", "officially_verified"})
    regulatory_config_state = TRUE if config_current else UNKNOWN

    health_matches = set(evidence.get("health_function_matches") or [])
    matrices = load_function_matrices(project_path)
    matrix_true = {
        row["official_function_name"]
        for matrix in matrices.values()
        for row in matrix
        if row.get("match_state") == TRUE
    }
    matrix_states = [row.get("match_state") for matrix in matrices.values() for row in matrix]
    health_matches.update(matrix_true)
    permitted_matches = sorted(allowed & fixed_allowed & health_matches)
    health_match_sources = _source_list((evidence.get("evidence_sources") or {}).get("health_function_matches"))
    function_state, function_sources, health_search_status = _explicit_match_state(
        evidence,
        state_key="health_function_match_state",
        matches_key="health_function_matches",
        search_status_key="health_function_search_status",
        permitted_matches=permitted_matches,
        framework_ready=config_current,
        framework_sources=config_sources,
    )
    if function_state == UNKNOWN and config_current:
        if permitted_matches and health_match_sources:
            function_state = TRUE
        elif health_matches and not permitted_matches and health_match_sources:
            # Backward-compatible explicit negative: named non-matching functions with a source.
            function_state = FALSE
        function_sources = [*config_sources, *health_match_sources]
    if matrix_true:
        matrix_sources = sorted(
            {
                source
                for matrix in matrices.values()
                for row in matrix
                if row.get("match_state") == TRUE
                for source in row.get("key_sources", [])
            }
        )
        permitted_matches = sorted(allowed & fixed_allowed & matrix_true)
        function_state = TRUE if permitted_matches and matrix_sources else UNKNOWN
        function_sources = [*config_sources, *matrix_sources]
        health_search_status = "searched_eligible_match" if function_state == TRUE else health_search_status
    elif matrix_states and all(state == FALSE for state in matrix_states):
        function_state = FALSE
        health_search_status = "searched_no_eligible_match"
        function_sources = sorted(
            {
                source
                for matrix in matrices.values()
                for row in matrix
                for source in row.get("key_sources", [])
            }
        )

    efficacy_sources = _study_sources(studies, "efficacy")

    health_minimums = rules.get("minimums", {}).get("health_food", {})
    maturity = str(evidence.get("evidence_maturity") or "")
    maturity_sources = _source_list((evidence.get("evidence_sources") or {}).get("evidence_maturity")) + efficacy_sources
    if maturity_sources and maturity:
        health_maturity_state = TRUE if _maturity_at_least(maturity, str(health_minimums.get("evidence_maturity", "animal"))) else FALSE
    else:
        health_maturity_state = UNKNOWN
    food_state, food_sources = _stated_state(evidence, "food_suitability")
    safety_state, declared_safety_sources = _stated_state(evidence, "safety_readiness")
    standard_state, standard_sources = _stated_state(evidence, "standardization_feasible")
    commercial_state, declared_commercial_sources = _stated_state(evidence, "commercial_meaningful")
    health_checks = {
        "regulatory_list_configured": regulatory_config_state,
        "activity_matches_allowed_function": function_state,
        "evidence_maturity": health_maturity_state,
        "food_suitability": food_state,
        "safety_readiness": safety_state,
        "standardization_feasible": standard_state,
        "commercial_meaningful": commercial_state,
    }
    health_evidence = {
        "regulatory_list_configured": config_sources,
        "activity_matches_allowed_function": [*function_sources, *efficacy_sources],
        "evidence_maturity": maturity_sources,
        "food_suitability": food_sources,
        "safety_readiness": declared_safety_sources,
        "standardization_feasible": standard_sources,
        "commercial_meaningful": declared_commercial_sources,
    }
    health_viable = _route_status(health_checks)

    cosmetic_allowed = set(rules.get("cosmetic_claims") or [])
    claimed_cosmetic = set(evidence.get("cosmetic_claim_matches") or [])
    cosmetic_matches = sorted(cosmetic_allowed & claimed_cosmetic)
    claim_sources = _source_list((evidence.get("evidence_sources") or {}).get("cosmetic_claim_matches"))
    claim_state, claim_evidence_sources, cosmetic_search_status = _explicit_match_state(
        evidence,
        state_key="cosmetic_claim_match_state",
        matches_key="cosmetic_claim_matches",
        search_status_key="cosmetic_claim_search_status",
        permitted_matches=cosmetic_matches,
    )
    if claim_state == UNKNOWN:
        if cosmetic_matches and claim_sources:
            claim_state = TRUE
        elif claimed_cosmetic and not cosmetic_matches and claim_sources:
            claim_state = FALSE
        claim_evidence_sources = claim_sources
    cosmetic_minimums = rules.get("minimums", {}).get("cosmetic", {})
    if maturity_sources and maturity:
        cosmetic_maturity_state = TRUE if _maturity_at_least(maturity, str(cosmetic_minimums.get("evidence_maturity", "cell"))) else FALSE
    else:
        cosmetic_maturity_state = UNKNOWN
    topical_state, topical_sources = _stated_state(evidence, "topical_safety")
    cosmetic_checks = {
        "claim_match": claim_state,
        "evidence_maturity": cosmetic_maturity_state,
        "topical_safety": topical_state,
        "standardization_feasible": standard_state,
        "commercial_meaningful": commercial_state,
    }
    cosmetic_evidence = {
        "claim_match": claim_evidence_sources,
        "evidence_maturity": maturity_sources,
        "topical_safety": topical_sources,
        "standardization_feasible": standard_sources,
        "commercial_meaningful": declared_commercial_sources,
    }
    cosmetic_viable = _route_status(cosmetic_checks)

    if health_viable == TRUE:
        route, recommendation = "health_food", "validate_then_proceed"
    elif health_viable == FALSE and cosmetic_viable == TRUE:
        route, recommendation = "cosmetic", "validate_then_proceed"
    elif health_viable == FALSE and cosmetic_viable == FALSE:
        route, recommendation = "research_only", "research_only"
    elif regulatory_config_state == UNKNOWN:
        route, recommendation = "regulatory_review_required", "collect_more_evidence"
    else:
        route, recommendation = "collect_more_evidence", "collect_more_evidence"

    result = {
        "selected_route": route,
        "recommendation": recommendation,
        "health_food": {
            "viable": health_viable,
            "matches": permitted_matches,
            "function_match_state": function_state,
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
            "allow_other_health_functions": scope["allow_other_health_functions"],
            "function_count": len(scope["functions"]),
        },
        "current_regulatory_catalog_snapshot": snapshot,
        "regulatory_catalog_differences": {
            "catalog_functions_outside_project_scope": sorted(allowed - fixed_allowed),
            "note": "Catalog changes do not expand the fixed project research scope.",
        },
        "logic_version": 4,
    }
    lines = [
        "# Product route report", "", f"- Selected route: `{route}`", f"- Recommendation: `{recommendation}`",
        f"- Regulatory configuration: `{regulatory_config_state}`", f"- Regulatory source: {markdown_value(config_sources)}",
        f"- Regulatory as-of date: {markdown_value(metadata.get('as_of'))}", "",
        "## Health food route", "", f"- Viability: `{health_viable}`", f"- Matched permitted functions: {markdown_value(permitted_matches)}",
    ]
    for key, state in health_checks.items():
        lines.append(f"- {key}: `{state}`; sources: {markdown_value(health_evidence.get(key))}")
    lines.extend(["", "## Cosmetic route", "", f"- Viability: `{cosmetic_viable}`", f"- Matched claims: {markdown_value(cosmetic_matches)}"])
    for key, state in cosmetic_checks.items():
        lines.append(f"- {key}: `{state}`; sources: {markdown_value(cosmetic_evidence.get(key))}")
    lines.extend(["", "## Interpretation", "", "`unknown` means the check has not been completed or lacks a traceable source; it is not equivalent to `false`."])
    write_text(project_path / "outputs" / "product_route_report.md", "\n".join(lines))
    return result
