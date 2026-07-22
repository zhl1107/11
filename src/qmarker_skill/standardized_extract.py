from __future__ import annotations

from pathlib import Path
from typing import Any

from .candidate_discovery import load_candidates
from .content_evidence import load_content_evidence, summarize_content
from .input_parser import load_project
from .scoring import load_ranking
from .utils import QMarkerError, dump_json


def design_standardized_extract(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    configured = context["inputs"].get("standardized_extract") or {}
    if isinstance(configured, list):
        configured = configured[0] if configured else {}
    candidates = load_candidates(project_path)
    candidate_by_name = {item["canonical_name"].casefold(): item for item in candidates}
    ranking = load_ranking(project_path)
    summaries = summarize_content(candidates, load_content_evidence(project_path))
    markers = configured.get("markers") or []
    if not markers:
        viable = [
            row for row in ranking
            if not row.get("needs_review")
            and not row.get("related_species_candidate")
            and summaries[row["canonical_name"]].get("quantitative_record_count", 0) > 0
        ]
        markers = [
            {
                "compound_name": row["canonical_name"],
                "role": "primary_efficacy_marker" if index == 0 else "supporting_quality_marker",
                "recommended_min_fraction": None,
                "recommended_max_fraction": None,
                "analytical_method": "method_validation_required",
            }
            for index, row in enumerate(viable[:2])
        ]
    normalized_markers = []
    for marker in markers:
        name = str(marker.get("compound_name") or "").strip()
        candidate = candidate_by_name.get(name.casefold())
        if not candidate:
            raise QMarkerError(f"标准化标志物不在候选池中: {name}")
        if candidate.get("needs_review") or candidate.get("related_species_candidate"):
            raise QMarkerError(f"身份未确认或仅来自近缘植物的成分不能作为 v1 标准化标志物: {name}")
        minimum = marker.get("recommended_min_fraction")
        maximum = marker.get("recommended_max_fraction")
        if minimum not in (None, "") and maximum not in (None, "") and float(minimum) > float(maximum):
            raise QMarkerError(f"标志物含量下限高于上限: {name}")
        normalized_markers.append(
            {
                "compound_name": name,
                "role": marker.get("role") or "supporting_quality_marker",
                "recommended_min_fraction": None if minimum in (None, "") else float(minimum),
                "recommended_max_fraction": None if maximum in (None, "") else float(maximum),
                "analytical_method": marker.get("analytical_method") or "method_validation_required",
                "selection_basis": marker.get("selection_basis") or "ranking_plus_quantitative_evidence",
            }
        )
    specification = {
        "product_name": configured.get("product_name") or f"{context['manifest'].get('plant', {}).get('name', 'Plant')} standardized extract",
        "target_extract_yield": configured.get("target_extract_yield"),
        "markers": normalized_markers,
        "basic_quality_controls": configured.get("basic_quality_controls")
        or ["identity", "marker_assay", "moisture", "ash", "residual_solvents", "microbial_limits", "heavy_metals", "pesticide_residues"],
        "status": "draft_requires_method_and_batch_validation",
    }
    dump_json(project_path / "outputs" / "standardized_extract_specification.json", specification)
    return specification

