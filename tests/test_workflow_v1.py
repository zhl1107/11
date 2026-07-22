from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.research_workflow import DISCOVERY_FIELDS, create_discovery_plan, import_discovery_results, import_research_results
from qmarker_skill.report_validation import validate_compound_package
from qmarker_skill.scoring import _auto_scores, score_candidates
from qmarker_skill.standardized_extract import select_marker_roles
from qmarker_skill.risk_and_judgement import build_judgement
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
    assert related["related_species_candidate"] is True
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
            "efficacy_marker_suitability": 2.0, "quality_control_marker_suitability": 8.5,
            "analytical_marker_suitability": 8.0, "identity_marker_suitability": 5.0, "safety_marker_requirement": 0.0,
        },
        {
            "compound_name": "Rank two", "overall_rank": 2, "present_in_target": True,
            "efficacy_marker_suitability": 8.0, "quality_control_marker_suitability": 6.0,
            "analytical_marker_suitability": 7.0, "identity_marker_suitability": 6.0, "safety_marker_requirement": 0.0,
        },
    ]
    selected = select_marker_roles(assessments)
    primary = next(row for row in selected if row["role"] == "primary_efficacy_marker")
    assert primary["compound_name"] == "Rank two"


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
    source = project / "search.json"
    row = {
        "search_id": "S-001", "database": "Synthetic index", "query": "synthetic query",
        "date_searched": "2026-07-22", "scope": "safety", "results_screened": 3,
        "included": 1, "exclusions": "two irrelevant", "notes": "synthetic fixture",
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
