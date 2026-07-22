from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.cost_model import run_economics
from qmarker_skill.product_route import evaluate_product_route
from qmarker_skill.scoring import score_candidates
from qmarker_skill.task_queue import run_queue
from qmarker_skill.utils import QMarkerError


def _rank(project: Path) -> None:
    discover_candidates(project)
    score_candidates(project)


def test_queue_resume(demo_project: Path) -> None:
    _rank(demo_project)
    completed: list[str] = []
    first = run_queue(demo_project, lambda name: completed.append(name), top_n=2)
    assert len([task for task in first["tasks"] if task["status"] == "completed"]) == 2
    second = run_queue(demo_project, lambda name: completed.append(name), top_n=1)
    assert len([task for task in second["tasks"] if task["status"] == "completed"]) == 3
    assert len(set(completed)) == 3


def test_route_falls_back_to_cosmetic_without_health_function_config(demo_project: Path) -> None:
    result = evaluate_product_route(demo_project)
    assert result["selected_route"] == "cosmetic"
    assert result["health_food"]["checks"]["regulatory_list_configured"] is False
    assert result["cosmetic"]["viable"] is True


def test_mass_balance_raw_requirement_cost_and_scenarios(demo_project: Path) -> None:
    economics = run_economics(demo_project)
    assert len(economics["scenarios"]) == 3
    baseline = next(item for item in economics["scenarios"] if item["scenario"] == "baseline")
    assert baseline["raw_material_required_kg"] == pytest.approx(5000)
    assert baseline["crude_extract_kg"] == pytest.approx(1500)
    assert baseline["after_concentration_drying_kg"] == pytest.approx(1125)
    assert baseline["standardization_step_yield"] == pytest.approx(1000 / 1125)
    assert baseline["total_batches"] == 3
    assert baseline["mass_balance"]["passes"] is True
    assert baseline["total_cost"] > 0
    assert baseline["cost_per_kg"] == pytest.approx(baseline["total_cost"] / 1000)
    assert economics["key_cost_parameters"]


def test_impossible_marker_specification_raises(demo_project: Path) -> None:
    cost_path = demo_project / "inputs" / "cost_parameters.yaml"
    data = yaml.safe_load(cost_path.read_text(encoding="utf-8"))
    data["target_marker_content_fraction"] = 0.10
    cost_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    with pytest.raises(QMarkerError, match="目标规格不可实现"):
        run_economics(demo_project)
