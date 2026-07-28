from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from qmarker_skill.cli import main
from qmarker_skill.project_management import (
    clone_project,
    create_project,
    create_source_reuse_record,
    freeze_project,
    list_projects,
    resume_project,
    validate_frozen_manifest,
    validate_project,
)
from qmarker_skill.research_ledger import (
    assert_evidence_provenance,
    create_search_run_id,
    ledger_paths,
    persist_search_records,
    validate_historical_search_attestation,
)
from qmarker_skill.utils import QMarkerError, canonical_hash, load_json, read_jsonl
from qmarker_skill.web_access import create_web_access_challenge, web_access_status


def _new_project(tmp_path: Path, name: str, mode: str = "synthetic_fixture_mode") -> Path:
    path = tmp_path / name
    create_project(
        path,
        project_name=name,
        plant_name=f"{name} plant",
        plant_part="root",
        extraction_method="70% ethanol",
        research_mode=mode,
    )
    return path


def _verify_live(project: Path) -> dict:
    challenge = create_web_access_challenge(project)
    proof = load_json(project / "inputs" / "web_access_status.json")
    verified_at = datetime.now(timezone.utc)
    sources = [
        {
            "url": f"https://example.org/{page_type}",
            "title": f"{page_type} source",
            "published_at": "2026-01-01",
            "accessed": verified_at.date().isoformat(),
            "opened": True,
            "page_type": page_type,
        }
        for page_type in ("academic", "database", "government", "patent", "company")
    ]
    proof.update(
        {
            "project_id": challenge["project_id"],
            "web_run_id": challenge["web_run_id"],
            "verification_status": "web_access_verified",
            "verified_by_codex_browsing": True,
            "access_mode": "live_search_available",
            "live_search_available": True,
            "verified_at": verified_at.isoformat(),
            "research_cutoff_date": verified_at.date().isoformat(),
            "capabilities": challenge["required_capabilities"],
            "verification_sources": sources,
        }
    )
    (project / "inputs" / "web_access_status.json").write_text(
        json.dumps(proof), encoding="utf-8"
    )
    status = web_access_status(project)
    assert status["web_access_verified"] is True
    return status


def _bundle(project: Path, status: dict) -> tuple[list[dict], list[dict], list[dict]]:
    project_id = yaml.safe_load((project / "project.yaml").read_text())["project_id"]
    search_run_id = create_search_run_id()
    searched_at = datetime.now(timezone.utc).isoformat()
    runs = [
        {
            "project_id": project_id,
            "search_run_id": search_run_id,
            "web_run_id": status.get("web_run_id"),
            "verification_nonce": status.get("verification_nonce"),
            "research_stage": "candidate_deep_research",
            "candidate_or_extract": "Example acid",
            "function_id": "HF01",
            "query": "Example acid immune randomized trial",
            "database_or_search_engine": "PubMed",
            "searched_at": searched_at,
            "results_returned": 2,
            "results_screened": 2,
            "search_status": (
                "synthetic_fixture"
                if status.get("synthetic_fixture")
                else "complete"
            ),
        }
    ]
    results = [
        {
            "project_id": project_id,
            "result_id": "RES-INCLUDED",
            "search_run_id": search_run_id,
            "rank": 1,
            "title": "Included primary study",
            "url": "https://example.org/study",
            "authors": ["A. Author"],
            "published_at": "2025-01-01",
            "source_type": "academic",
            "opened": True,
            "accessed_at": searched_at,
            "screening_decision": "included",
            "exclusion_reason": None,
            "linked_evidence_ids": ["ST-1"],
            "content_hash": canonical_hash("short verified metadata"),
        },
        {
            "project_id": project_id,
            "result_id": "RES-EXCLUDED",
            "search_run_id": search_run_id,
            "rank": 2,
            "title": "Wrong species study",
            "url": "https://example.org/wrong",
            "authors": [],
            "published_at": "2024-01-01",
            "source_type": "academic",
            "opened": False,
            "accessed_at": None,
            "screening_decision": "excluded",
            "exclusion_reason": "wrong_species",
            "linked_evidence_ids": [],
            "content_hash": canonical_hash("result metadata"),
        },
    ]
    sources = [
        {
            "project_id": project_id,
            "source_record_id": "SRC-1",
            "search_run_id": search_run_id,
            "result_id": "RES-INCLUDED",
            "title": "Included primary study",
            "url": "https://example.org/study",
            "source_type": "academic",
            "accessed_at": searched_at,
            "content_hash": canonical_hash("structured extraction"),
            "structured_extract": {"endpoint": "synthetic endpoint"},
            "local_path": None,
        }
    ]
    return runs, results, sources


def test_search_run_ids_are_unique() -> None:
    assert create_search_run_id() != create_search_run_id()


def test_full_search_ledger_preserves_included_and_excluded(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "ledger")
    status = web_access_status(project)
    runs, results, sources = _bundle(project, status)
    imported = persist_search_records(
        project, search_runs=runs, search_results=results, source_records=sources
    )
    paths = ledger_paths(project)
    saved_results = read_jsonl(paths["search_results"])
    assert imported["search_run_ids"] == [runs[0]["search_run_id"]]
    assert {row["screening_decision"] for row in saved_results} == {
        "included",
        "excluded",
    }
    assert all(row["project_id"] == runs[0]["project_id"] for row in saved_results)
    assert read_jsonl(paths["source_records"])[0]["result_id"] == "RES-INCLUDED"


def test_evidence_reverse_trace_reaches_specific_result(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "trace")
    runs, results, sources = _bundle(project, web_access_status(project))
    persist_search_records(
        project, search_runs=runs, search_results=results, source_records=sources
    )
    assert_evidence_provenance(
        project,
        [
            {
                "project_id": runs[0]["project_id"],
                "search_run_id": runs[0]["search_run_id"],
                "result_id": "RES-INCLUDED",
                "source_record_id": "SRC-1",
            }
        ],
    )


def test_historical_search_uses_bound_attestation_not_newest(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "live", "live_research_mode")
    first = _verify_live(project)
    runs, results, sources = _bundle(project, first)
    persist_search_records(
        project, search_runs=runs, search_results=results, source_records=sources
    )
    create_web_access_challenge(project)
    assert validate_historical_search_attestation(project, runs[0]) == []


def test_expired_attestation_cannot_authorize_new_search(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "expired", "live_research_mode")
    _verify_live(project)
    proof_path = project / "inputs" / "web_access_status.json"
    proof = load_json(proof_path)
    expired = datetime.now(timezone.utc) - timedelta(minutes=1)
    proof["expires_at"] = expired.isoformat()
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    challenge_path = project / ".qmarker_runtime" / "web_access_challenge.json"
    challenge = load_json(challenge_path)
    challenge["expires_at"] = expired.isoformat()
    challenge_path.write_text(json.dumps(challenge), encoding="utf-8")
    runs, results, sources = _bundle(project, web_access_status(project))
    with pytest.raises(QMarkerError, match="blocked_no_live_web_access"):
        persist_search_records(
            project, search_runs=runs, search_results=results, source_records=sources
        )


def test_cross_project_search_import_is_rejected(tmp_path: Path) -> None:
    first = _new_project(tmp_path, "first")
    second = _new_project(tmp_path, "second")
    runs, results, sources = _bundle(first, web_access_status(first))
    with pytest.raises(QMarkerError, match="project_id"):
        persist_search_records(
            second, search_runs=runs, search_results=results, source_records=sources
        )


def test_project_registry_lists_two_isolated_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QMARKER_PROJECT_REGISTRY", str(tmp_path / "registry.json"))
    first = _new_project(tmp_path, "alpha")
    second = _new_project(tmp_path, "beta")
    projects = list_projects()
    assert {row["project_path"] for row in projects} == {str(first), str(second)}
    assert len({row["project_id"] for row in projects}) == 2


def test_resume_recovers_interrupted_task_without_restarting_completed(
    tmp_path: Path,
) -> None:
    project = _new_project(tmp_path, "resume")
    project_id = yaml.safe_load((project / "project.yaml").read_text())["project_id"]
    queue_path = project / "outputs" / "task_queue.json"
    queue_path.write_text(
        json.dumps(
            {
                "project_id": project_id,
                "tasks": [
                    {"compound_name": "Done", "status": "completed"},
                    {"compound_name": "Interrupted", "status": "running"},
                ],
            }
        ),
        encoding="utf-8",
    )
    resumed = resume_project(project)
    saved = load_json(queue_path)["tasks"]
    assert saved[0]["status"] == "completed"
    assert saved[1]["status"] == "needs_review"
    assert resumed["recovered_interrupted_tasks"] == ["Interrupted"]


def test_cli_execution_writes_run_manifest(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "runs")
    assert main(["inspect", "--project", str(project)]) == 0
    manifests = list((project / "outputs" / "runs").glob("*/run_manifest.json"))
    assert len(manifests) == 1
    payload = load_json(manifests[0])
    assert payload["project_id"]
    assert payload["command"] == "inspect"
    assert payload["status"] == "completed"
    assert "input_hashes" in payload


def test_frozen_evidence_hash_change_blocks_recompute(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "frozen")
    evidence = project / "inputs" / "study_evidence.csv"
    evidence.write_text(
        "project_id,study_id,url\n"
        + f"{yaml.safe_load((project / 'project.yaml').read_text())['project_id']},ST-1,https://example.org/study\n",
        encoding="utf-8",
    )
    manifest_path = project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    manifest["input_files"]["study_evidence"] = "inputs/study_evidence.csv"
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    freeze_project(project)
    assert validate_frozen_manifest(project)["valid"] is True
    evidence.write_text(evidence.read_text() + "# changed\n", encoding="utf-8")
    assert validate_frozen_manifest(project)["valid"] is False
    status = web_access_status(project)
    assert status["research_status"] == "blocked_frozen_evidence_modified"


def test_legacy_migration_keeps_original_and_does_not_invent_results(
    tmp_path: Path,
) -> None:
    project = _new_project(tmp_path, "legacy")
    search_path = project / "inputs" / "search_log.csv"
    with search_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "search_id",
                "query",
                "database",
                "date_searched",
                "scope",
                "results_screened",
                "status",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "search_id": "OLD-1",
                "query": "old query",
                "database": "Old index",
                "date_searched": "2025-01-01",
                "scope": "identity",
                "results_screened": 8,
                "status": "complete",
            }
        )
    manifest_path = project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    manifest["input_files"]["search_log"] = "inputs/search_log.csv"
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    result = validate_project(project)
    assert result["migration"]["created_records"]["search_runs"] == 1
    assert read_jsonl(project / "inputs" / "search_results.jsonl") == []
    run = read_jsonl(project / "inputs" / "search_runs.jsonl")[0]
    assert run["search_status"] == "legacy_summary_only"
    assert "individual_search_results" in run["legacy_information_missing"]
    assert (
        project
        / "outputs"
        / "migrations"
        / "originals"
        / "inputs"
        / "search_log.csv"
    ).exists()


def test_project_validate_detects_foreign_ledger_record(tmp_path: Path) -> None:
    project = _new_project(tmp_path, "validate")
    (project / "inputs" / "search_results.jsonl").write_text(
        json.dumps({"project_id": "PRJ-FOREIGN", "result_id": "X"}) + "\n",
        encoding="utf-8",
    )
    result = validate_project(project)
    assert result["valid"] is False
    assert any("project_id_mismatch" in error for error in result["errors"])


def test_project_clone_gets_new_id_without_copying_evidence(tmp_path: Path) -> None:
    source = _new_project(tmp_path, "clone-source")
    (source / "inputs" / "study_evidence.csv").write_text(
        "project_id,study_id\nforeign,ST-1\n", encoding="utf-8"
    )
    target = tmp_path / "clone-target"
    result = clone_project(source, target)
    source_id = yaml.safe_load((source / "project.yaml").read_text())["project_id"]
    assert result["project_id"] != source_id
    assert not (target / "inputs" / "study_evidence.csv").exists()
    assert read_jsonl(target / "inputs" / "search_results.jsonl") == []


def test_cross_project_reuse_is_explicit_and_never_direct(tmp_path: Path) -> None:
    source = _new_project(tmp_path, "reuse-source")
    target = _new_project(tmp_path, "reuse-target")
    runs, results, sources = _bundle(source, web_access_status(source))
    persist_search_records(
        source, search_runs=runs, search_results=results, source_records=sources
    )
    record = create_source_reuse_record(
        target,
        source,
        "SRC-1",
        plant_review="different species; applicability unresolved",
        plant_part_review="same named part, not analytically confirmed",
        extraction_review="comparable solvent, different process",
        evidence_object_review="compound source only",
        function_review="HF01 relevance requires new review",
        directness_review="indirect",
        cutoff_review="inside target cutoff",
    )
    assert record["is_direct_evidence"] is False
    assert record["source_project_id"] != record["project_id"]
    assert read_jsonl(target / "inputs" / "source_records.jsonl") == []
