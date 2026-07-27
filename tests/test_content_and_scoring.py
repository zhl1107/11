from __future__ import annotations

from pathlib import Path

import pytest

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.content_evidence import load_content_evidence, mass_fraction
from qmarker_skill.scoring import SCORE_FIELDS, calculate_weighted_score, score_candidates


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [(1, "%", 0.01), (10, "mg/g", 0.01), (10, "g/kg", 0.01), (1000, "mg/kg", 0.001), (1000, "ug/g", 0.001), (1000, "ppm", 0.001)],
)
def test_content_unit_conversion(value: float, unit: str, expected: float) -> None:
    fraction, quantitative, _ = mass_fraction(value, unit)
    assert quantitative is True
    assert fraction == pytest.approx(expected)


def test_relative_peak_area_never_enters_mass_calculation(demo_project: Path) -> None:
    evidence = load_content_evidence(demo_project)
    relative = [row for row in evidence if "peak" in str(row["content_unit"]).lower()]
    assert relative
    assert all(row["mass_fraction"] is None and not row["quantitative_mass_content"] for row in relative)


def test_weighted_score() -> None:
    weights = dict(zip(SCORE_FIELDS, [0.20, 0.15, 0.20, 0.20, 0.15, 0.10]))
    scores = {field: 8 for field in SCORE_FIELDS}
    assert calculate_weighted_score(scores, weights) == 8.0


def test_ranking_and_related_species_downgrade(demo_project: Path) -> None:
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    # Only fixed-allowlist function evidence may lead the research ranking.
    assert ranking[0]["canonical_name"] == "Luminolide"
    assert [row["rank"] for row in ranking] == list(range(1, 9))
    related = next(row for row in ranking if row["canonical_name"] == "Kinasein")
    assert related["plant_and_extract_evidence"] <= 3.0
    assert related["evidence_confidence"] <= 0.4
