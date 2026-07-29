from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.cli import command_all
from qmarker_skill.health_functions import (
    build_function_matrices,
    load_extract_function_matrix,
    load_research_scope,
)
from qmarker_skill.report_generator import generate_compound_report
from qmarker_skill.report_validation import validate_compound_package
from qmarker_skill.research_workflow import (
    create_compound_research_plan,
    import_research_results,
)
from qmarker_skill.product_route import evaluate_product_route
from qmarker_skill.scoring import _auto_scores, score_candidates
from qmarker_skill.task_queue import initialize_queue
from qmarker_skill.utils import QMarkerError
from qmarker_skill.web_access import (
    REQUIRED_CAPABILITIES,
    create_web_access_challenge,
    require_research_access,
    web_access_status,
)


def _real_project(tmp_path: Path) -> Path:
    project = tmp_path / "real"
    project.mkdir()
    (project / "project.yaml").write_text(
        "project_name: real\nplant:\n  name: Testa realis\n  part: root\n  extraction_method: 70% ethanol\n",
        encoding="utf-8",
    )
    return project


def _valid_proof(project: Path) -> tuple[dict, Path]:
    challenge = create_web_access_challenge(project)
    proof_path = Path(challenge["proof_file"])
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof.update(
        {
            "verification_status": "web_access_verified",
            "access_mode": "live_search_available",
            "live_search_available": True,
            "verified_by_codex_browsing": True,
            "verified_at": challenge["created_at"],
            "capabilities": sorted(REQUIRED_CAPABILITIES),
            "verification_sources": [
                {
                    "url": f"https://example.org/{kind}",
                    "title": f"Synthetic opened {kind} page",
                    "published_at": None,
                    "accessed": challenge["created_at"],
                    "page_type": kind,
                    "opened": True,
                }
                for kind in ("academic", "database", "government", "patent", "company")
            ],
        }
    )
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    return challenge, proof_path


def _direct_record(
    *,
    compound: str = "Example",
    function_id: str = "HF02",
    object_type: str = "compound",
    role: str = "compound_direct_function_evidence",
    level: str = "animal",
) -> dict:
    return {
        "compound_name": compound,
        "function_id": function_id,
        "topic": "activity",
        "evidence_level": level,
        "evidence_type": level,
        "function_evidence_role": role,
        "evidence_object_type": object_type,
        "directness": "direct",
        "dose_exposure": "50 mg/kg",
        "function_endpoint": "predefined functional endpoint",
        "appraisal_status": "usable_with_caution",
        "quality_score": 0.55,
        "source_id": f"SYNTHETIC-{compound}-{function_id}-{level}",
    }


def _negative_search(compound: str, function: dict) -> dict:
    return {
        "compound_name": compound,
        "function_id": function["function_id"],
        "official_function_name": function["official_function_name"],
        "search_status": "searched_no_eligible_match",
        "query": f"{compound} {function['official_function_name']}",
        "database_or_search_engine": "synthetic fixture index",
        "searched_at": "2026-07-27",
        "results_screened": 4,
        "included_sources": "[]",
        "excluded_sources": '[{"reason":"not eligible","count":4}]',
    }


def test_expired_web_proof_is_rejected(tmp_path: Path) -> None:
    project = _real_project(tmp_path)
    challenge, proof_path = _valid_proof(project)
    expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    runtime = Path(challenge["runtime_challenge"])
    runtime_data = json.loads(runtime.read_text(encoding="utf-8"))
    runtime_data["expires_at"] = expired
    runtime.write_text(json.dumps(runtime_data), encoding="utf-8")
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof["expires_at"] = expired
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    assert "verification_expired" in web_access_status(project)["verification_failures"]


@pytest.mark.parametrize("field", ["verification_nonce", "run_id"])
def test_nonce_or_run_id_mismatch_is_rejected(tmp_path: Path, field: str) -> None:
    project = _real_project(tmp_path)
    _, proof_path = _valid_proof(project)
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof[field] = "wrong-current-run-value"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    status = web_access_status(project)
    assert status["live_search_available"] is False
    assert f"{field}_mismatch" in status["verification_failures"]


def test_cached_search_only_is_explicitly_blocked(tmp_path: Path) -> None:
    project = _real_project(tmp_path)
    challenge = create_web_access_challenge(project)
    proof_path = Path(challenge["proof_file"])
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof["access_mode"] = "cached_search_only"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    status = web_access_status(project)
    assert status["web_access_status"] == "cached_search_only"
    assert status["research_status"] == "blocked_no_live_web_access"


def test_frozen_evidence_allows_offline_recompute_not_mutation(demo_project: Path) -> None:
    manifest_path = demo_project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("demo_notice", None)
    manifest["research_mode"] = "frozen_evidence_recompute_mode"
    manifest["frozen_evidence"] = {
        "evidence_frozen": True,
        "original_research_cutoff_date": "2026-07-22",
    }
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    status = require_research_access(demo_project, evidence_mutation=False)
    assert status["research_status"] == "derived_from_frozen_evidence"
    with pytest.raises(QMarkerError):
        require_research_access(demo_project, evidence_mutation=True)
    result = command_all(demo_project)
    assert result["web_access"]["derived_from_frozen_evidence"] is True
    report = (demo_project / "outputs" / "final_project_report.md").read_text(
        encoding="utf-8"
    )
    assert "derived_from_frozen_evidence" in report
    assert "2026-07-22" in report


def test_indirect_and_mechanism_evidence_cannot_set_true(demo_project: Path) -> None:
    indirect = _direct_record()
    indirect["directness"] = "indirect"
    mechanism = _direct_record()
    mechanism["function_evidence_role"] = "mechanism_support_only"
    matrices = build_function_matrices(
        demo_project,
        [{"canonical_name": "Example", "aliases": []}],
        [],
        [indirect, mechanism],
        [],
    )
    row = next(row for row in matrices["Example"] if row["function_id"] == "HF02")
    assert row["research_signal_state"] == "true"
    assert row["health_function_support_state"] == "unknown"
    assert row["direct_evidence_count"] == 0
    assert row["function_score"] == 0


def test_extract_evidence_is_not_attributed_to_compound(demo_project: Path) -> None:
    extract = _direct_record(
        compound="whole_extract",
        object_type="plant_extract",
        role="plant_extract_direct_function_evidence",
    )
    matrices = build_function_matrices(
        demo_project,
        [{"canonical_name": "Example", "aliases": []}],
        [],
        [extract],
        [],
    )
    candidate = next(
        row for row in matrices["Example"] if row["function_id"] == "HF02"
    )
    extract_row = next(
        row
        for row in load_extract_function_matrix(demo_project)
        if row["function_id"] == "HF02"
    )
    assert candidate["match_state"] == "unknown"
    assert extract_row["match_state"] == "true"


def test_staged_top_m_top_n_and_english_endpoint_terms(demo_project: Path) -> None:
    local_config = demo_project / "config"
    local_config.mkdir(exist_ok=True)
    scope_path = Path(__file__).resolve().parents[1] / "config" / "research_scope.yaml"
    scope = yaml.safe_load(scope_path.read_text(encoding="utf-8"))
    scope["research_scope"]["screening_top_m"] = 1
    scope["research_scope"]["deep_research_top_n"] = 1
    (local_config / "research_scope.yaml").write_text(
        yaml.safe_dump(scope, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    top = create_compound_research_plan(demo_project, ranking[0]["canonical_name"])
    second = create_compound_research_plan(demo_project, ranking[-1]["canonical_name"])
    assert top["full_24_function_research_prioritized"] is True
    assert top["final_top_n_audit_required"] is True
    assert second["full_24_function_research_prioritized"] is False
    assert all(
        task["status"] == "screening_not_prioritized"
        for task in second["tasks"]
        if task["domain"] == "efficacy"
    )
    hf02 = next(task for task in top["tasks"] if task.get("function_id") == "HF02")
    assert "antioxidant" in hf02["query"].lower()
    assert any(
        term.lower() in hf02["query"].lower()
        for term in ("oxidative", "biomarker", "clinical")
    )


def test_incomplete_search_is_unknown_and_complete_negative_is_false(
    demo_project: Path,
) -> None:
    scope = load_research_scope(demo_project)
    function = scope["functions"][0]
    candidates = [{"canonical_name": "Example", "aliases": []}]
    unknown = build_function_matrices(demo_project, candidates, [], [], [])
    assert unknown["Example"][0]["match_state"] == "unknown"
    false = build_function_matrices(
        demo_project,
        candidates,
        [],
        [],
        [_negative_search("Example", function)],
    )
    assert false["Example"][0]["match_state"] == "false"
    incomplete = _negative_search("Example", function)
    incomplete["included_sources"] = "ranked result set"
    rejected = build_function_matrices(
        demo_project, candidates, [], [], [incomplete]
    )
    assert rejected["Example"][0]["match_state"] == "unknown"


def test_imported_negative_search_preserves_structured_empty_sources(
    demo_project: Path,
) -> None:
    function = load_research_scope(demo_project)["functions"][0]
    source = demo_project / "negative_search.json"
    source.write_text(
        json.dumps([_negative_search("Example", function)], ensure_ascii=False),
        encoding="utf-8",
    )
    import_research_results(demo_project, source, "search_log")
    with (demo_project / "inputs" / "search_log.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))
    imported = next(row for row in rows if row.get("compound_name") == "Example")
    assert imported["included_sources"] == "[]"


def test_different_function_or_candidate_cannot_lend_maturity(
    demo_project: Path,
) -> None:
    scope = load_research_scope(demo_project)
    hf01 = scope["functions"][0]
    hf02 = scope["functions"][1]
    candidates = [
        {"canonical_name": "Candidate A", "aliases": []},
        {"canonical_name": "Candidate B", "aliases": []},
    ]
    build_function_matrices(
        demo_project,
        candidates,
        [],
        [
            _direct_record(compound="Candidate A", function_id=hf02["function_id"]),
            _direct_record(
                compound="Candidate B",
                function_id=hf01["function_id"],
                level="randomized_controlled_trial",
            ),
        ],
        [],
    )
    config = demo_project / "config"
    config.mkdir(exist_ok=True)
    (config / "product_route_rules.yaml").write_text(
        yaml.safe_dump(
            {
                "metadata": {
                    "official_source": "https://example.org/official",
                    "as_of": "2026-07-28",
                    "status": "verified",
                },
                "allowed_health_functions": [
                    row["official_function_name"] for row in scope["functions"]
                ],
                "cosmetic_claims": ["soothing"],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    route = {
        "selected_function": hf02["official_function_name"],
        "candidate_or_extract": "Candidate A",
        "function_routes": [
            {
                "selected_function": hf02["official_function_name"],
                "candidate_or_extract": "Candidate A",
                "product_route": "health_food",
                "function_match_state": True,
                "search_status": "searched_eligible_match",
                "sources": ["SYNTHETIC-Candidate A-HF02-animal"],
                "function_specific_regulatory_status": True,
                "regulatory_sources": ["https://example.org/candidate-a-route"],
            }
        ],
    }
    (demo_project / "inputs" / "route_evidence.yaml").write_text(
        yaml.safe_dump(route, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    result = evaluate_product_route(demo_project)
    assert result["selected_function"] == hf02["official_function_name"]
    assert result["candidate_or_extract"] == "Candidate A"
    assert result["function_specific_highest_level"] == "animal"
    assert {
        row["candidate"] for row in result["supporting_candidate"]
    } == {"Candidate A"}


def test_cosmetic_commercial_score_survives_no_health_function_match() -> None:
    candidate = {
        "canonical_name": "Example",
        "source_types": ["experiment_detected"],
        "source_records": [],
    }
    commercial = [
        {
            "topic": "product",
            "product_route": "cosmetic",
            "source_url": "https://example.org/product",
        }
    ]
    scores, diagnostics = _auto_scores(
        candidate,
        {"records": []},
        [],
        [],
        commercial,
        {},
        health_function_commercial=[],
        cosmetic_commercial=commercial,
    )
    assert diagnostics["health_food_function_market_fit"] == 0
    assert diagnostics["cosmetic_commercial_potential"] > 0
    assert scores["commercial_potential"] > 0


def test_old_validation_version_is_reopened(demo_project: Path) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    queue = initialize_queue(demo_project)
    queue["tasks"][0]["status"] = "completed"
    queue["tasks"][0]["validation"] = {"status": "pass", "validation_version": 4}
    path = demo_project / "outputs" / "task_queue.json"
    path.write_text(json.dumps(queue), encoding="utf-8")
    assert initialize_queue(demo_project)["tasks"][0]["status"] == "needs_review"


def test_function_matrix_validation_rejects_unknown_with_score(
    demo_project: Path,
) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    package = generate_compound_report(demo_project, "Luminolide")
    matrix_path = package / "health_function_matrix.csv"
    with matrix_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    row = next(row for row in rows if row["function_id"] == "HF01")
    row["match_state"] = "unknown"
    row["health_function_support_state"] = "unknown"
    row["function_score"] = "3"
    with matrix_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    result = validate_compound_package(
        demo_project, "Luminolide", package
    )
    assert result["status"] == "needs_review"
    assert any("unknown_must_score_zero" in detail for detail in result["details"])


def test_synthetic_end_to_end_remains_offline(demo_project: Path) -> None:
    result = command_all(demo_project)
    assert result["web_access"]["research_mode"] == "synthetic_fixture_mode"
    assert result["completed_tasks"] == 8
