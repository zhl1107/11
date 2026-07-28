from __future__ import annotations

import statistics
from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import TARGET_PRESENCE_SOURCE_TYPES, name_key
from .content_evidence import load_content_evidence, summarize_content
from .deep_research import load_appraised_evidence
from .input_parser import load_project
from .health_functions import load_function_matrices, load_research_scope
from .product_route import evaluate_product_route
from .scoring import load_ranking
from .utils import QMarkerError, as_bool, dump_json, load_yaml, resolve_config


def _clamp(value: float) -> float:
    return round(max(0.0, min(10.0, value)), 3)


def _traceable_standard(candidate: dict[str, Any]) -> bool:
    return as_bool(candidate.get("reference_standard_available")) and bool(
        candidate.get("reference_standard_source")
    )


def _batch_statistics(
    direct_content: list[dict[str, Any]],
    *,
    minimum_batches: int,
    maximum_cv_percent: float,
) -> dict[str, Any]:
    rows = [
        row
        for row in direct_content
        if row.get("batch_id") not in (None, "")
        and row.get("mass_fraction") is not None
    ]
    by_batch: dict[str, list[float]] = {}
    for row in rows:
        by_batch.setdefault(str(row["batch_id"]), []).append(float(row["mass_fraction"]))
    batch_values = {
        batch: statistics.mean(values)
        for batch, values in by_batch.items()
    }
    values = list(batch_values.values())
    mean = statistics.mean(values) if values else None
    standard_deviation = statistics.stdev(values) if len(values) >= 2 else None
    cv_percent = (
        standard_deviation / mean * 100
        if standard_deviation is not None and mean not in (None, 0)
        else None
    )
    methods = {
        str(row.get("analytical_method") or "").strip()
        for row in rows
        if str(row.get("analytical_method") or "").strip()
    }
    bases = {
        str(row.get("measurement_basis") or "").strip()
        for row in rows
        if str(row.get("measurement_basis") or "").strip()
    }
    same_method = bool(rows) and len(methods) == 1 and all(
        str(row.get("analytical_method") or "").strip() for row in rows
    )
    same_measurement_basis = bool(rows) and len(bases) == 1 and all(
        str(row.get("measurement_basis") or "").strip() for row in rows
    )
    passes = (
        len(batch_values) >= minimum_batches
        and same_method
        and same_measurement_basis
        and cv_percent is not None
        and cv_percent <= maximum_cv_percent
    )
    return {
        "batch_count": len(batch_values),
        "mean_mass_fraction": None if mean is None else round(mean, 10),
        "standard_deviation": None if standard_deviation is None else round(standard_deviation, 10),
        "cv_percent": None if cv_percent is None else round(cv_percent, 3),
        "minimum_mass_fraction": None if not values else min(values),
        "maximum_mass_fraction": None if not values else max(values),
        "same_analytical_method": same_method,
        "same_measurement_basis": same_measurement_basis,
        "analytical_methods": sorted(methods),
        "measurement_bases": sorted(bases),
        "minimum_batches_required": minimum_batches,
        "maximum_cv_percent": maximum_cv_percent,
        "passes_stability_gate": passes,
    }


def _evidence_text(row: dict[str, Any]) -> str:
    fields = (
        "health_direction",
        "target_function_or_claim",
        "claim",
        "intended_claim",
        "endpoint",
        "supports",
        "topic",
        "summary",
    )
    return " ".join(str(row.get(field) or "") for field in fields).casefold()


def _matches_target(row: dict[str, Any], target_function_or_claim: str | None) -> bool:
    target = str(target_function_or_claim or "").strip().casefold()
    if not target:
        return False
    normalized = target.replace("_", " ")
    evidence = _evidence_text(row).replace("_", " ")
    return normalized in evidence or target in _evidence_text(row)


def _route_specific_evidence(
    activities: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    *,
    target_route: str,
    target_function_or_claim: str | None,
) -> tuple[float, float, int, int]:
    if target_route not in {"health_food", "cosmetic"} or not target_function_or_claim:
        return 0.0, 0.0, 0, 0
    matched_studies = [
        row
        for row in studies
        if row.get("domain") == "efficacy"
        and row.get("appraisal_status") != "insufficient"
        and _matches_target(row, target_function_or_claim)
    ]
    matched_activities = [
        row
        for row in activities
        if str(row.get("topic") or "").lower() != "safety"
        and row.get("source_verified_in_project")
        and _matches_target(row, target_function_or_claim)
    ]
    study_score = max([float(row.get("quality_score") or 0) * 10 for row in matched_studies] or [0.0])
    level_weight = {
        "human_clinical": 8.5,
        "human_observational": 7.0,
        "animal": 5.2,
        "cell": 3.8,
        "biochemical": 2.5,
        "network_pharmacology": 1.0,
        "molecular_docking": 0.8,
        "database_prediction": 0.8,
    }
    activity_score = max(
        [level_weight.get(str(row.get("evidence_type")), 0.5) for row in matched_activities]
        or [0.0]
    )
    efficacy_score = _clamp(max(study_score, activity_score))

    safety_rows = [
        row
        for row in studies
        if row.get("domain") == "safety"
        and row.get("appraisal_status") != "insufficient"
        and (
            target_route == "health_food"
            and any(term in _evidence_text(row) for term in ("oral", "food", "ingestion", "食用", "口服"))
            or target_route == "cosmetic"
            and any(term in _evidence_text(row) for term in ("topical", "dermal", "skin", "外用", "皮肤"))
        )
    ]
    safety_score = _clamp(max([float(row.get("quality_score") or 0) * 10 for row in safety_rows] or [0.0]))
    return efficacy_score, safety_score, len(matched_studies) + len(matched_activities), len(safety_rows)


def _assess_marker(
    candidate: dict[str, Any],
    ranking: dict[str, Any],
    content: dict[str, Any],
    activities: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    *,
    target_route: str,
    target_function_or_claim: str | None,
    stability_config: dict[str, Any],
) -> dict[str, Any]:
    records = content.get("records", [])
    quantitative = [row for row in records if row.get("quantitative_mass_content")]
    current_records = [row for row in records if row.get("evidence_level") == "current_project_measured"]
    direct_content = [row for row in quantitative if row.get("evidence_level") == "current_project_measured"]
    methods = sorted({str(row.get("analytical_method")) for row in quantitative if row.get("analytical_method")})
    direct_sources = [
        row
        for row in candidate.get("source_records", [])
        if row.get("is_direct_evidence")
        and not row.get("is_related_species")
        and row.get("source_type") in TARGET_PRESENCE_SOURCE_TYPES
    ]
    experiment_detected = "experiment_detected" in set(candidate.get("source_types", []))
    present = bool(direct_sources or experiment_detected or current_records) and not candidate.get(
        "related_species_only_candidate", candidate.get("related_species_candidate", False)
    )
    content_strength = 1.0 if direct_content else 0.55 if quantitative else 0.0
    standard_available = _traceable_standard(candidate)
    chemical_identifier_available = bool(
        candidate.get("chemical_identifier_available")
        or candidate.get("inchikey")
        or candidate.get("cas")
        or candidate.get("pubchem_cid")
    )
    stability = _batch_statistics(
        direct_content,
        minimum_batches=int(stability_config.get("minimum_batches", 3)),
        maximum_cv_percent=float(stability_config.get("maximum_cv_percent", 15.0)),
    )
    batch_signal = 1.0 if stability["passes_stability_gate"] else 0.0
    route_efficacy, route_safety, route_efficacy_records, route_safety_records = _route_specific_evidence(
        activities,
        studies,
        target_route=target_route,
        target_function_or_claim=target_function_or_claim,
    )
    adverse = [
        row
        for row in studies
        if row.get("domain") == "safety"
        and str(row.get("finding_direction") or "").lower() in {"adverse", "negative"}
    ]
    identity_marker = _clamp(
        (4.0 if present else 0.0)
        + (2.0 if chemical_identifier_available else 0.0)
        + (1.5 if candidate.get("chemical_class") else 0.0)
        - (5.0 if candidate.get("needs_review") else 0.0)
    )
    analytical_marker = _clamp(
        (4.0 if methods else 0.0)
        + (2.0 if standard_available else 0.0)
        + content_strength
    )
    qc_marker = _clamp(
        (3.0 if present else 0.0)
        + 3.0 * content_strength
        + 2.0 * batch_signal
        + 0.2 * analytical_marker
    )
    efficacy_marker = _clamp(
        (2.5 if present else 0.0)
        + 0.55 * route_efficacy
        + 1.5 * content_strength
        + (0.5 if stability["passes_stability_gate"] else 0.0)
    )
    safety_requirement = _clamp(8.0 if adverse else 0.0)
    limitations = []
    if not present:
        limitations.append("target_plant_part_presence_not_directly_verified")
    if not quantitative:
        limitations.append("absolute_content_missing")
    if not methods:
        limitations.append("quantitative_method_missing")
    if not standard_available:
        limitations.append("traceable_reference_standard_not_verified")
    if not stability["passes_stability_gate"]:
        limitations.append("batch_stability_gate_not_met")
    if not route_efficacy:
        limitations.append("route_specific_efficacy_link_not_established")
    if target_route not in {"health_food", "cosmetic"}:
        limitations.append("final_product_route_not_established")
    if not route_safety:
        limitations.append("route_specific_safety_not_established")
    return {
        "compound_name": candidate["canonical_name"],
        "overall_rank": ranking.get("rank"),
        "target_route": target_route,
        "target_function_or_claim": target_function_or_claim,
        "present_in_target": present,
        "best_mass_fraction": content.get("best_mass_fraction"),
        "analytical_methods": methods,
        "chemical_identifier_available": chemical_identifier_available,
        "reference_standard_available": standard_available,
        "reference_standard_supplier": candidate.get("reference_standard_supplier"),
        "reference_standard_grade": candidate.get("reference_standard_grade"),
        "reference_standard_source": candidate.get("reference_standard_source"),
        "batch_stability": stability,
        "route_specific_efficacy_score": route_efficacy,
        "route_specific_safety_score": route_safety,
        "route_specific_efficacy_records": route_efficacy_records,
        "route_specific_safety_records": route_safety_records,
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
    efficacy_eligible = [
        row
        for row in eligible
        if row.get("target_route") in {"health_food", "cosmetic"}
        and float(row.get("route_specific_efficacy_score") or 0) > 0
    ]
    if efficacy_eligible:
        efficacy = max(
            efficacy_eligible,
            key=lambda row: (
                row["efficacy_marker_suitability"],
                row["route_specific_efficacy_score"],
                row["quality_control_marker_suitability"],
            ),
        )
        if efficacy["efficacy_marker_suitability"] >= 4.0:
            selected.append({"compound_name": efficacy["compound_name"], "role": "primary_efficacy_marker"})
    if eligible:
        qc = max(
            eligible,
            key=lambda row: (
                row["quality_control_marker_suitability"],
                row["analytical_marker_suitability"],
            ),
        )
        if qc["quality_control_marker_suitability"] >= 4.0 and qc["compound_name"] not in {
            row["compound_name"] for row in selected
        }:
            selected.append({"compound_name": qc["compound_name"], "role": "supporting_quality_marker"})
        identity = max(eligible, key=lambda row: row["identity_marker_suitability"])
        if identity["identity_marker_suitability"] >= 4.0 and identity["compound_name"] not in {
            row["compound_name"] for row in selected
        }:
            selected.append({"compound_name": identity["compound_name"], "role": "identity_marker"})
    for row in eligible:
        if row["safety_marker_requirement"] >= 5.0 and row["compound_name"] not in {
            item["compound_name"] for item in selected
        }:
            selected.append({"compound_name": row["compound_name"], "role": "safety_control_marker"})
    return selected


def design_standardized_extract(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    configured = context["inputs"].get("standardized_extract") or {}
    if isinstance(configured, list):
        configured = configured[0] if configured else {}
    route = evaluate_product_route(project_path)
    selected_route = str(route.get("selected_route") or "unknown")
    established_route = selected_route if selected_route in {"health_food", "cosmetic"} else ""
    target_route = established_route or str(configured.get("target_route") or selected_route or "unknown")
    route_group = route.get(target_route) or {}
    route_matches = route_group.get("matches") or []
    target_function_or_claim = configured.get("target_function_or_claim") or (
        route_matches[0] if route_matches else None
    )
    scoring_config = load_yaml(resolve_config(project_path, "scoring.yaml"))
    stability_config = scoring_config.get("marker_selection", {}).get("batch_stability", {})
    research_scope = load_research_scope(project_path)
    fixed_function_names = {
        item["official_function_name"] for item in research_scope["functions"]
    }
    function_matrices = load_function_matrices(project_path)

    candidates = load_candidates(project_path)
    candidate_by_name = {name_key(item["canonical_name"]): item for item in candidates}
    ranking = load_ranking(project_path)
    ranking_by_name = {name_key(item["canonical_name"]): item for item in ranking}
    summaries = summarize_content(candidates, load_content_evidence(project_path))
    activities = load_activity_evidence(project_path)
    studies = load_appraised_evidence(project_path) if "study_evidence" in context["inputs"] else []
    assessments = []
    for candidate in candidates:
        keys = {
            name_key(candidate["canonical_name"]),
            *[name_key(alias) for alias in candidate.get("aliases", [])],
        }
        candidate_studies = [
            row for row in studies if name_key(row.get("compound_name")) in keys
        ]
        assessment = _assess_marker(
                candidate,
                ranking_by_name[name_key(candidate["canonical_name"])],
                summaries[candidate["canonical_name"]],
                activity_for_candidate(candidate, activities),
                candidate_studies,
                target_route=target_route,
                target_function_or_claim=target_function_or_claim,
                stability_config=stability_config,
            )
        if target_route == "health_food":
            matched_row = next(
                (
                    row
                    for row in function_matrices.get(candidate["canonical_name"], [])
                    if row.get("official_function_name") == target_function_or_claim
                    and row.get("match_state") == "true"
                ),
                None,
            )
            matched = matched_row is not None
            if target_function_or_claim not in fixed_function_names or not matched:
                assessment["route_specific_efficacy_score"] = 0.0
                assessment["route_specific_efficacy_records"] = 0
                assessment["efficacy_marker_suitability"] = min(
                    float(assessment["efficacy_marker_suitability"]), 3.0
                )
                assessment["limitations"].append(
                    "fixed_24_function_match_not_established"
                )
            else:
                matrix_score = float(matched_row.get("function_score") or 0)
                assessment["route_specific_efficacy_score"] = max(
                    float(assessment["route_specific_efficacy_score"]), matrix_score
                )
                assessment["route_specific_efficacy_records"] = max(
                    int(assessment["route_specific_efficacy_records"]),
                    int(matched_row.get("direct_evidence_count") or 0),
                )
                assessment["efficacy_marker_suitability"] = _clamp(
                    float(assessment["efficacy_marker_suitability"]) + 0.55 * matrix_score
                )
        assessments.append(assessment)
    assessment_by_name = {name_key(row["compound_name"]): row for row in assessments}
    configured_markers = configured.get("markers") or []
    proposed = configured_markers or select_marker_roles(assessments)
    normalized_markers = []
    for marker in proposed:
        name = str(marker.get("compound_name") or "").strip()
        candidate = candidate_by_name.get(name_key(name))
        if not candidate:
            raise QMarkerError(f"Standardization marker is not in the candidate pool: {name}")
        if candidate.get("needs_review") or candidate.get(
            "related_species_only_candidate", candidate.get("related_species_candidate", False)
        ):
            raise QMarkerError(
                f"Unconfirmed or related-species-only compounds cannot be v1 standardization markers: {name}"
            )
        minimum = marker.get("recommended_min_fraction")
        maximum = marker.get("recommended_max_fraction")
        if minimum not in (None, "") and maximum not in (None, "") and float(minimum) > float(maximum):
            raise QMarkerError(f"Marker minimum exceeds maximum: {name}")
        assessment = assessment_by_name[name_key(name)]
        role = marker.get("role") or "supporting_quality_marker"
        if role == "primary_efficacy_marker" and (
            target_route not in {"health_food", "cosmetic"}
            or not target_function_or_claim
            or float(assessment["route_specific_efficacy_score"]) <= 0
            or (
                target_route == "health_food"
                and target_function_or_claim not in fixed_function_names
            )
        ):
            role = "candidate_efficacy_marker_requires_route_validation"
        normalized_markers.append(
            {
                "compound_name": name,
                "role": role,
                "recommended_min_fraction": None if minimum in (None, "") else float(minimum),
                "recommended_max_fraction": None if maximum in (None, "") else float(maximum),
                "analytical_method": marker.get("analytical_method")
                or (
                    assessment["analytical_methods"][0]
                    if assessment["analytical_methods"]
                    else "method_validation_required"
                ),
                "selection_basis": marker.get("selection_basis")
                or "route_aligned_multidimensional_marker_suitability",
                **{
                    key: assessment[key]
                    for key in (
                        "target_route",
                        "target_function_or_claim",
                        "route_specific_efficacy_score",
                        "route_specific_safety_score",
                        "efficacy_marker_suitability",
                        "quality_control_marker_suitability",
                        "analytical_marker_suitability",
                        "identity_marker_suitability",
                        "safety_marker_requirement",
                        "batch_stability",
                        "limitations",
                    )
                },
            }
        )
    route_aligned_primary = any(
        marker["role"] == "primary_efficacy_marker" for marker in normalized_markers
    )
    if not normalized_markers:
        status = "information_insufficient_no_marker_selected"
    elif not established_route or not route_aligned_primary:
        status = "draft_requires_route_and_efficacy_validation"
    else:
        status = "draft_requires_method_safety_and_batch_validation"
    specification = {
        "project_id": context["manifest"].get("project_id"),
        "product_name": configured.get("product_name")
        or f"{context['manifest'].get('plant', {}).get('name', 'Plant')} standardized extract",
        "target_extract_yield": configured.get("target_extract_yield"),
        "target_route": target_route,
        "route_decision": selected_route,
        "target_function_or_claim": target_function_or_claim,
        "markers": normalized_markers,
        "marker_assessments": assessments,
        "basic_quality_controls": configured.get("basic_quality_controls")
        or [
            "identity",
            "chromatographic_fingerprint",
            "marker_assay",
            "moisture",
            "ash",
            "residual_solvents",
            "microbial_limits",
            "heavy_metals",
            "pesticide_residues",
        ],
        "status": status,
        "selection_logic": (
            "Marker roles are selected independently from overall rank using verified target presence, "
            "route-specific efficacy and safety, absolute content, traceable reference-standard evidence, "
            "analytical feasibility, and comparable multi-batch CV."
        ),
    }
    dump_json(project_path / "outputs" / "standardized_extract_specification.json", specification)
    return specification
