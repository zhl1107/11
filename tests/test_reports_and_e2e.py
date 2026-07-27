from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.cli import command_all
from qmarker_skill.report_generator import generate_compound_report
from qmarker_skill.scoring import score_candidates
from qmarker_skill.utils import dump_json, load_yaml


def test_single_compound_report_completeness(demo_project: Path) -> None:
    discover_candidates(demo_project)
    score_candidates(demo_project)
    directory = generate_compound_report(demo_project, "Veridic acid")
    expected = {"identity.json", "content_evidence.csv", "study_evidence.csv", "commercial_evidence.csv", "technical_report.md", "commercial_report.md", "risk_register.csv", "judgement.md", "judgement.json"}
    assert expected <= {path.name for path in directory.iterdir()}
    technical = (directory / "technical_report.md").read_text(encoding="utf-8")
    judgement = (directory / "judgement.md").read_text(encoding="utf-8")
    assert "基础信息" in technical and "科研调研" in technical and "研究空白" in technical
    assert "最脆弱的假设" in judgement and "最终是否建议推进" in judgement


def test_end_to_end_outputs(demo_project: Path, monkeypatch) -> None:
    monkeypatch.setenv("QMARKER_XLSX_QA", "0")
    result = command_all(demo_project)
    assert result["candidates"] == 8
    outputs = demo_project / "outputs"
    expected = [
        "data_quality_report.md", "candidate_pool.csv", "candidate_ranking.xlsx", "task_queue.json",
        "product_route_report.md", "standardized_extract_specification.xlsx", "mass_balance.xlsx",
        "cost_model.xlsx", "final_judgement.md", "final_project_report.md", "final_project_report.docx",
        "interactive_report.html",
    ]
    for name in expected:
        path = outputs / name
        assert path.exists() and path.stat().st_size > 0, name
    assert len([path for path in (outputs / "compounds").iterdir() if path.is_dir()]) == 8
    for name in ("candidate_ranking.xlsx", "standardized_extract_specification.xlsx", "mass_balance.xlsx", "cost_model.xlsx"):
        with zipfile.ZipFile(outputs / name) as archive:
            assert "xl/workbook.xml" in archive.namelist()
    with zipfile.ZipFile(outputs / "final_project_report.docx") as archive:
        assert "word/document.xml" in archive.namelist()
        document_xml = archive.read("word/document.xml").decode("utf-8")
        assert "研究证据与句后来源" in document_xml
        assert "商业化路线门控" in document_xml
        assert "可视化与交互审阅" in document_xml

    charts = outputs / "charts"
    expected_charts = {
        "candidate_ranking.svg",
        "top_candidate_score_profile.svg",
        "evidence_domain_coverage.svg",
        "content_mass_fraction.svg",
        "product_route_gates.svg",
        "economics_scenarios.svg",
    }
    assert expected_charts <= {path.name for path in charts.iterdir()}
    assert "Phytolexin Q" not in (charts / "content_mass_fraction.svg").read_text(encoding="utf-8")

    markdown = (outputs / "final_project_report.md").read_text(encoding="utf-8")
    assert "数据质量与证据边界" in markdown
    assert "候选排名与逐项判断" in markdown
    assert "研究证据与主要参考来源" in markdown
    assert "charts/candidate_ranking.svg" in markdown
    assert "最终项目决定" in markdown
    final_judgement = json.loads((outputs / "final_judgement.json").read_text(encoding="utf-8"))
    assert {
        "score_based_project_recommendation",
        "red_team_project_recommendation",
        "final_project_decision",
        "override_reasons",
        "decision_changing_experiments",
        "pause_or_stop_conditions",
    } <= set(final_judgement)
    assert final_judgement["candidate_red_team_results"]

    html = (outputs / "interactive_report.html").read_text(encoding="utf-8")
    assert "<!doctype html>" in html
    assert 'id="health-functions"' in html
    assert 'id="health-function-grid"' in html
    assert 'id="function-detail"' in html
    assert 'id="candidate-search"' in html
    assert 'id="candidate-detail"' in html
    assert 'id="evidence-search"' in html
    assert 'id="download-btn"' in html
    assert 'data-tab="functions"' in html
    assert 'data-tab="commercial"' in html
    assert "24项保健食品功能证据汇报" in html
    assert "具体结果" in html
    assert "需要补充的业务数据" in html
    assert '<pre class="report-document"' not in html
    assert "project_report_markdown" not in html
    assert "raw_marker_content_fraction" not in html
    assert "https://cdn" not in html and "<script src=" not in html
    match = re.search(r'<script id="report-data" type="application/json">(.*?)</script>', html, re.DOTALL)
    assert match is not None
    payload = json.loads(match.group(1))
    assert len(payload["ranking"]) == 8
    assert len(payload["compounds"]) == 8
    assert payload["reporting"]["detail_level"] == "detailed"
    assert payload["project_judgement"]["final_project_decision"]
    assert payload["web_access"]["research_status"] == "synthetic_fixture_not_live_research"
    assert len(payload["health_functions"]) == 24
    assert len(payload["compounds"][0]["health_function_matrix"]) == 24
    assert "reports" not in payload["compounds"][0]
    assert payload["economics"]["missing_information_groups"] or payload["economics"]["scenarios"]


def test_core_excel_generation_does_not_require_node(demo_project: Path, monkeypatch) -> None:
    monkeypatch.delenv("QMARKER_NODE", raising=False)
    monkeypatch.delenv("QMARKER_NODE_MODULES", raising=False)
    result = command_all(demo_project)
    assert result["completed_tasks"] == 8
    for name in ("candidate_ranking.xlsx", "standardized_extract_specification.xlsx", "mass_balance.xlsx", "cost_model.xlsx"):
        with zipfile.ZipFile(demo_project / "outputs" / name) as archive:
            assert "xl/workbook.xml" in archive.namelist()


def test_yaml_date_can_be_written_to_json(tmp_path: Path) -> None:
    yaml_path = tmp_path / "dated.yaml"
    yaml_path.write_text("as_of: 2026-07-21\n", encoding="utf-8")
    loaded = load_yaml(yaml_path)
    output = tmp_path / "dated.json"
    dump_json(output, loaded)
    assert '"as_of": "2026-07-21"' in output.read_text(encoding="utf-8")
