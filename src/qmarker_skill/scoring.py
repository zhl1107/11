from __future__ import annotations

from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key, split_aliases
from .content_evidence import load_content_evidence, summarize_content
from .deep_research import audit_research, load_appraised_evidence
from .evidence_attribution import canonical_compound_key
from .health_functions import build_function_matrices, function_for_row, load_research_scope
from .input_parser import load_aliases, load_project, map_columns, record_list
from .research_potential import (
    LEVEL_ORDER,
    recommendation_for_research_score,
)
from .utils import QMarkerError, dump_json, load_yaml, resolve_config, write_csv


SCORE_FIELDS = [
    "plant_and_extract_evidence",
    "content_and_marker_value",
    "scientific_value",
    "commercial_potential",
    "development_feasibility",
    "safety_and_regulatory_readiness",
]


def _validated_weights(config: dict[str, Any]) -> dict[str, float]:
    weights = {key: float(value) for key, value in config.get("weights", {}).items()}
    if set(weights) != set(SCORE_FIELDS):
        raise QMarkerError("scoring.yaml 的权重字段不完整")
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise QMarkerError("scoring.yaml 权重之和必须为 1.0")
    return weights


def calculate_weighted_score(subscores: dict[str, Any], weights: dict[str, float]) -> float:
    values: dict[str, float] = {}
    for field in SCORE_FIELDS:
        try:
            value = float(subscores.get(field, 0))
        except (TypeError, ValueError) as exc:
            raise QMarkerError(f"评分字段 {field} 不是数字") from exc
        if not 0 <= value <= 10:
            raise QMarkerError(f"评分字段 {field} 必须在 0 到 10 之间")
        values[field] = value
    return round(sum(values[field] * weights[field] for field in SCORE_FIELDS), 3)


def recommendation_for(score: float, thresholds: dict[str, Any]) -> str:
    for recommendation in ("prioritize", "validate_then_proceed", "collect_more_evidence", "pause", "stop"):
        if score >= float(thresholds[recommendation]):
            return recommendation
    return "stop"


def _aggregate_research_potential(
    function_matrix: list[dict[str, Any]],
) -> dict[str, Any]:
    ordered = sorted(
        function_matrix,
        key=lambda row: (
            -float(row.get("research_potential_score") or 0),
            -LEVEL_ORDER.get(str(row.get("highest_evidence_level") or ""), 0),
            str(row.get("function_id") or ""),
        ),
    )
    scored = [
        row
        for row in ordered
        if row.get("research_potential_level")
        in {"high_priority", "promising", "early_signal"}
    ]
    basis = scored[:3] or ordered[:3]
    factors = (0.55, 0.30, 0.15)
    score = round(
        sum(
            float(row.get("research_potential_score") or 0) * factors[index]
            for index, row in enumerate(basis)
        ),
        3,
    )
    level_order = {
        "not_yet_researched": 0,
        "no_clear_signal": 1,
        "early_signal": 2,
        "promising": 3,
        "high_priority": 4,
    }
    best_level = max(
        (str(row.get("research_potential_level") or "not_yet_researched") for row in ordered),
        key=lambda item: level_order.get(item, 0),
        default="not_yet_researched",
    )
    top_directions = [
        {
            "function_id": row.get("function_id"),
            "official_function_name": row.get("official_function_name"),
            "research_potential_level": row.get("research_potential_level"),
            "research_potential_score": row.get("research_potential_score"),
            "highest_evidence_level": row.get("highest_evidence_level"),
            "evidence_consistency": row.get("evidence_consistency"),
            "research_rationale": row.get("research_rationale"),
            "recommended_next_experiment": row.get("recommended_next_experiment"),
            "recommended_experiment_design": row.get(
                "recommended_experiment_design"
            ),
            "function_recommendation": row.get("function_recommendation"),
            "direct_compound_studies": row.get("direct_compound_studies", 0),
            "extract_background_studies": row.get(
                "extract_background_studies", 0
            ),
            "class_background_studies": row.get("class_background_studies", 0),
            "mechanism_only_studies": row.get("mechanism_only_studies", 0),
            "misattributed_records_removed": row.get(
                "misattributed_records_removed", 0
            ),
        }
        for row in (scored[:5] or ordered[:5])
    ]
    return {
        "research_potential_score": score,
        "research_potential_level": best_level,
        "research_recommendation": recommendation_for_research_score(score, best_level),
        "top_research_directions": top_directions,
        "highest_evidence_level": max(
            (str(row.get("highest_evidence_level") or "information_missing") for row in ordered),
            key=lambda item: LEVEL_ORDER.get(item, 0),
            default="information_missing",
        ),
        "evidence_consistency": (
            top_directions[0].get("evidence_consistency")
            if top_directions
            else "insufficient_evidence"
        ),
        "recommended_next_experiments": list(
            dict.fromkeys(
                str(row.get("recommended_next_experiment") or "")
                for row in (scored[:5] or ordered[:3])
                if row.get("recommended_next_experiment")
            )
        ),
        "direct_compound_studies": sum(
            int(row.get("direct_compound_studies") or 0) for row in ordered
        ),
        "extract_background_studies": sum(
            int(row.get("extract_background_studies") or 0) for row in ordered
        ),
        "class_background_studies": sum(
            int(row.get("class_background_studies") or 0) for row in ordered
        ),
        "mechanism_only_studies": sum(
            int(row.get("mechanism_only_studies") or 0) for row in ordered
        ),
        "misattributed_records_removed": sum(
            int(row.get("misattributed_records_removed") or 0) for row in ordered
        ),
    }


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    return max(low, min(high, value))


def _sourced(row: dict[str, Any]) -> bool:
    return bool(row.get("url") or row.get("source_url") or row.get("source_id") or row.get("doi"))


def _study_score(rows: list[dict[str, Any]], domain: str) -> tuple[float, dict[str, Any]]:
    eligible = [row for row in rows if row.get("domain") == domain and row.get("appraisal_status") != "insufficient" and _sourced(row)]
    if not eligible:
        return 0.0, {"records": 0, "mean_quality": 0.0, "directions": {}}
    qualities = sorted((float(row.get("quality_score") or 0) for row in eligible), reverse=True)
    designs = {str(row.get("evidence_level") or "unspecified") for row in eligible}
    sources = {str(row.get("url") or row.get("source_id") or row.get("citation")) for row in eligible}
    directions: dict[str, int] = {}
    for row in eligible:
        direction = str(row.get("finding_direction") or "").strip().lower()
        if not direction:
            result = str(row.get("result") or "").lower()
            if any(token in result for token in ("no significant", "null", "not different", "无显著", "未见差异")):
                direction = "null"
            elif any(token in result for token in ("adverse", "tox", "harm", "致敏", "不良")):
                direction = "adverse"
            else:
                direction = "not_classified"
        directions[direction] = directions.get(direction, 0) + 1
    best = qualities[0]
    corroboration = min(1.5, sum(qualities[1:4]) * 0.65)
    design_breadth = min(1.0, max(0, len(designs) - 1) * 0.35)
    independence = min(0.8, max(0, len(sources) - 1) * 0.2)
    contradiction_penalty = min(2.0, directions.get("null", 0) * 0.35 + directions.get("negative", 0) * 0.45 + directions.get("adverse", 0) * 0.65)
    score = _clamp(best * 7.0 + corroboration + design_breadth + independence - contradiction_penalty)
    return score, {"records": len(eligible), "mean_quality": round(sum(qualities) / len(qualities), 3), "directions": directions}


def _activity_scientific_score(activities: list[dict[str, Any]]) -> float:
    weights = {
        "human_clinical": 0.85, "human_observational": 0.68, "animal": 0.48, "cell": 0.32,
        "biochemical": 0.22, "network_pharmacology": 0.10, "molecular_docking": 0.08, "database_prediction": 0.08,
    }
    efficacy = [row for row in activities if _sourced(row) and str(row.get("topic") or "") != "safety"]
    if not efficacy:
        return 0.0
    levels = sorted((weights.get(str(row.get("evidence_type")), 0.05) for row in efficacy), reverse=True)
    diversity = len({str(row.get("evidence_type")) for row in efficacy})
    return _clamp(levels[0] * 7 + sum(levels[1:3]) * 1.1 + min(0.8, max(0, diversity - 1) * 0.3))


def _legacy_safety_score(activities: list[dict[str, Any]]) -> tuple[float, int]:
    safety = [row for row in activities if str(row.get("topic") or "").lower() == "safety" and _sourced(row)]
    if not safety:
        return 0.0, 0
    weights = {"human_clinical": 0.8, "human_observational": 0.65, "animal": 0.48, "cell": 0.22, "biochemical": 0.15}
    best = max(weights.get(str(row.get("evidence_type")), 0.08) for row in safety)
    return _clamp(best * 6.5), len(safety)


def _candidate_studies(candidate: dict[str, Any], studies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
    return [row for row in studies if name_key(row.get("compound_name")) in keys]


def _commercial_rows(context: dict[str, Any], candidate: dict[str, Any]) -> list[dict[str, Any]]:
    rows = record_list(context["inputs"].get("commercial_evidence"))
    keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
    return [row for row in rows if name_key(row.get("compound_name")) in keys and _sourced(row)]


def _auto_scores(
    candidate: dict[str, Any],
    content: dict[str, Any],
    activities: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    commercial: list[dict[str, Any]],
    regulatory_config: dict[str, Any],
    *,
    health_function_commercial: list[dict[str, Any]] | None = None,
    cosmetic_commercial: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    health_function_commercial = health_function_commercial or []
    cosmetic_commercial = cosmetic_commercial or []
    sources = candidate.get("source_records") or []
    direct = [row for row in sources if row.get("is_direct_evidence") and not row.get("is_related_species")]
    direct_types = {str(row.get("source_type")) for row in direct}
    if not sources:
        direct_types = {item for item in candidate.get("source_types", []) if item == "experiment_detected"}
    plant_score = _clamp(
        (4.0 if "experiment_detected" in direct_types else 0.0)
        + (2.0 if "literature_reported" in direct_types else 0.0)
        + (2.5 if direct_types & {"official_standard_reported", "pharmacopoeia_reported"} else 0.0)
        + (1.2 if "database_reported" in direct_types else 0.0)
    )

    quantitative = [row for row in content.get("records", []) if row.get("quantitative_mass_content")]
    current = [row for row in quantitative if row.get("evidence_level") == "current_project_measured"]
    matrices = {str(row.get("matrix") or "") for row in quantitative}
    content_score = _clamp((4.5 if current else 2.5 if quantitative else 0.0) + (1.5 if len(matrices) >= 2 else 0.0) + (1.0 if any(row.get("analytical_method") for row in quantitative) else 0.0))

    scientific_score, scientific_meta = _study_score(studies, "efficacy")
    if scientific_score == 0:
        scientific_score = _activity_scientific_score(activities)

    safety_score, safety_meta = _study_score(studies, "safety")
    if safety_score == 0:
        safety_score, safety_count = _legacy_safety_score(activities)
        safety_meta["records"] = safety_count

    regulatory_score, regulatory_meta = _study_score(studies, "regulatory")
    metadata = regulatory_config.get("metadata", regulatory_config) if isinstance(regulatory_config, dict) else {}
    official_current = bool(
        metadata.get("official_source")
        and metadata.get("as_of")
        and metadata.get("status") in {"current", "verified", "officially_verified"}
    )
    regulatory_meta["framework_current"] = official_current
    regulatory_meta["framework_note"] = (
        "The global framework is current but does not score candidate-level regulatory readiness."
        if official_current
        else "The global regulatory framework is not verified as current."
    )

    commercial_studies = [row for row in studies if row.get("domain") in {"commercial", "patent"} and _sourced(row) and row.get("appraisal_status") != "insufficient"]
    topics = {str(row.get("topic") or row.get("observation_type") or "documented_observation") for row in commercial}
    if commercial_studies:
        topics.update(str(row.get("domain")) for row in commercial_studies)
    traceable_records = len(commercial) + len(commercial_studies)
    base_commercial = (
        0.0
        if not traceable_records
        else _clamp(
            1.5
            + min(4.5, len(topics) * 0.75)
            + min(1.5, max(0, traceable_records - 1) * 0.25)
        )
    )
    health_topics = {
        str(row.get("topic") or row.get("observation_type") or "health_food_market")
        for row in health_function_commercial
    }
    health_market_fit = (
        0.0
        if not health_function_commercial
        else _clamp(2.0 + min(5.0, len(health_topics) * 1.2))
    )
    cosmetic_topics = {
        str(row.get("topic") or row.get("observation_type") or "cosmetic_market")
        for row in cosmetic_commercial
    }
    cosmetic_market = (
        0.0
        if not cosmetic_commercial
        else _clamp(2.0 + min(5.0, len(cosmetic_topics) * 1.2))
    )
    commercial_score = _clamp(base_commercial * 0.65 + health_market_fit * 0.35)
    cosmetic_commercial_potential = _clamp(
        base_commercial * 0.60 + cosmetic_market * 0.40
    )

    process_score, process_meta = _study_score(studies, "content_and_process")
    development_score = _clamp((2.5 if quantitative else 0.0) + (1.5 if any(row.get("analytical_method") for row in quantitative) else 0.0) + process_score * 0.45)
    safety_regulatory = _clamp(safety_score * 0.6 + regulatory_score * 0.4)
    scores = {
        "plant_and_extract_evidence": plant_score,
        "content_and_marker_value": content_score,
        "scientific_value": scientific_score,
        "commercial_potential": commercial_score,
        "development_feasibility": development_score,
        "safety_and_regulatory_readiness": safety_regulatory,
    }
    diagnostics = {
        "safety_readiness": round(safety_score, 3),
        "regulatory_readiness": round(regulatory_score, 3),
        "scientific_evidence": scientific_meta,
        "safety_evidence": safety_meta,
        "regulatory_evidence": regulatory_meta,
        "process_evidence": process_meta,
        "commercial_traceable_records": traceable_records,
        "base_commercial_feasibility": round(base_commercial, 3),
        "health_food_function_market_fit": round(health_market_fit, 3),
        "cosmetic_commercial_potential": round(cosmetic_commercial_potential, 3),
    }
    return scores, diagnostics


def score_candidates(project: str | Path) -> list[dict[str, Any]]:
    context = load_project(project)
    project_path: Path = context["path"]
    candidates = load_candidates(project_path)
    content_summary = summarize_content(candidates, load_content_evidence(project_path))
    activities = load_activity_evidence(project_path)
    aliases = load_aliases(project_path)
    score_rows = map_columns(record_list(context["inputs"].get("compound_scores")), aliases)
    score_by_key = {name_key(row.get("compound_name")): row for row in score_rows if row.get("compound_name")}
    config = load_yaml(resolve_config(project_path, "scoring.yaml"))
    weights = _validated_weights(config)
    caps = load_yaml(resolve_config(project_path, "evidence_levels.yaml")).get("source_type_caps", {})
    research_audit = audit_research(project_path)
    appraised = load_appraised_evidence(project_path) if research_audit.get("configured") else []
    route_config = load_yaml(resolve_config(project_path, "product_route_rules.yaml"))
    depth_config = load_yaml(resolve_config(project_path, "research_depth.yaml"))
    scope = load_research_scope(project_path)
    function_matrices = build_function_matrices(
        project_path,
        candidates,
        appraised,
        activities,
        record_list(context["inputs"].get("search_log")),
    )
    ranking: list[dict[str, Any]] = []
    for candidate in candidates:
        supplied = score_by_key.get(name_key(candidate["canonical_name"]))
        candidate_activities = activity_for_candidate(candidate, activities)
        candidate_studies = _candidate_studies(candidate, appraised)
        commercial = _commercial_rows(context, candidate)
        function_matrix = function_matrices[candidate["canonical_name"]]
        research_summary = _aggregate_research_potential(function_matrix)
        matched_ids = {
            row["function_id"]
            for row in function_matrix
            if row.get("research_potential_level")
            in {"high_priority", "promising", "early_signal"}
        }
        scoped_activities = [
            row for row in candidate_activities
            if str(row.get("topic") or "").lower() == "safety"
            or (
                (function_for_row(row, scope) or {}).get("function_id") in matched_ids
            )
        ]
        scoped_studies = [
            row for row in candidate_studies
            if row.get("domain") != "efficacy"
            or (
                (function_for_row(row, scope) or {}).get("function_id") in matched_ids
            )
        ]
        scoped_commercial = [
            row for row in commercial
            if (function_for_row(row, scope) or {}).get("function_id") in matched_ids
        ]
        cosmetic_claims = {
            str(item).casefold()
            for item in route_config.get("cosmetic_claims", [])
        }
        cosmetic_commercial = [
            row
            for row in commercial
            if str(row.get("product_route") or "").casefold() == "cosmetic"
            or any(
                claim in f"{row.get('topic', '')} {row.get('summary', '')}".casefold()
                for claim in cosmetic_claims
            )
        ]
        scores, diagnostics = _auto_scores(
            candidate,
            content_summary[candidate["canonical_name"]],
            scoped_activities,
            scoped_studies,
            commercial,
            route_config,
            health_function_commercial=scoped_commercial,
            cosmetic_commercial=cosmetic_commercial,
        )
        scores["scientific_value"] = max(
            scores["scientific_value"],
            float(research_summary["research_potential_score"]),
        )
        missing = []
        manual_adjustments = {field: 0.0 for field in SCORE_FIELDS}
        manual_overall = 0.0
        if supplied:
            for field in SCORE_FIELDS:
                adjustment = supplied.get(f"{field}_adjustment")
                if adjustment not in (None, ""):
                    manual_adjustments[field] = max(-2.0, min(2.0, float(adjustment)))
                    scores[field] = _clamp(scores[field] + manual_adjustments[field])
            if supplied.get("manual_expert_adjustment") not in (None, ""):
                manual_overall = max(-2.0, min(2.0, float(supplied["manual_expert_adjustment"])))
            if supplied.get("missing_information") not in (None, ""):
                missing.extend(split_aliases(supplied["missing_information"]))
        missing.extend([field for field in SCORE_FIELDS if scores[field] == 0])
        if diagnostics["safety_evidence"]["records"] == 0:
            missing.append("safety_evidence")
        if diagnostics["regulatory_evidence"]["records"] == 0 and diagnostics["regulatory_readiness"] == 0:
            missing.append("regulatory_evidence")
        if diagnostics["commercial_traceable_records"] == 0:
            missing.append("traceable_commercial_evidence")

        confidence_cap = 1.0
        if candidate.get("related_species_only_candidate", candidate.get("related_species_candidate", False)):
            cap = caps["related_species_inferred"]
            scores["plant_and_extract_evidence"] = min(scores["plant_and_extract_evidence"], float(cap["plant_and_extract_evidence"]))
            confidence_cap = min(confidence_cap, float(cap["evidence_confidence"]))
            missing.append("same_species_validation")
        if candidate.get("needs_review"):
            cap = caps["needs_review"]
            scores["plant_and_extract_evidence"] = min(scores["plant_and_extract_evidence"], float(cap["plant_and_extract_evidence"]))
            confidence_cap = min(confidence_cap, float(cap["evidence_confidence"]))
            missing.append("unambiguous_identity")
        evidence_presence = sum(1 for value in scores.values() if value > 0) / len(SCORE_FIELDS)
        traceable = len(candidate.get("source_refs", [])) + len(scoped_studies) + len(scoped_commercial) + len([row for row in scoped_activities if row.get("source_verified_in_project")])
        source_confidence = min(1.0, traceable / 8)
        confidence = round(0.65 * evidence_presence + 0.35 * source_confidence, 3)
        compound_audit = next(
            (
                value
                for key, value in research_audit.get("compounds", {}).items()
                if canonical_compound_key(key)
                == canonical_compound_key(candidate["canonical_name"])
            ),
            None,
        )
        if research_audit.get("configured"):
            if compound_audit is None:
                compound_audit = {"coverage": 0.0, "compound_specific_records": 0, "direct_human_records": 0, "domain_counts": {}}
            confidence_cap = min(confidence_cap, round(0.25 + 0.75 * float(compound_audit["coverage"]), 3))
            for domain, count in compound_audit.get("domain_counts", {}).items():
                if not count:
                    missing.append(f"deep_research:{domain}")
            minimum_compound = int(depth_config.get("minimum_included_records", {}).get("top_compound", 0))
            if int(compound_audit.get("compound_specific_records", 0)) < minimum_compound:
                missing.append("deep_research:minimum_compound_records")
        confidence = round(min(confidence, confidence_cap), 3)
        automated_overall = calculate_weighted_score(scores, weights)
        final_score = round(_clamp(automated_overall + manual_overall), 3)
        product_development_recommendation = recommendation_for(
            final_score, config["recommendation_thresholds"]
        )
        if research_audit.get("configured") and compound_audit is not None:
            validate_gate = depth_config.get("recommendation_gates", {}).get("validate_then_proceed", {})
            has_safety = bool(compound_audit.get("domain_counts", {}).get("safety"))
            validate_ok = float(compound_audit.get("coverage", 0)) >= float(validate_gate.get("minimum_coverage", 0.55))
            if validate_gate.get("require_safety", True):
                validate_ok = validate_ok and has_safety
            prioritize_gate = depth_config.get("recommendation_gates", {}).get("prioritize", {})
            prioritize_ok = float(compound_audit.get("coverage", 0)) >= float(prioritize_gate.get("minimum_coverage", 0.8))
            prioritize_ok = prioritize_ok and int(compound_audit.get("direct_human_records", 0)) >= int(prioritize_gate.get("minimum_direct_human_records", 1))
            if prioritize_gate.get("require_safety", True):
                prioritize_ok = prioritize_ok and has_safety
            if prioritize_gate.get("require_regulatory", True):
                prioritize_ok = prioritize_ok and bool(compound_audit.get("domain_counts", {}).get("regulatory"))
            if product_development_recommendation == "prioritize" and not prioritize_ok:
                product_development_recommendation = (
                    "validate_then_proceed" if validate_ok else "collect_more_evidence"
                )
            elif (
                product_development_recommendation == "validate_then_proceed"
                and not validate_ok
            ):
                product_development_recommendation = "collect_more_evidence"
        content_info = content_summary[candidate["canonical_name"]]
        quantitative_records = [
            row
            for row in content_info.get("records", [])
            if row.get("quantitative_mass_content")
        ]
        batch_count = len(
            {
                str(row.get("batch_id") or row.get("sample_id"))
                for row in quantitative_records
                if row.get("batch_id") or row.get("sample_id")
            }
        )
        analytical_methods = {
            str(row.get("analytical_method"))
            for row in quantitative_records
            if row.get("analytical_method")
        }
        reference_standard = bool(
            candidate.get("reference_standard_available")
            or candidate.get("reference_standard_source")
        )
        identity_score = 3.0 if candidate.get("needs_review") else min(
            10.0, 4.0 + len(candidate.get("source_refs", [])) * 1.5
        )
        batch_score = 10.0 if batch_count >= 3 else 5.0 if batch_count else 0.0
        qmarker_score = round(
            float(scores["plant_and_extract_evidence"]) * 0.30
            + float(scores["content_and_marker_value"]) * 0.20
            + batch_score * 0.15
            + min(10.0, len(analytical_methods) * 5.0) * 0.15
            + (10.0 if reference_standard else 0.0) * 0.10
            + float(diagnostics["process_evidence"].get("mean_quality") or 0) * 0.05
            + identity_score * 0.05,
            3,
        )
        claim_score = max(
            [
                float(row.get("function_score") or 0)
                for row in function_matrix
                if row.get("health_function_support_state") == "true"
            ]
            or [0.0]
        )
        food_history_score = 10.0 if candidate.get("documented_food_history") else 0.0
        product_readiness_score = round(
            float(diagnostics["safety_readiness"]) * 0.25
            + float(diagnostics["regulatory_readiness"]) * 0.20
            + food_history_score * 0.10
            + claim_score * 0.20
            + float(scores["development_feasibility"]) * 0.15
            + float(diagnostics["base_commercial_feasibility"]) * 0.10,
            3,
        )
        ranking.append(
            {
                "project_id": context["manifest"].get("project_id"),
                "canonical_name": candidate["canonical_name"],
                **{field: round(scores[field], 3) for field in SCORE_FIELDS},
                "automated_evidence_score": automated_overall,
                "manual_expert_adjustment": manual_overall,
                "manual_subscore_adjustments": manual_adjustments,
                "final_score": final_score,
                "overall_score": final_score,
                "evidence_confidence": confidence,
                "missing_information": sorted(set(missing)),
                "recommendation": research_summary["research_recommendation"],
                "research_recommendation": research_summary["research_recommendation"],
                "product_development_recommendation": product_development_recommendation,
                "health_food_function_match": any(
                    row.get("health_function_support_state") == "true"
                    for row in function_matrix
                ),
                "health_food_research_priority": research_summary[
                    "research_potential_score"
                ],
                "matched_health_functions": [
                    row["official_function_name"]
                    for row in function_matrix
                    if row.get("research_potential_level")
                    in {"high_priority", "promising", "early_signal"}
                ],
                "has_compound_direct_research": any(
                    row.get("compound_direct_support") for row in function_matrix
                ),
                **research_summary,
                "qmarker_suitability_score": qmarker_score,
                "product_development_readiness_score": product_readiness_score,
                "qmarker_suitability_basis": {
                    "target_plant_presence": scores["plant_and_extract_evidence"],
                    "content": scores["content_and_marker_value"],
                    "batch_stability": batch_score,
                    "analytical_methods": min(10.0, len(analytical_methods) * 5.0),
                    "reference_standard": 10.0 if reference_standard else 0.0,
                    "process_relevance": diagnostics["process_evidence"].get("mean_quality") or 0,
                    "identity": identity_score,
                },
                "product_development_basis": {
                    "safety": diagnostics["safety_readiness"],
                    "regulatory": diagnostics["regulatory_readiness"],
                    "food_history": food_history_score,
                    "claim_evidence": claim_score,
                    "scale_up": scores["development_feasibility"],
                    "commercial": diagnostics["base_commercial_feasibility"],
                },
                "deep_research_coverage": float(compound_audit.get("coverage", 0)) if compound_audit else None,
                "deep_research_records": int(compound_audit.get("compound_specific_records", 0)) if compound_audit else None,
                "needs_review": candidate.get("needs_review", False),
                "has_related_species_evidence": candidate.get("has_related_species_evidence", False),
                "related_species_only_candidate": candidate.get(
                    "related_species_only_candidate", candidate.get("related_species_candidate", False)
                ),
                "related_species_candidate": candidate.get(
                    "related_species_only_candidate", candidate.get("related_species_candidate", False)
                ),
                **diagnostics,
            }
        )
    ranking.sort(
        key=lambda row: (
            -float(row["research_potential_score"]),
            -LEVEL_ORDER.get(str(row.get("highest_evidence_level") or ""), 0),
            row["canonical_name"].casefold(),
        )
    )
    for index, row in enumerate(ranking, start=1):
        row["rank"] = index
        score = float(row.get("research_potential_score") or 0)
        compound_records = int(row.get("deep_research_records") or 0)
        if compound_records == 0 and not row.get("has_compound_direct_research"):
            recommendation = "low_priority_reserve"
        elif index == 1 or (
            index == 2
            and score >= 7.5
            and score >= float(ranking[0].get("research_potential_score") or 0) - 0.8
        ):
            recommendation = "primary_research_target"
        elif index <= 3 and score >= 6.5:
            recommendation = "priority_advancement_target"
        elif score >= 4.5:
            recommendation = "worth_validating"
        elif score >= 2.0 or row.get("research_potential_level") == "not_yet_researched":
            recommendation = "low_priority_reserve"
        else:
            recommendation = "not_recommended_for_investment"
        row["research_recommendation"] = recommendation
        row["recommendation"] = recommendation
        row["research_tier"] = (
            "tier_1_evidence_leading"
            if recommendation == "primary_research_target"
            else "tier_2_priority_advancement"
            if recommendation == "priority_advancement_target"
            else "tier_3_function_validation"
            if recommendation == "worth_validating"
            else "reserve_tier"
        )
    outputs = project_path / "outputs"
    dump_json(outputs / "candidate_ranking.json", ranking)
    dump_json(outputs / "research_potential_ranking.json", ranking)
    screening_top_m = int(scope.get("screening_top_m", 20))
    build_function_matrices(
        project_path,
        candidates,
        appraised,
        activities,
        record_list(context["inputs"].get("search_log")),
        priority_names=[
            row["canonical_name"] for row in ranking[:screening_top_m]
        ],
    )
    cosmetic_ranking = sorted(
        ranking,
        key=lambda row: (
            -float(row.get("cosmetic_commercial_potential") or 0),
            -float(row.get("base_commercial_feasibility") or 0),
            -float(row.get("evidence_confidence") or 0),
            str(row.get("canonical_name") or "").casefold(),
        ),
    )
    for index, row in enumerate(cosmetic_ranking, start=1):
        row["cosmetic_rank"] = index
    dump_json(outputs / "cosmetic_candidate_ranking.json", cosmetic_ranking)
    qmarker_ranking = sorted(
        ranking,
        key=lambda row: (
            -float(row.get("qmarker_suitability_score") or 0),
            str(row.get("canonical_name") or "").casefold(),
        ),
    )
    for index, row in enumerate(qmarker_ranking, start=1):
        row["qmarker_rank"] = index
    product_ranking = sorted(
        ranking,
        key=lambda row: (
            -float(row.get("product_development_readiness_score") or 0),
            str(row.get("canonical_name") or "").casefold(),
        ),
    )
    for index, row in enumerate(product_ranking, start=1):
        row["product_development_rank"] = index
    dump_json(outputs / "qmarker_suitability_ranking.json", qmarker_ranking)
    dump_json(outputs / "product_development_readiness_ranking.json", product_ranking)
    fields = [
        "project_id", "rank", "canonical_name", *SCORE_FIELDS, "safety_readiness", "regulatory_readiness",
        "automated_evidence_score", "manual_expert_adjustment", "final_score", "overall_score",
        "evidence_confidence", "recommendation", "deep_research_coverage", "deep_research_records",
        "research_potential_score", "research_potential_level", "research_recommendation",
        "research_tier",
        "top_research_directions", "highest_evidence_level", "evidence_consistency",
        "direct_compound_studies", "extract_background_studies",
        "class_background_studies", "mechanism_only_studies",
        "misattributed_records_removed",
        "recommended_next_experiments", "qmarker_suitability_score",
        "product_development_readiness_score", "product_development_recommendation",
        "health_food_function_match", "health_food_research_priority", "matched_health_functions",
        "base_commercial_feasibility", "health_food_function_market_fit",
        "cosmetic_commercial_potential",
        "missing_information", "needs_review", "has_related_species_evidence",
        "related_species_only_candidate", "related_species_candidate",
    ]
    write_csv(outputs / "candidate_ranking.csv", ranking, fields)
    write_csv(outputs / "research_potential_ranking.csv", ranking, fields)
    write_csv(
        outputs / "qmarker_suitability_ranking.csv",
        qmarker_ranking,
        [
            "project_id",
            "qmarker_rank",
            "canonical_name",
            "qmarker_suitability_score",
            "qmarker_suitability_basis",
        ],
    )
    write_csv(
        outputs / "product_development_readiness_ranking.csv",
        product_ranking,
        [
            "project_id",
            "product_development_rank",
            "canonical_name",
            "product_development_readiness_score",
            "product_development_recommendation",
            "product_development_basis",
        ],
    )
    return ranking


def load_ranking(project: str | Path) -> list[dict[str, Any]]:
    path = Path(project).resolve() / "outputs" / "candidate_ranking.json"
    if not path.exists():
        return score_candidates(project)
    import json

    return json.loads(path.read_text(encoding="utf-8"))
