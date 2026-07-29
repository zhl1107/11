from __future__ import annotations

import json
from pathlib import Path

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.health_functions import build_function_matrices
from qmarker_skill.report_generator import _executive_summary_lines
from qmarker_skill.research_potential import (
    assess_research_potential,
    recommendation_for_research_score,
)
from qmarker_skill.scoring import score_candidates


def _row(
    *,
    level: str,
    direction: str = "positive",
    role: str = "compound_direct_function_evidence",
    object_type: str = "compound",
    directness: str = "direct",
    source: str = "https://example.org/study",
) -> dict:
    return {
        "evidence_level": level,
        "finding_direction": direction,
        "function_evidence_role": role,
        "evidence_object_type": object_type,
        "directness": directness,
        "endpoint": "direct target-function endpoint",
        "dose_exposure": "50 mg/kg",
        "appraisal_status": "usable_with_caution",
        "url": source,
        "result": f"{direction} result",
        "supports": "narrow target-function conclusion",
        "independent_group": source,
    }


def test_mechanism_evidence_is_early_signal_but_not_claim_ready() -> None:
    result = assess_research_potential(
        [
            _row(
                level="molecular_docking",
                role="mechanism_support_only",
                object_type="compound",
                directness="indirect",
            )
        ],
        [],
        prioritized=True,
        completed_search=False,
    )
    assert result["research_potential_level"] == "early_signal"
    assert result["research_potential_score"] > 0
    assert result["claim_readiness"] == "insufficient"


def test_cell_evidence_increases_potential_but_not_claim_readiness() -> None:
    blank = assess_research_potential(
        [], [], prioritized=True, completed_search=False
    )
    cell = assess_research_potential(
        [_row(level="cell", role="mechanism_support_only")],
        [],
        prioritized=True,
        completed_search=False,
    )
    assert cell["research_potential_score"] > blank["research_potential_score"]
    assert cell["claim_readiness"] == "insufficient"


def test_positive_animal_result_raises_research_potential() -> None:
    animal = assess_research_potential(
        [_row(level="animal")],
        [],
        prioritized=True,
        completed_search=False,
    )
    assert animal["research_potential_level"] == "promising"
    assert animal["compound_direct_support"] is True
    assert animal["positive_evidence_count"] == 1


def test_null_animal_result_is_not_positive_direct_support() -> None:
    animal = assess_research_potential(
        [_row(level="animal", direction="null")],
        [],
        prioritized=True,
        completed_search=True,
    )
    assert animal["compound_direct_support"] is False
    assert animal["positive_evidence_count"] == 0
    assert animal["null_evidence_count"] == 1


def test_negative_and_contradictory_results_reduce_consistency() -> None:
    positive = assess_research_potential(
        [_row(level="animal")],
        [],
        prioritized=True,
        completed_search=False,
    )
    mixed = assess_research_potential(
        [
            _row(level="animal"),
            _row(
                level="animal",
                direction="negative",
                source="https://example.org/negative",
            ),
            _row(
                level="animal",
                direction="contradictory",
                source="https://example.org/contradictory",
            ),
        ],
        [],
        prioritized=True,
        completed_search=False,
    )
    assert mixed["evidence_consistency"] == "inconsistent"
    assert (
        mixed["research_potential_dimensions"]["evidence_consistency"]
        < positive["research_potential_dimensions"]["evidence_consistency"]
    )


def test_extract_evidence_is_background_not_compound_attribution() -> None:
    extract = assess_research_potential(
        [],
        [
            _row(
                level="animal",
                role="plant_extract_direct_function_evidence",
                object_type="plant_extract",
            )
        ],
        prioritized=True,
        completed_search=False,
    )
    assert extract["extract_level_support"] is True
    assert extract["compound_direct_support"] is False
    assert extract["research_potential_level"] == "early_signal"


def test_missing_regulatory_commercial_and_batch_data_do_not_zero_research() -> None:
    result = assess_research_potential(
        [_row(level="cell", role="mechanism_support_only")],
        [],
        prioritized=True,
        completed_search=False,
    )
    assert result["research_potential_score"] > 0
    assert recommendation_for_research_score(
        result["research_potential_score"], result["research_potential_level"]
    ) != "stop"


def test_incomplete_search_is_not_no_value() -> None:
    result = assess_research_potential(
        [], [], prioritized=False, completed_search=False
    )
    assert result["research_potential_level"] == "not_yet_researched"
    assert "没有科研价值" not in result["research_rationale"]


def test_matrix_has_24_cells_and_recommended_experiment(
    demo_project: Path,
) -> None:
    candidate = {"canonical_name": "Example", "aliases": []}
    rows = [
        {
            "compound_name": "Example",
            "function_id": "HF02",
            **_row(level="cell", role="mechanism_support_only", source="SYNTHETIC-1"),
        }
    ]
    matrices = build_function_matrices(
        demo_project, [candidate], [], rows, []
    )
    assert len(matrices["Example"]) == 24
    assert all(row["recommended_next_experiment"] for row in matrices["Example"])


def test_three_rankings_are_independent_outputs(demo_project: Path) -> None:
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    outputs = demo_project / "outputs"
    research = json.loads(
        (outputs / "research_potential_ranking.json").read_text(encoding="utf-8")
    )
    qmarker = json.loads(
        (outputs / "qmarker_suitability_ranking.json").read_text(encoding="utf-8")
    )
    product = json.loads(
        (outputs / "product_development_readiness_ranking.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(research) == len(qmarker) == len(product) == len(ranking)
    assert all("research_potential_score" in row for row in research)
    assert all("qmarker_suitability_score" in row for row in qmarker)
    assert all("product_development_readiness_score" in row for row in product)


def test_human_summary_has_no_internal_snake_case_or_stop(
    demo_project: Path,
) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    report = "\n".join(_executive_summary_lines(demo_project, {}))
    forbidden = [
        "content_and_marker_value",
        "deep_research:minimum_compound_records",
        "safety_and_regulatory_readiness",
        "traceable_commercial_evidence",
        "regulatory_review_required",
        "research_in_progress",
        "`stop`",
    ]
    assert not any(item in report for item in forbidden)
    assert "有证据的成分×功能潜力总览" in report
    assert "推荐实验" in report


def test_chenpi_style_sparse_case_produces_meaningful_nonzero_directions() -> None:
    hesperidin = assess_research_potential(
        [_row(level="cell", role="mechanism_support_only")],
        [],
        prioritized=True,
        completed_search=False,
    )
    nobiletin = assess_research_potential(
        [
            _row(
                level="molecular_docking",
                role="mechanism_support_only",
                directness="indirect",
            )
        ],
        [],
        prioritized=True,
        completed_search=False,
    )
    tangeretin = assess_research_potential(
        [],
        [
            _row(
                level="patent",
                role="plant_extract_direct_function_evidence",
                object_type="plant_extract",
                directness="partially_direct",
            )
        ],
        prioritized=True,
        completed_search=False,
    )
    assert hesperidin["research_potential_level"] == "early_signal"
    assert nobiletin["research_potential_level"] == "early_signal"
    assert tangeretin["research_potential_level"] == "early_signal"
    assert all(
        item["research_potential_score"] > 0
        for item in (hesperidin, nobiletin, tangeretin)
    )
