from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.cli import command_all
from qmarker_skill.health_functions import build_function_matrices, load_research_scope
from qmarker_skill.report_generator import generate_compound_report
from qmarker_skill.scoring import score_candidates
from qmarker_skill.product_route import evaluate_product_route
from qmarker_skill.standardized_extract import design_standardized_extract
from qmarker_skill.utils import QMarkerError
from qmarker_skill.web_access import (
    REQUIRED_CAPABILITIES,
    create_web_access_challenge,
    require_live_web_access,
    web_access_status,
)


def _real_project(tmp_path: Path) -> Path:
    project = tmp_path / "real_project"
    project.mkdir()
    (project / "project.yaml").write_text(
        "project_name: real\nplant:\n  name: Testa realis\n  part: root\n  extraction_method: 70% ethanol\n",
        encoding="utf-8",
    )
    return project


def _write_valid_live_proof(project: Path) -> Path:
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
            "research_cutoff_date": challenge["created_at"],
            "capabilities": sorted(REQUIRED_CAPABILITIES),
            "verification_sources": [
                {
                    "url": f"https://example.org/{page_type}",
                    "title": f"Synthetic opened {page_type} page",
                    "published_at": None,
                    "accessed": challenge["created_at"],
                    "page_type": page_type,
                    "opened": True,
                }
                for page_type in ("academic", "database", "government", "patent", "company")
            ],
        }
    )
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    return proof_path


def test_unverified_live_web_blocks_real_research(tmp_path: Path) -> None:
    project = _real_project(tmp_path)
    with pytest.raises(QMarkerError, match="blocked_no_live_web_access"):
        require_live_web_access(project)
    status = json.loads((project / "outputs" / "research_status.json").read_text(encoding="utf-8"))
    assert status["research_status"] == "blocked_no_live_web_access"
    assert "24_function_evidence_research" in status["incomplete_stages"]


def test_offline_real_project_cannot_be_research_complete(tmp_path: Path) -> None:
    project = _real_project(tmp_path)
    status = web_access_status(project)
    assert status["live_search_available"] is False
    assert status["research_status"] != "research_complete"
    with pytest.raises(QMarkerError, match="blocked_no_live_web_access"):
        command_all(project)


def test_live_access_attestation_requires_opened_page_metadata(tmp_path: Path) -> None:
    project = _real_project(tmp_path)
    _write_valid_live_proof(project)
    status = require_live_web_access(project)
    assert status["web_access_verified"] is True
    assert status["live_search_available"] is True
    persisted = json.loads(
        (project / "outputs" / "research_status.json").read_text(encoding="utf-8")
    )
    assert persisted["research_status"] == "research_in_progress"
    assert "24_function_evidence_research" in persisted["incomplete_stages"]


def test_synthetic_fixture_runs_offline_but_is_not_live_research(demo_project: Path) -> None:
    result = command_all(demo_project)
    assert result["web_access"]["synthetic_fixture"] is True
    assert result["web_access"]["research_status"] == "synthetic_fixture_not_live_research"
    assert result["web_access"]["research_status"] != "research_complete"
    report = (demo_project / "outputs" / "final_project_report.md").read_text(encoding="utf-8")
    assert "联网状态" in report
    assert "检索截止日期" in report
    assert "搜索日志数量" in report


def test_generic_out_of_scope_activity_has_no_function_score(demo_project: Path) -> None:
    candidate = {"canonical_name": "Example", "aliases": []}
    matrices = build_function_matrices(
        demo_project,
        [candidate],
        [],
        [{
            "compound_name": "Example",
            "topic": "activity",
            "health_direction": "anti-inflammatory",
            "evidence_type": "animal",
            "source_id": "SYNTHETIC-OOS",
        }],
        [],
    )
    assert all(row["match_state"] == "unknown" for row in matrices["Example"])
    assert sum(row["function_score"] for row in matrices["Example"]) == 0


def test_out_of_scope_activity_does_not_change_research_ranking(demo_project: Path) -> None:
    evidence_path = demo_project / "inputs" / "activity_evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["evidence"].append(
        {
            "compound_name": "Veridic acid",
            "topic": "activity",
            "health_direction": "anti-inflammatory",
            "evidence_type": "human_clinical",
            "summary": "Synthetic out-of-scope high-level record.",
            "source_id": "SYNTHETIC-OOS-HUMAN",
        }
    )
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False), encoding="utf-8")
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    assert ranking[0]["canonical_name"] == "Luminolide"


def test_explicitly_linked_mechanism_is_auxiliary_not_standalone(demo_project: Path) -> None:
    candidate = {"canonical_name": "Example", "aliases": []}
    mechanism = {
        "compound_name": "Example",
        "topic": "mechanism",
        "function_id": "HF02",
        "summary": "Synthetic oxidative mechanism",
        "source_id": "SYNTHETIC-MECH",
    }
    only_mechanism = build_function_matrices(demo_project, [candidate], [], [mechanism], [])
    hf02 = next(row for row in only_mechanism["Example"] if row["function_id"] == "HF02")
    assert hf02["match_state"] == "unknown"
    assert hf02["function_score"] == 0
    direct = {
        "compound_name": "Example",
        "topic": "activity",
        "function_id": "HF02",
        "evidence_type": "animal",
        "evidence_level": "animal",
        "function_evidence_role": "compound_direct_function_evidence",
        "evidence_object_type": "compound",
        "directness": "direct",
        "dose_exposure": "50 mg/kg",
        "function_endpoint": "oxidative damage biomarker",
        "appraisal_status": "usable_with_caution",
        "source_id": "SYNTHETIC-DIRECT",
        "quality_score": 0.5,
    }
    with_direct = build_function_matrices(demo_project, [candidate], [], [mechanism, direct], [])
    hf02 = next(row for row in with_direct["Example"] if row["function_id"] == "HF02")
    assert hf02["match_state"] == "true"
    assert hf02["direct_evidence_count"] == 1
    assert hf02["function_score"] >= 5


def test_official_catalog_does_not_expand_fixed_scope(demo_project: Path) -> None:
    scope = load_research_scope(demo_project)
    names = {row["official_function_name"] for row in scope["functions"]}
    assert len(names) == 24
    assert "新增官方功能（不属于本项目）" not in names
    assert scope["allow_other_health_functions"] is False


def test_all_24_searched_without_match_proceeds_to_cosmetic_evaluation(demo_project: Path) -> None:
    scope = load_research_scope(demo_project)
    searches = [
        {
            "compound_name": "Example",
            "function_id": row["function_id"],
            "official_function_name": row["official_function_name"],
            "search_status": "searched_no_eligible_match",
            "query": f"Example {row['official_function_name']}",
            "database_or_search_engine": "Synthetic fixture index",
            "searched_at": "2026-07-27",
            "results_screened": 5,
            "included_sources": "[]",
            "excluded_sources": "[{\"reason\":\"ineligible synthetic records\",\"count\":5}]",
        }
        for row in scope["functions"]
    ]
    build_function_matrices(
        demo_project,
        [{"canonical_name": "Example", "aliases": []}],
        [],
        [],
        searches,
    )
    config = demo_project / "config"
    config.mkdir(exist_ok=True)
    (config / "product_route_rules.yaml").write_text(
        yaml.safe_dump(
            {
                "current_regulatory_catalog_snapshot": {
                    "metadata": {
                        "jurisdiction": "China",
                        "as_of": "2026-07-27",
                        "official_source": "https://example.org/synthetic-official",
                        "status": "verified",
                    },
                    "allowed_health_functions": [
                        *[row["official_function_name"] for row in scope["functions"]],
                        "新增官方功能（不属于本项目）",
                    ],
                },
                "cosmetic_claims": ["soothing"],
                "minimums": {
                    "health_food": {"evidence_maturity": "animal"},
                    "cosmetic": {"evidence_maturity": "cell"},
                },
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    route = {
        "cosmetic_claim_matches": ["soothing"],
        "evidence_maturity": "animal",
        "food_suitability": False,
        "safety_readiness": False,
        "topical_safety": True,
        "standardization_feasible": True,
        "commercial_meaningful": True,
        "evidence_sources": {
            "cosmetic_claim_matches": ["https://example.org/synthetic-claim"],
            "evidence_maturity": ["https://example.org/synthetic-study"],
            "food_suitability": ["https://example.org/synthetic-food"],
            "safety_readiness": ["https://example.org/synthetic-safety"],
            "topical_safety": ["https://example.org/synthetic-topical"],
            "standardization_feasible": ["https://example.org/synthetic-process"],
            "commercial_meaningful": ["https://example.org/synthetic-commercial"],
        },
    }
    (demo_project / "inputs" / "route_evidence.yaml").write_text(
        yaml.safe_dump(route, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    result = evaluate_product_route(demo_project)
    assert result["health_food"]["function_match_state"] == "false"
    assert result["selected_route"] == "cosmetic"
    assert "新增官方功能（不属于本项目）" in result["regulatory_catalog_differences"]["catalog_functions_outside_project_scope"]


def test_reports_include_full_matrix_and_web_metadata(demo_project: Path) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    directory = generate_compound_report(demo_project, "Luminolide")
    matrix = json.loads((directory / "health_function_matrix.json").read_text(encoding="utf-8"))
    assert len(matrix) == 24
    assert {row["function_id"] for row in matrix} == {f"HF{index:02d}" for index in range(1, 25)}
    technical = (directory / "technical_report.md").read_text(encoding="utf-8")
    assert "固定24项保健食品功能匹配矩阵" in technical


def test_primary_health_marker_must_match_selected_fixed_function(demo_project: Path) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    path = demo_project / "inputs" / "standardized_extract.yaml"
    configured = yaml.safe_load(path.read_text(encoding="utf-8"))
    configured.update(
        {
            "target_route": "health_food",
            "target_function_or_claim": "有助于抗氧化",
            "markers": [
                {
                    "compound_name": "Luminolide",
                    "role": "primary_efficacy_marker",
                    "analytical_method": "validated_LC_UV_required",
                }
            ],
        }
    )
    path.write_text(yaml.safe_dump(configured, allow_unicode=True, sort_keys=False), encoding="utf-8")
    specification = design_standardized_extract(demo_project)
    marker = specification["markers"][0]
    assert marker["role"] == "primary_efficacy_marker"
    assert marker["target_function_or_claim"] == "有助于抗氧化"

    configured["target_function_or_claim"] = "抗肿瘤"
    path.write_text(yaml.safe_dump(configured, allow_unicode=True, sort_keys=False), encoding="utf-8")
    rejected = design_standardized_extract(demo_project)["markers"][0]
    assert rejected["role"] == "candidate_efficacy_marker_requires_route_validation"
