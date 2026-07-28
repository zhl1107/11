from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.cost_model import run_economics
from qmarker_skill.product_route import evaluate_product_route
from qmarker_skill.scoring import score_candidates
from qmarker_skill.task_queue import initialize_queue, run_queue
from qmarker_skill.utils import QMarkerError


def _rank(project: Path) -> None:
    discover_candidates(project)
    score_candidates(project)


def test_queue_resume(demo_project: Path) -> None:
    _rank(demo_project)
    completed: list[str] = []
    validator = lambda project, name, directory: {"status": "pass", "details": []}
    first = run_queue(demo_project, lambda name: completed.append(name), top_n=2, validator=validator)
    assert len([task for task in first["tasks"] if task["status"] == "completed"]) == 2
    second = run_queue(demo_project, lambda name: completed.append(name), top_n=1, validator=validator)
    assert len([task for task in second["tasks"] if task["status"] == "completed"]) == 3
    assert len(set(completed)) == 3


def test_report_validation_failure_sets_needs_review_and_resume_does_not_repeat_completed(demo_project: Path) -> None:
    _rank(demo_project)
    calls: list[str] = []

    def validator(project: Path, name: str, directory: Path | None) -> dict:
        return {"status": "needs_review" if len(calls) == 1 else "pass", "details": ["synthetic_failure"]}

    first = run_queue(demo_project, lambda name: calls.append(name), top_n=1, validator=validator)
    assert first["tasks"][0]["status"] == "needs_review"
    second = run_queue(
        demo_project,
        lambda name: calls.append(name),
        top_n=1,
        validator=lambda project, name, directory: {"status": "pass", "details": []},
    )
    assert second["tasks"][0]["status"] == "completed"
    third = run_queue(
        demo_project,
        lambda name: calls.append(name),
        top_n=1,
        validator=lambda project, name, directory: {"status": "pass", "details": []},
    )
    assert calls.count(second["tasks"][0]["compound_name"]) == 2
    assert third["tasks"][1]["status"] == "completed"


def test_legacy_completed_task_without_validation_is_downgraded(demo_project: Path) -> None:
    _rank(demo_project)
    queue = initialize_queue(demo_project)
    queue["tasks"][0]["status"] = "completed"
    queue["tasks"][0]["validation"] = None
    (demo_project / "outputs" / "task_queue.json").write_text(json.dumps(queue), encoding="utf-8")
    migrated = initialize_queue(demo_project)
    assert migrated["tasks"][0]["status"] == "needs_review"


def test_route_requires_regulatory_review_without_health_function_config(demo_project: Path) -> None:
    result = evaluate_product_route(demo_project)
    assert result["selected_route"] == "regulatory_review_required"
    assert result["health_food"]["checks"]["regulatory_list_configured"] == "unknown"


def _write_route_case(project: Path, *, cosmetic_safety: bool) -> None:
    from qmarker_skill.health_functions import load_research_scope

    selected_function = load_research_scope(project)["functions"][1]["official_function_name"]
    selected_id = load_research_scope(project)["functions"][1]["function_id"]
    config = project / "config"
    config.mkdir(exist_ok=True)
    (config / "product_route_rules.yaml").write_text(
        yaml.safe_dump(
            {
                "metadata": {
                    "jurisdiction": "China",
                    "as_of": "2026-07-01",
                    "official_source": "https://example.org/official-fixture",
                    "status": "verified",
                },
                "allowed_health_functions": [selected_function],
                "cosmetic_claims": ["soothing"],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    route_path = project / "inputs" / "route_evidence.yaml"
    route_path.write_text(
        yaml.safe_dump({
            "selected_function": selected_function,
            "candidate_or_extract": "extract",
            "function_routes": [{
                "selected_function": selected_function,
                "candidate_or_extract": "extract",
                "product_route": "health_food",
                "function_match_state": False,
                "search_status": "searched_no_eligible_match",
                "sources": ["https://example.org/complete-function-search"],
                "function_specific_regulatory_status": False,
                "regulatory_sources": ["https://example.org/regulatory-review"],
            }],
            "cosmetic_claim_matches": ["soothing"],
            "food_suitability": False,
            "safety_readiness": False,
            "topical_safety": cosmetic_safety,
            "standardization_feasible": True,
            "commercial_meaningful": True,
            "evidence_sources": {
                "cosmetic_claim_matches": ["https://example.org/activity"],
                "food_suitability": ["https://example.org/food"],
                "safety_readiness": ["https://example.org/safety"],
                "topical_safety": ["https://example.org/topical"],
                "standardization_feasible": ["https://example.org/process"],
                "commercial_meaningful": ["https://example.org/commercial"],
            },
        }, sort_keys=False),
        encoding="utf-8",
    )
    search_path = project / "inputs" / "route_search.json"
    search_path.write_text(
        json.dumps(
            [
                {
                    "compound_name": "whole_extract",
                    "function_id": selected_id,
                    "official_function_name": selected_function,
                    "search_status": "searched_no_eligible_match",
                    "query": f"whole extract {selected_function}",
                    "database_or_search_engine": "synthetic fixture index",
                    "searched_at": "2026-07-27",
                    "results_screened": 5,
                    "included_sources": [],
                    "excluded_sources": [{"reason": "not eligible", "count": 5}],
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest_path = project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest.setdefault("input_files", {})["search_log"] = "inputs/route_search.json"
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def test_cosmetic_route_requires_explicit_health_failure_and_cosmetic_success(demo_project: Path) -> None:
    _write_route_case(demo_project, cosmetic_safety=True)
    result = evaluate_product_route(demo_project)
    assert result["health_food"]["viable"] == "false"
    assert result["cosmetic"]["viable"] == "true"
    assert result["selected_route"] == "cosmetic"


def test_both_routes_explicitly_infeasible_become_research_only(demo_project: Path) -> None:
    _write_route_case(demo_project, cosmetic_safety=False)
    result = evaluate_product_route(demo_project)
    assert result["health_food"]["viable"] == "false"
    assert result["cosmetic"]["viable"] == "false"
    assert result["selected_route"] == "research_only"


def test_complete_sourced_search_with_no_match_is_false(demo_project: Path) -> None:
    _write_route_case(demo_project, cosmetic_safety=True)
    route_path = demo_project / "inputs" / "route_evidence.yaml"
    evidence = yaml.safe_load(route_path.read_text(encoding="utf-8"))
    evidence.update({
        "cosmetic_claim_matches": [],
        "cosmetic_claim_match_state": False,
        "cosmetic_claim_search_status": "searched_no_eligible_match",
    })
    evidence["evidence_sources"].update({
        "health_function_match_state": ["https://example.org/health-review"],
        "health_function_search_status": ["https://example.org/health-review"],
        "cosmetic_claim_match_state": ["https://example.org/cosmetic-review"],
        "cosmetic_claim_search_status": ["https://example.org/cosmetic-review"],
    })
    route_path.write_text(yaml.safe_dump(evidence, sort_keys=False), encoding="utf-8")
    result = evaluate_product_route(demo_project)
    assert result["health_food"]["function_match_state"] == "false"
    assert result["cosmetic"]["claim_match_state"] == "false"
    assert result["health_food"]["viable"] == "false"
    assert result["cosmetic"]["viable"] == "false"


def test_mass_balance_raw_requirement_cost_and_scenarios(demo_project: Path) -> None:
    economics = run_economics(demo_project)
    assert economics["estimate_status"] == "pre_feasibility_estimate"
    assert economics["parameter_ledger"]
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


def test_missing_critical_cost_parameter_does_not_emit_precise_unit_cost(demo_project: Path) -> None:
    cost_path = demo_project / "inputs" / "cost_parameters.yaml"
    data = yaml.safe_load(cost_path.read_text(encoding="utf-8"))
    data.pop("raw_material_price_per_kg")
    cost_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    result = run_economics(demo_project)
    assert result["estimate_status"] == "information_insufficient"
    assert result["scenarios"] == []
    assert "cost_per_kg" not in result


def test_optional_v1_cost_categories_are_included(demo_project: Path) -> None:
    cost_path = demo_project / "inputs" / "cost_parameters.yaml"
    data = yaml.safe_load(cost_path.read_text(encoding="utf-8"))
    data.update({
        "equipment_depreciation_total": 10000,
        "maintenance_cleaning_cost_total": 5000,
        "qa_qc_labor_cost_total": 6000,
        "storage_transport_cost_total": 7000,
        "efficacy_safety_regulatory_testing_cost_total": 8000,
        "batch_failure_rate": 0.05,
    })
    cost_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    result = run_economics(demo_project)
    baseline = next(row for row in result["scenarios"] if row["scenario"] == "baseline")
    assert baseline["gross_output_before_batch_failure_kg"] > 1000
    assert baseline["cost_breakdown"]["equipment_depreciation"] == 10000
    assert baseline["mass_balance"]["passes"] is True


def test_decision_grade_requires_traceable_critical_parameters(demo_project: Path) -> None:
    cost_path = demo_project / "inputs" / "cost_parameters.yaml"
    data = yaml.safe_load(cost_path.read_text(encoding="utf-8"))
    data["validated_at_scale"] = True
    data["region"] = "Synthetic CN region"
    critical = [
        "raw_marker_content_fraction", "raw_material_price_per_kg", "crude_extract_yield",
        "concentration_drying_yield", "total_extract_yield", "marker_recovery",
        "target_marker_content_fraction", "batch_raw_capacity_kg",
    ]
    data["parameter_metadata"] = {
        field: {"source_category": "pilot", "date": "2026-07-22", "currency": "CNY", "region": "Synthetic CN region"}
        for field in critical
    }
    for field in ("labor_rate_per_hour", "solvent_price_per_l", "water_price_per_m3", "electricity_price_per_kwh", "steam_price_per_kg"):
        data["parameter_metadata"][field] = {
            "source_category": "local_tariff", "date": "2026-07-22", "currency": "CNY", "region": "Synthetic CN region",
        }
    cost_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    result = run_economics(demo_project)
    assert result["estimate_status"] == "decision_grade"
    assert result["decision_grade_gaps"] == []
