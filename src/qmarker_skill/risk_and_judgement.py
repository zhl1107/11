from __future__ import annotations

from typing import Any


RISK_CATEGORIES = [
    "identity", "content_evidence", "scientific_evidence", "safety", "process", "regulatory", "market", "raw_material_supply",
]
DECISIONS = {"prioritize", "validate_then_proceed", "collect_more_evidence", "research_only", "pause", "stop"}


def build_risk_register(
    candidate: dict[str, Any],
    ranking: dict[str, Any],
    content_records: list[dict[str, Any]],
    activity_records: list[dict[str, Any]],
    commercial_records: list[dict[str, Any]],
) -> list[dict[str, str]]:
    quantitative = any(row.get("quantitative_mass_content") for row in content_records)
    sourced_activity = any(row.get("source_verified_in_project") for row in activity_records)
    sourced_commercial = any(row.get("source_id") or row.get("source_url") for row in commercial_records)
    safety_records = [row for row in activity_records if str(row.get("topic") or "").lower() == "safety" and row.get("source_verified_in_project")]
    reasons = {
        "identity": "Identity is unresolved, conflicting, or related-species-only." if candidate.get("needs_review") or candidate.get("related_species_candidate") else "No recorded identity conflict; confirmation against a reference standard or orthogonal spectrum remains required.",
        "content_evidence": "No convertible absolute mass content; relative peak area is excluded from mass calculations." if not quantitative else "Absolute content exists, but matrix, process, method validation, and batch transferability still require review.",
        "scientific_evidence": "No traceable activity evidence." if not sourced_activity else "Traceable evidence exists; isolated-compound findings cannot automatically establish whole-extract efficacy.",
        "safety": "No traceable safety record; efficacy evidence is not a safety surrogate." if not safety_records else "Safety records exist but route, exposure, margin, irritation/sensitization, and adverse-event completeness require appraisal.",
        "process": "Scale-up recovery, stability, cleaning, and batch consistency are not yet demonstrated.",
        "regulatory": "Current official ingredient status, claim pathway, and jurisdiction-specific requirements require sourced review.",
        "market": "No traceable commercial evidence." if not sourced_commercial else "Commercial observations are sourced but prices, demand, and competitor status are time-sensitive.",
        "raw_material_supply": "Origin, season, authentication, contaminant profile, and supplier redundancy require validation.",
    }
    levels = {
        "identity": "high" if candidate.get("needs_review") or candidate.get("related_species_candidate") else "medium",
        "content_evidence": "high" if not quantitative else "medium",
        "scientific_evidence": "high" if not sourced_activity else "medium",
        "safety": "high" if not safety_records or ranking.get("safety_readiness", 0) < 4 else "medium",
        "process": "medium", "regulatory": "high", "market": "high" if not sourced_commercial else "medium", "raw_material_supply": "high",
    }
    mitigations = {
        "identity": "Confirm identity with reference standard, retention behavior, and orthogonal MS/NMR evidence as appropriate.",
        "content_evidence": "Measure authenticated target raw material, process samples, and final extract with a validated absolute assay.",
        "scientific_evidence": "Run a controlled, decision-relevant experiment linking the target extract, marker exposure, and intended effect.",
        "safety": "Complete route- and exposure-specific safety review, including relevant toxicity, adverse events, irritation, and sensitization.",
        "process": "Run pilot recovery, hold-time/stability, cleaning, and at least three-batch consistency studies.",
        "regulatory": "Verify the current official source, version, date, ingredient identity, and permitted evaluation pathway.",
        "market": "Verify named products, customers, grade/quantity price points, and supply availability with dated sources.",
        "raw_material_supply": "Qualify origin, harvest window, authentication, contaminants, and a second supplier.",
    }
    return [{"category": category, "level": levels[category], "rationale": reasons[category], "mitigation": mitigations[category]} for category in RISK_CATEGORIES]


def _cap(current: str, maximum: str) -> str:
    order = ["stop", "pause", "research_only", "collect_more_evidence", "validate_then_proceed", "prioritize"]
    return order[min(order.index(current), order.index(maximum))]


def build_judgement(
    candidate: dict[str, Any],
    ranking: dict[str, Any],
    content_records: list[dict[str, Any]],
    activity_records: list[dict[str, Any]],
    commercial_records: list[dict[str, Any]] | None = None,
    study_records: list[dict[str, Any]] | None = None,
    route: dict[str, Any] | None = None,
    specification: dict[str, Any] | None = None,
    economics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    commercial_records = commercial_records or []
    study_records = study_records or []
    quantitative = [row for row in content_records if row.get("quantitative_mass_content")]
    sourced = [row for row in activity_records if row.get("source_verified_in_project")]
    safety = [row for row in study_records if row.get("domain") == "safety" and row.get("appraisal_status") != "insufficient"]
    adverse = [row for row in safety if str(row.get("finding_direction") or "").lower() in {"adverse", "negative"}]
    efficacy = [row for row in study_records if row.get("domain") == "efficacy" and row.get("appraisal_status") != "insufficient"]
    low_only = bool(efficacy) and all(row.get("evidence_level") in {"network_pharmacology", "molecular_docking", "database_prediction"} for row in efficacy)
    traceable_commercial = [row for row in commercial_records if row.get("source_id") or row.get("source_url")]

    score_based = str(ranking.get("recommendation") or "collect_more_evidence")
    if score_based not in DECISIONS:
        score_based = "collect_more_evidence"
    red_team = score_based
    reasons: list[str] = []
    if candidate.get("needs_review"):
        red_team = _cap(red_team, "collect_more_evidence")
        reasons.append("compound_identity_not_confirmed")
    if candidate.get("related_species_candidate"):
        red_team = _cap(red_team, "research_only")
        reasons.append("candidate_supported_only_by_related_species")
    if not quantitative:
        red_team = _cap(red_team, "collect_more_evidence")
        reasons.append("critical_absolute_content_not_verified")
    if low_only:
        red_team = _cap(red_team, "research_only")
        reasons.append("key_efficacy_claims_are_prediction_only")
    if adverse:
        red_team = _cap(red_team, "pause")
        reasons.append("material_adverse_safety_signal")
    if commercial_records and not traceable_commercial:
        red_team = _cap(red_team, "collect_more_evidence")
        reasons.append("commercial_data_not_traceable")
    if route and route.get("selected_route") in {"research_only", "pause", "stop"}:
        red_team = _cap(red_team, str(route.get("selected_route")))
        reasons.append("commercial_route_not_viable")
    elif route and route.get("selected_route") in {"regulatory_review_required", "collect_more_evidence"}:
        red_team = _cap(red_team, "collect_more_evidence")
        reasons.append("regulatory_or_route_review_incomplete")
    if specification and not specification.get("markers"):
        red_team = _cap(red_team, "collect_more_evidence")
        reasons.append("standardization_marker_not_selectable")
    if economics:
        scenarios = economics.get("scenarios") or []
        if any(not scenario.get("mass_balance", {}).get("passes") for scenario in scenarios):
            red_team = "stop"
            reasons.append("mass_balance_failed")
        elif economics.get("estimate_status") == "information_insufficient":
            red_team = _cap(red_team, "collect_more_evidence")
            reasons.append("economics_information_insufficient")

    strongest = "information_missing"
    if quantitative:
        best = max(quantitative, key=lambda row: row.get("evidence_priority", 0))
        strongest = f"Absolute content: {best.get('content_value')} {best.get('content_unit')} ({best.get('evidence_level')}); source {best.get('source_id') or best.get('source_url') or 'information_missing'}."
    if sourced:
        strongest += f" {len(sourced)} traceable activity record(s) are available."
    weakest = "The isolated compound evidence represents the standardized multi-component extract." if not candidate.get("needs_review") else "The compound identity is correct despite unresolved or conflicting evidence."
    return {
        "strongest_support": strongest.strip(),
        "weakest_assumption": weakest,
        "possible_overinterpretation": "Network pharmacology, docking, in-vitro, related-species, or isolated-compound findings may be overstated as clinical or whole-extract efficacy.",
        "priority_experiment": "Prepare at least three authenticated target-plant/part/process batches and jointly test identity, absolute marker content, recovery, stability, and the decision-relevant effect.",
        "pause_or_stop_conditions": "Pause if identity, target-plant presence, safety margin, or reproducible content cannot be confirmed; stop if mass balance/specification is impossible or a material safety signal remains unresolved.",
        "score_based_recommendation": score_based,
        "red_team_recommendation": red_team,
        "final_decision": red_team,
        "override_reason": reasons or ["no_red_team_override"],
        "final_recommendation": red_team,
    }
