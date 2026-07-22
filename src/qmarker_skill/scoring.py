from __future__ import annotations

from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key, split_aliases
from .content_evidence import load_content_evidence, summarize_content
from .deep_research import audit_research
from .input_parser import load_aliases, load_project, map_columns, record_list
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


def _auto_scores(candidate: dict[str, Any], content: dict[str, Any], activities: list[dict[str, Any]]) -> dict[str, float]:
    direct_sources = len([item for item in candidate.get("source_types", []) if item != "related_species_inferred"])
    quantitative = content.get("quantitative_record_count", 0)
    sourced_activities = len([row for row in activities if row.get("source_verified_in_project")])
    high_activity = len([row for row in activities if row.get("evidence_type") in {"human_clinical", "human_observational", "animal"}])
    return {
        "plant_and_extract_evidence": min(10.0, direct_sources * 2.5),
        "content_and_marker_value": min(10.0, quantitative * 3.0),
        "scientific_value": min(10.0, sourced_activities * 1.5 + high_activity * 1.5),
        "commercial_potential": 0.0,
        "development_feasibility": 2.0 if quantitative else 0.0,
        "safety_and_regulatory_readiness": min(10.0, high_activity * 1.5),
    }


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
    depth_config = load_yaml(resolve_config(project_path, "research_depth.yaml"))
    ranking: list[dict[str, Any]] = []
    for candidate in candidates:
        supplied = score_by_key.get(name_key(candidate["canonical_name"]))
        candidate_activities = activity_for_candidate(candidate, activities)
        scores = _auto_scores(candidate, content_summary[candidate["canonical_name"]], candidate_activities)
        missing = []
        if supplied:
            for field in SCORE_FIELDS:
                if supplied.get(field) in (None, ""):
                    missing.append(field)
                else:
                    scores[field] = float(supplied[field])
            if supplied.get("missing_information") not in (None, ""):
                missing.extend(split_aliases(supplied["missing_information"]))
        else:
            missing.extend([field for field in SCORE_FIELDS if scores[field] == 0])

        confidence_cap = 1.0
        if candidate.get("related_species_candidate"):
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
        source_confidence = min(1.0, (len(candidate.get("source_refs", [])) + len([row for row in candidate_activities if row.get("source_verified_in_project")])) / 4)
        supplied_confidence = float(supplied.get("evidence_confidence")) if supplied and supplied.get("evidence_confidence") not in (None, "") else None
        confidence = supplied_confidence if supplied_confidence is not None else round(0.6 * evidence_presence + 0.4 * source_confidence, 3)
        compound_audit = next(
            (value for key, value in research_audit.get("compounds", {}).items() if name_key(key) == name_key(candidate["canonical_name"])),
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
        overall = calculate_weighted_score(scores, weights)
        recommendation = recommendation_for(overall, config["recommendation_thresholds"])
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
            if recommendation == "prioritize" and not prioritize_ok:
                recommendation = "validate_then_proceed" if validate_ok else "collect_more_evidence"
            elif recommendation == "validate_then_proceed" and not validate_ok:
                recommendation = "collect_more_evidence"
        ranking.append(
            {
                "canonical_name": candidate["canonical_name"],
                **{field: round(scores[field], 3) for field in SCORE_FIELDS},
                "overall_score": overall,
                "evidence_confidence": confidence,
                "missing_information": sorted(set(missing)),
                "recommendation": recommendation,
                "deep_research_coverage": float(compound_audit.get("coverage", 0)) if compound_audit else None,
                "deep_research_records": int(compound_audit.get("compound_specific_records", 0)) if compound_audit else None,
                "needs_review": candidate.get("needs_review", False),
                "related_species_candidate": candidate.get("related_species_candidate", False),
            }
        )
    ranking.sort(key=lambda row: (-row["overall_score"], -row["evidence_confidence"], row["canonical_name"].casefold()))
    for index, row in enumerate(ranking, start=1):
        row["rank"] = index
    outputs = project_path / "outputs"
    dump_json(outputs / "candidate_ranking.json", ranking)
    fields = ["rank", "canonical_name", *SCORE_FIELDS, "overall_score", "evidence_confidence", "recommendation", "deep_research_coverage", "deep_research_records", "missing_information", "needs_review", "related_species_candidate"]
    write_csv(outputs / "candidate_ranking.csv", ranking, fields)
    return ranking


def load_ranking(project: str | Path) -> list[dict[str, Any]]:
    path = Path(project).resolve() / "outputs" / "candidate_ranking.json"
    if not path.exists():
        return score_candidates(project)
    import json

    return json.loads(path.read_text(encoding="utf-8"))
