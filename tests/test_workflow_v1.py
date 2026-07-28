from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.compound_normalization import merge_candidates
from qmarker_skill.research_workflow import DISCOVERY_FIELDS, create_discovery_plan, import_discovery_results, import_research_results
from qmarker_skill.report_validation import validate_compound_package
from qmarker_skill.scoring import _auto_scores, score_candidates
from qmarker_skill.standardized_extract import _assess_marker, select_marker_roles
from qmarker_skill.risk_and_judgement import build_judgement, build_project_judgement
from qmarker_skill.utils import QMarkerError


def _plant_only(tmp_path: Path) -> Path:
    project = tmp_path / "plant_only"
    project.mkdir()
    (project / "project.yaml").write_text(
        "project_name: plant only\nplant:\n  name: Minimalis testii\n  synonyms: [M. testii]\n  part: root\n  extraction_method: 70% ethanol\n",
        encoding="utf-8",
    )
    return project


def test_plant_only_generates_executable_discovery_tasks(tmp_path: Path) -> None:
    project = _plant_only(tmp_path)
    plan = create_discovery_plan(project)
    assert len(plan["tasks"]) >= 6
    assert all(task["status"] == "pending" and task["query"] for task in plan["tasks"])
    assert plan["network_execution"] == "required_by_codex_not_python"
    assert (project / "inputs" / "discovery_candidates.csv").exists()
    stored = json.loads((project / "outputs" / "research_tasks" / "discovery_plan.json").read_text(encoding="utf-8"))
    assert stored["writeback_file"] == "inputs/discovery_candidates.csv"


def test_discovery_results_import_deduplicates_and_downgrades_related_species(tmp_path: Path) -> None:
    project = _plant_only(tmp_path)
    create_discovery_plan(project)
    source = project / "codex_discovery.csv"
    rows = [
        {
            "record_id": "D1", "compound_name": "Example acid", "canonical_name": "Example acid",
            "source_type": "literature_reported", "source_title": "Direct chemistry study",
            "source_url": "https://example.org/direct", "target_plant": "Minimalis testii", "plant_part": "root",
            "extraction_method": "70% ethanol", "is_direct_evidence": "true", "is_related_species": "false",
            "identity_confidence": "high", "needs_review": "false",
        },
        {
            "record_id": "D2", "compound_name": "Related glycoside", "canonical_name": "Related glycoside",
            "source_type": "related_species_inferred", "source_title": "Related species chemistry study",
            "doi": "10.0000/synthetic", "target_plant": "Minimalis cognata", "plant_part": "root",
            "extraction_method": "70% ethanol", "is_direct_evidence": "true", "is_related_species": "true",
            "identity_confidence": "medium", "needs_review": "false",
        },
        {
            "record_id": "D3", "compound_name": "Example acid", "canonical_name": "Example acid",
            "source_type": "literature_reported", "source_title": "Direct chemistry study",
            "source_url": "https://example.org/direct", "target_plant": "Minimalis testii", "plant_part": "root",
            "extraction_method": "70% ethanol", "is_direct_evidence": "true", "identity_confidence": "high",
        },
    ]
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=DISCOVERY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    result = import_discovery_results(project, source)
    assert result["candidate_count"] == 2
    candidates = discover_candidates(project)
    related = next(row for row in candidates if row["canonical_name"] == "Related glycoside")
    assert related["has_related_species_evidence"] is True
    assert related["related_species_only_candidate"] is True
    assert related["needs_review"] is True
    assert related["source_records"][0]["is_direct_evidence"] is False
    assert len(next(row for row in candidates if row["canonical_name"] == "Example acid")["source_records"]) == 1


def test_unknown_peak_cannot_be_automatically_named(tmp_path: Path) -> None:
    project = _plant_only(tmp_path)
    source = project / "bad.json"
    source.write_text(json.dumps([{
        "compound_name": "Unknown peak 7", "canonical_name": "Made-up acid",
        "source_type": "experiment_detected", "source_title": "Project LC-MS result", "source_id": "LAB-7",
    }]), encoding="utf-8")
    with pytest.raises(QMarkerError, match="automatically name an unknown peak"):
        import_discovery_results(project, source)


def test_efficacy_records_do_not_increase_safety_score() -> None:
    candidate = {"canonical_name": "Example acid", "aliases": [], "source_types": ["experiment_detected"], "source_records": []}
    studies = [
        {
            "domain": "efficacy", "appraisal_status": "ready", "quality_score": 0.8,
            "evidence_level": "animal", "url": f"https://example.org/effect/{index}", "result": "positive result",
        }
        for index in range(12)
    ]
    scores, diagnostics = _auto_scores(candidate, {"records": []}, [], studies, [], {})
    assert scores["scientific_value"] > 0
    assert scores["safety_and_regulatory_readiness"] == 0
    assert diagnostics["safety_readiness"] == 0


def test_missing_commercial_evidence_is_not_scored_high() -> None:
    candidate = {"canonical_name": "Example acid", "aliases": [], "source_types": ["experiment_detected"], "source_records": []}
    scores, diagnostics = _auto_scores(candidate, {"records": []}, [], [], [], {})
    assert scores["commercial_potential"] == 0
    assert diagnostics["commercial_traceable_records"] == 0


def test_ranking_does_not_require_manual_compound_scores(demo_project: Path) -> None:
    import yaml

    manifest_path = demo_project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["input_files"].pop("compound_scores", None)
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    assert len(ranking) == 8
    assert all("automated_evidence_score" in row and "final_score" in row for row in ranking)
    assert all(row["manual_expert_adjustment"] == 0 for row in ranking)


def test_marker_selection_is_not_a_copy_of_overall_rank() -> None:
    assessments = [
        {
                "compound_name": "Rank one", "overall_rank": 1, "present_in_target": True,
                "target_route": "cosmetic", "route_specific_efficacy_score": 2.0,
                "efficacy_marker_suitability": 2.0, "quality_control_marker_suitability": 8.5,
            "analytical_marker_suitability": 8.0, "identity_marker_suitability": 5.0, "safety_marker_requirement": 0.0,
        },
        {
                "compound_name": "Rank two", "overall_rank": 2, "present_in_target": True,
                "target_route": "cosmetic", "route_specific_efficacy_score": 8.0,
                "efficacy_marker_suitability": 8.0, "quality_control_marker_suitability": 6.0,
            "analytical_marker_suitability": 7.0, "identity_marker_suitability": 6.0, "safety_marker_requirement": 0.0,
        },
    ]
    selected = select_marker_roles(assessments)
    primary = next(row for row in selected if row["role"] == "primary_efficacy_marker")
    assert primary["compound_name"] == "Rank two"


def test_global_regulatory_framework_does_not_score_candidate() -> None:
    candidate = {
        "canonical_name": "Example acid",
        "aliases": [],
        "source_types": ["experiment_detected"],
        "source_records": [],
    }
    config = {
        "metadata": {
            "official_source": "https://example.org/official",
            "as_of": "2026-07-23",
            "status": "verified",
        }
    }
    scores, diagnostics = _auto_scores(candidate, {"records": []}, [], [], [], config)
    assert diagnostics["regulatory_evidence"]["framework_current"] is True
    assert diagnostics["regulatory_readiness"] == 0
    assert scores["safety_and_regulatory_readiness"] == 0


def test_direct_target_evidence_releases_related_species_only_status() -> None:
    records = [
        {
            "compound_name": "Example glycoside",
            "source_type": "related_species_inferred",
            "source_id": "RELATED-1",
            "is_related_species": True,
            "needs_review": True,
        },
        {
            "compound_name": "Example glycoside",
            "source_type": "literature_reported",
            "source_id": "DIRECT-1",
            "is_direct_evidence": True,
            "is_related_species": False,
        },
    ]
    candidate = merge_candidates(records)[0]
    assert candidate["has_related_species_evidence"] is True
    assert candidate["related_species_only_candidate"] is False
    assert candidate["needs_review"] is False


def _marker_candidate(**updates: object) -> dict:
    candidate = {
        "canonical_name": "Example marker",
        "aliases": [],
        "source_types": ["experiment_detected"],
        "source_records": [],
        "needs_review": False,
        "related_species_only_candidate": False,
    }
    candidate.update(updates)
    return candidate


def _assess(candidate: dict, records: list[dict], activities: list[dict] | None = None) -> dict:
    return _assess_marker(
        candidate,
        {"rank": 1},
        {"records": records, "best_mass_fraction": records[0].get("mass_fraction") if records else None},
        activities or [],
        [],
        target_route="cosmetic",
        target_function_or_claim="soothing",
        stability_config={"minimum_batches": 3, "maximum_cv_percent": 15},
    )


def test_user_provided_does_not_prove_target_presence() -> None:
    assessment = _assess(
        _marker_candidate(source_types=["user_provided"]),
        [],
    )
    assert assessment["present_in_target"] is False


def test_chemical_identifier_does_not_prove_reference_standard_availability() -> None:
    record = {
        "evidence_level": "current_project_measured",
        "quantitative_mass_content": True,
        "mass_fraction": 0.01,
        "analytical_method": "HPLC",
    }
    assessment = _assess(
        _marker_candidate(cas="50-00-0", pubchem_cid="712"),
        [record],
    )
    assert assessment["chemical_identifier_available"] is True
    assert assessment["reference_standard_available"] is False
    assert "traceable_reference_standard_not_verified" in assessment["limitations"]


def test_high_cv_batches_do_not_receive_stability_bonus() -> None:
    def rows(values: list[float]) -> list[dict]:
        return [
            {
                "evidence_level": "current_project_measured",
                "quantitative_mass_content": True,
                "mass_fraction": value,
                "analytical_method": "validated HPLC",
                "measurement_basis": "dry extract",
                "batch_id": f"B{index}",
            }
            for index, value in enumerate(values, start=1)
        ]

    unstable = _assess(_marker_candidate(), rows([0.005, 0.010, 0.020]))
    stable = _assess(_marker_candidate(), rows([0.0098, 0.0100, 0.0102]))
    assert unstable["batch_stability"]["cv_percent"] > 15
    assert unstable["batch_stability"]["passes_stability_gate"] is False
    assert stable["batch_stability"]["passes_stability_gate"] is True
    assert stable["quality_control_marker_suitability"] > unstable["quality_control_marker_suitability"]


def test_primary_efficacy_marker_matches_target_route_and_claim() -> None:
    record = {
        "evidence_level": "current_project_measured",
        "quantitative_mass_content": True,
        "mass_fraction": 0.01,
        "analytical_method": "HPLC",
    }
    lipid = _assess(
        _marker_candidate(canonical_name="Oral lipid marker"),
        [record],
        [{
            "topic": "activity",
            "health_direction": "lipid lowering",
            "evidence_type": "human_clinical",
            "source_verified_in_project": True,
        }],
    )
    soothing = _assess(
        _marker_candidate(canonical_name="Soothing marker"),
        [record],
        [{
            "topic": "activity",
            "health_direction": "soothing",
            "evidence_type": "cell",
            "source_verified_in_project": True,
        }],
    )
    selected = select_marker_roles([lipid, soothing])
    primary = next(row for row in selected if row["role"] == "primary_efficacy_marker")
    assert lipid["route_specific_efficacy_score"] == 0
    assert primary["compound_name"] == "Soothing marker"


def test_project_red_team_can_override_high_project_score() -> None:
    result = build_project_judgement(
        [{"canonical_name": "Top marker", "recommendation": "prioritize"}],
        [],
        {"selected_route": "health_food"},
        {"markers": [{"compound_name": "Top marker", "role": "primary_efficacy_marker"}]},
        {"estimate_status": "information_insufficient", "scenarios": []},
    )
    assert result["score_based_project_recommendation"] == "prioritize"
    assert result["red_team_project_recommendation"] == "collect_more_evidence"
    assert "project_cost_information_insufficient" in result["override_reasons"]


def test_candidate_deduplication_is_input_order_independent() -> None:
    rows = [
        {
            "compound_name": "Alpha acid",
            "alias": "AA",
            "cas": "123-45-6",
            "source_type": "literature_reported",
            "source_id": "L1",
        },
        {
            "compound_name": "AA",
            "pubchem_cid": "999",
            "source_type": "experiment_detected",
            "source_id": "E1",
        },
        {
            "compound_name": "Alpha acid",
            "cas": "123-45-6",
            "pubchem_cid": "999",
            "source_type": "database_reported",
            "source_id": "D1",
        },
    ]
    assert merge_candidates(rows) == merge_candidates(list(reversed(rows)))


def test_identifier_conflict_is_not_force_merged() -> None:
    candidates = merge_candidates([
        {
            "compound_name": "Conflict acid",
            "cas": "111-11-1",
            "source_type": "literature_reported",
            "source_id": "S1",
        },
        {
            "compound_name": "Conflict acid",
            "cas": "222-22-2",
            "source_type": "database_reported",
            "source_id": "S2",
        },
    ])
    assert len(candidates) == 2
    assert all(candidate["needs_review"] for candidate in candidates)
    assert all("conflicting_cas" in candidate["observations"] for candidate in candidates)


def test_red_team_can_override_high_score_recommendation() -> None:
    judgement = build_judgement(
        {"canonical_name": "Unresolved", "needs_review": True, "related_species_candidate": True},
        {"recommendation": "prioritize"},
        [],
        [],
    )
    assert judgement["score_based_recommendation"] == "prioritize"
    assert judgement["red_team_recommendation"] == "research_only"
    assert "candidate_supported_only_by_related_species" in judgement["override_reason"]


def test_research_results_import_is_idempotent(tmp_path: Path) -> None:
    project = _plant_only(tmp_path)
    manifest = yaml.safe_load((project / "project.yaml").read_text(encoding="utf-8"))
    manifest["research_mode"] = "synthetic_fixture"
    manifest["demo_notice"] = "Synthetic fixture used for import idempotency."
    (project / "project.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8"
    )
    source = project / "search.json"
    row = {
        "search_id": "S-001", "database": "Synthetic index", "query": "synthetic query",
        "date_searched": "2026-07-22", "scope": "safety", "results_screened": 3,
        "included": [{
            "url": "https://example.org/source",
            "title": "Synthetic opened source",
            "opened": True,
            "accessed": "2026-07-22",
            "source_type": "synthetic_fixture",
        }], "exclusions": "two irrelevant", "notes": "synthetic fixture",
        "status": "complete", "source_url": "https://example.org/search-method",
    }
    source.write_text(json.dumps([row]), encoding="utf-8")
    import_research_results(project, source, "search_log")
    import_research_results(project, source, "search_log")
    with (project / "inputs" / "search_log.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1


def test_incomplete_compound_package_fails_validation(tmp_path: Path) -> None:
    project = _plant_only(tmp_path)
    directory = project / "outputs" / "compounds" / "001_incomplete"
    directory.mkdir(parents=True)
    result = validate_compound_package(project, "Incomplete", directory)
    assert result["status"] == "needs_review"
    assert result["checks"]["required_files"] is False
