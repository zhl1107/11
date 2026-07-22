from __future__ import annotations

from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key
from .content_evidence import load_content_evidence, summarize_content
from .deep_research import load_appraised_evidence
from .input_parser import load_project
from .scoring import load_ranking
from .utils import QMarkerError, dump_json


def _clamp(value: float) -> float:
    return round(max(0.0, min(10.0, value)), 3)


def _assess_marker(
    candidate: dict[str, Any],
    ranking: dict[str, Any],
    content: dict[str, Any],
    activities: list[dict[str, Any]],
    studies: list[dict[str, Any]],
) -> dict[str, Any]:
    quantitative = [row for row in content.get("records", []) if row.get("quantitative_mass_content")]
    direct_content = [row for row in quantitative if row.get("evidence_level") == "current_project_measured"]
    methods = sorted({str(row.get("analytical_method")) for row in quantitative if row.get("analytical_method")})
    direct_sources = [row for row in candidate.get("source_records", []) if row.get("is_direct_evidence") and not row.get("is_related_species")]
    legacy_direct = any(source in {"experiment_detected", "user_provided"} for source in candidate.get("source_types", []))
    present = bool(direct_sources or legacy_direct or direct_content) and not candidate.get("related_species_candidate")
    efficacy_studies = [row for row in studies if row.get("domain") == "efficacy" and row.get("appraisal_status") != "insufficient"]
    efficacy_activity = [row for row in activities if str(row.get("topic") or "") != "safety" and row.get("source_verified_in_project")]
    efficacy_link = max([float(row.get("quality_score") or 0) for row in efficacy_studies] or [0.0])
    if not efficacy_link and efficacy_activity:
        level_weight = {"human_clinical": 0.8, "human_observational": 0.65, "animal": 0.45, "cell": 0.3, "biochemical": 0.2}
        efficacy_link = max(level_weight.get(str(row.get("evidence_type")), 0.08) for row in efficacy_activity)
    content_strength = 1.0 if direct_content else 0.55 if quantitative else 0.0
    standard_available = bool(candidate.get("standard_available") or candidate.get("cas") or candidate.get("pubchem_cid"))
    stability_documented = bool(candidate.get("stability_documented"))
    batch_values = {round(float(row.get("mass_fraction") or 0), 8) for row in direct_content}
    batch_signal = 1.0 if len(direct_content) >= 3 and len(batch_values) > 1 else 0.45 if direct_content else 0.0
    adverse = [
        row for row in studies
        if row.get("domain") == "safety" and str(row.get("finding_direction") or "").lower() in {"adverse", "negative"}
    ]
    identity_marker = _clamp((4.0 if present else 0.0) + (2.0 if candidate.get("cas") or candidate.get("pubchem_cid") else 0.0) + (1.5 if candidate.get("chemical_class") else 0.0) - (5.0 if candidate.get("needs_review") else 0.0))
    analytical_marker = _clamp((4.0 if methods else 0.0) + (2.0 if standard_available else 0.0) + (1.0 if stability_documented else 0.0) + content_strength)
    qc_marker = _clamp((3.0 if present else 0.0) + 3.0 * content_strength + 2.0 * batch_signal + 0.5 * analytical_marker)
    efficacy_marker = _clamp((3.0 if present else 0.0) + 4.5 * efficacy_link + 1.5 * content_strength + (0.5 if stability_documented else 0.0))
    safety_requirement = _clamp(8.0 if adverse else 0.0)
    limitations = []
    if not present:
        limitations.append("target_plant_part_presence_not_directly_verified")
    if not quantitative:
        limitations.append("absolute_content_missing")
    if not methods:
        limitations.append("quantitative_method_missing")
    if not standard_available:
        limitations.append("reference_standard_availability_unknown")
    if not stability_documented:
        limitations.append("stability_not_documented")
    if not efficacy_link:
        limitations.append("efficacy_link_not_established")
    return {
        "compound_name": candidate["canonical_name"],
        "overall_rank": ranking.get("rank"),
        "present_in_target": present,
        "best_mass_fraction": content.get("best_mass_fraction"),
        "analytical_methods": methods,
        "efficacy_marker_suitability": efficacy_marker,
        "quality_control_marker_suitability": qc_marker,
        "analytical_marker_suitability": analytical_marker,
        "identity_marker_suitability": identity_marker,
        "safety_marker_requirement": safety_requirement,
        "limitations": limitations,
    }


def select_marker_roles(assessments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    eligible = [row for row in assessments if row.get("present_in_target")]
    selected: list[dict[str, Any]] = []
    if eligible:
        efficacy = max(eligible, key=lambda row: (row["efficacy_marker_suitability"], row["quality_control_marker_suitability"]))
        if efficacy["efficacy_marker_suitability"] >= 4.0:
            selected.append({"compound_name": efficacy["compound_name"], "role": "primary_efficacy_marker"})
        qc = max(eligible, key=lambda row: (row["quality_control_marker_suitability"], row["analytical_marker_suitability"]))
        if qc["quality_control_marker_suitability"] >= 4.0 and qc["compound_name"] not in {row["compound_name"] for row in selected}:
            selected.append({"compound_name": qc["compound_name"], "role": "supporting_quality_marker"})
        identity = max(eligible, key=lambda row: row["identity_marker_suitability"])
        if identity["identity_marker_suitability"] >= 4.0 and identity["compound_name"] not in {row["compound_name"] for row in selected}:
            selected.append({"compound_name": identity["compound_name"], "role": "identity_marker"})
    for row in eligible:
        if row["safety_marker_requirement"] >= 5.0 and row["compound_name"] not in {item["compound_name"] for item in selected}:
            selected.append({"compound_name": row["compound_name"], "role": "safety_control_marker"})
    return selected


def design_standardized_extract(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    configured = context["inputs"].get("standardized_extract") or {}
    if isinstance(configured, list):
        configured = configured[0] if configured else {}
    candidates = load_candidates(project_path)
    candidate_by_name = {name_key(item["canonical_name"]): item for item in candidates}
    ranking = load_ranking(project_path)
    ranking_by_name = {name_key(item["canonical_name"]): item for item in ranking}
    summaries = summarize_content(candidates, load_content_evidence(project_path))
    activities = load_activity_evidence(project_path)
    studies = load_appraised_evidence(project_path) if "study_evidence" in context["inputs"] else []
    assessments = []
    for candidate in candidates:
        keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        candidate_studies = [row for row in studies if name_key(row.get("compound_name")) in keys]
        assessments.append(
            _assess_marker(
                candidate,
                ranking_by_name[name_key(candidate["canonical_name"])],
                summaries[candidate["canonical_name"]],
                activity_for_candidate(candidate, activities),
                candidate_studies,
            )
        )
    assessment_by_name = {name_key(row["compound_name"]): row for row in assessments}
    configured_markers = configured.get("markers") or []
    proposed = configured_markers or select_marker_roles(assessments)
    normalized_markers = []
    for marker in proposed:
        name = str(marker.get("compound_name") or "").strip()
        candidate = candidate_by_name.get(name_key(name))
        if not candidate:
            raise QMarkerError(f"Standardization marker is not in the candidate pool: {name}")
        if candidate.get("needs_review") or candidate.get("related_species_candidate"):
            raise QMarkerError(f"Unconfirmed or related-species-only compounds cannot be v1 standardization markers: {name}")
        minimum = marker.get("recommended_min_fraction")
        maximum = marker.get("recommended_max_fraction")
        if minimum not in (None, "") and maximum not in (None, "") and float(minimum) > float(maximum):
            raise QMarkerError(f"Marker minimum exceeds maximum: {name}")
        assessment = assessment_by_name[name_key(name)]
        normalized_markers.append(
            {
                "compound_name": name,
                "role": marker.get("role") or "supporting_quality_marker",
                "recommended_min_fraction": None if minimum in (None, "") else float(minimum),
                "recommended_max_fraction": None if maximum in (None, "") else float(maximum),
                "analytical_method": marker.get("analytical_method") or (assessment["analytical_methods"][0] if assessment["analytical_methods"] else "method_validation_required"),
                "selection_basis": marker.get("selection_basis") or "multidimensional_marker_suitability",
                **{key: assessment[key] for key in (
                    "efficacy_marker_suitability", "quality_control_marker_suitability", "analytical_marker_suitability",
                    "identity_marker_suitability", "safety_marker_requirement", "limitations",
                )},
            }
        )
    status = "draft_requires_method_and_batch_validation" if normalized_markers else "information_insufficient_no_marker_selected"
    specification = {
        "product_name": configured.get("product_name") or f"{context['manifest'].get('plant', {}).get('name', 'Plant')} standardized extract",
        "target_extract_yield": configured.get("target_extract_yield"),
        "markers": normalized_markers,
        "marker_assessments": assessments,
        "basic_quality_controls": configured.get("basic_quality_controls") or [
            "identity", "chromatographic_fingerprint", "marker_assay", "moisture", "ash", "residual_solvents",
            "microbial_limits", "heavy_metals", "pesticide_residues",
        ],
        "status": status,
        "selection_logic": "Marker roles are selected independently from overall candidate rank using presence, content, efficacy relevance, analytical feasibility, identity value, stability/standard availability, and safety-control need.",
    }
    dump_json(project_path / "outputs" / "standardized_extract_specification.json", specification)
    return specification
