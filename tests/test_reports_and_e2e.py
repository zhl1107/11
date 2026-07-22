from __future__ import annotations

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
    expected = {"identity.json", "content_evidence.csv", "technical_report.md", "commercial_report.md", "risk_register.csv", "judgement.md"}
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
        "cost_model.xlsx", "final_judgement.md", "final_project_report.docx",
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


def test_yaml_date_can_be_written_to_json(tmp_path: Path) -> None:
    yaml_path = tmp_path / "dated.yaml"
    yaml_path.write_text("as_of: 2026-07-21\n", encoding="utf-8")
    loaded = load_yaml(yaml_path)
    output = tmp_path / "dated.json"
    dump_json(output, loaded)
    assert '"as_of": "2026-07-21"' in output.read_text(encoding="utf-8")
