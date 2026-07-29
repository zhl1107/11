from __future__ import annotations

import csv
import json
import re
import zipfile
from pathlib import Path

import pytest
import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.html_report import generate_interactive_html
from qmarker_skill.report_context import (
    build_project_common_gaps,
    build_report_status,
    project_display_name,
    project_download_filename,
)
from qmarker_skill.report_generator import (
    _research_detailed_docx,
    _research_detailed_markdown,
)
from qmarker_skill.scoring import score_candidates


ROOT = Path(__file__).resolve().parents[1]


def _manifest(project: Path) -> dict:
    return yaml.safe_load((project / "project.yaml").read_text(encoding="utf-8"))


def _write_manifest(project: Path, **updates: object) -> None:
    manifest = _manifest(project)
    plant = dict(manifest.get("plant") or {})
    plant.update(updates.pop("plant", {}) or {})
    manifest.update(updates)
    manifest["plant"] = plant
    (project / "project.yaml").write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _prepare_generic(project: Path, *, project_name: str = "人参候选成分研究") -> None:
    _write_manifest(
        project,
        project_name=project_name,
        project_status="candidate_deep_research",
        current_stage="candidate_deep_research",
        plant={
            "name": "Panax ginseng（人参）",
            "accepted_botanical_name": "Panax ginseng",
        },
    )
    discover_candidates(project)
    score_candidates(project)


def _docx_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return "\n".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name == "word/document.xml" or name.startswith("word/header")
        )


def _html_payload(html: str) -> dict:
    match = re.search(
        r'<script id="report-data" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1))


def test_non_chenpi_project_markdown_contains_no_chenpi(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project)
    markdown = "\n".join(_research_detailed_markdown(demo_project, {}))
    assert "人参候选成分研究" in markdown
    assert "陈皮" not in markdown


def test_non_chenpi_project_docx_contains_no_chenpi(demo_project: Path) -> None:
    _prepare_generic(demo_project)
    xml = _docx_xml(_research_detailed_docx(demo_project, {}))
    assert "人参候选成分研究" in xml
    assert "陈皮" not in xml


def test_non_chenpi_project_html_contains_no_chenpi(demo_project: Path) -> None:
    _prepare_generic(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "人参候选成分研究" in html
    assert "陈皮" not in html


def test_html_download_filename_uses_safe_dynamic_project_name(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project, project_name='人参/候选:成分*研究?"')
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    payload = _html_payload(html)
    filename = payload["report_identity"]["download_filename"]
    assert filename == "人参候选成分研究_研究技术数据.json"
    assert not re.search(r'[\\/:*?"<>|]', filename)
    assert "reportIdentity.download_filename" in html


def test_chenpi_project_name_is_preserved_from_project_data(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project, project_name="陈皮候选成分研究")
    _write_manifest(
        demo_project,
        plant={
            "name": "Citrus reticulata（陈皮）",
            "accepted_botanical_name": "Citrus reticulata",
        },
    )
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "陈皮候选成分研究" in html


def test_three_absolute_batches_remove_multibatch_gap(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project)
    content_path = demo_project / "inputs" / "content_evidence.csv"
    fields = [
        "project_id",
        "compound_name",
        "content_value",
        "content_unit",
        "matrix",
        "batch_id",
        "evidence_level",
        "analytical_method",
    ]
    with content_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for index in range(1, 4):
            writer.writerow(
                {
                    "project_id": _manifest(demo_project)["project_id"],
                    "compound_name": "Veridic acid",
                    "content_value": index,
                    "content_unit": "mg/g",
                    "matrix": "extract",
                    "batch_id": f"B{index}",
                    "evidence_level": "current_project_measured",
                    "analytical_method": "validated HPLC",
                }
            )
    gaps = build_project_common_gaps(demo_project, {})
    assert not any("多批次绝对含量" in gap for gap in gaps)


def test_missing_batch_gap_uses_current_plant_name(demo_project: Path) -> None:
    _prepare_generic(demo_project)
    gaps = build_project_common_gaps(demo_project, {})
    assert "缺少目标Panax ginseng（人参）样品的多批次绝对含量数据" in gaps


def test_completed_inputs_remove_corresponding_common_gaps(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project)
    content_path = demo_project / "inputs" / "content_evidence.csv"
    fields = [
        "project_id",
        "compound_name",
        "content_value",
        "content_unit",
        "matrix",
        "batch_id",
        "evidence_level",
        "analytical_method",
    ]
    with content_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for index in range(1, 4):
            writer.writerow(
                {
                    "project_id": _manifest(demo_project)["project_id"],
                    "compound_name": "Veridic acid",
                    "content_value": index,
                    "content_unit": "mg/g",
                    "matrix": "extract",
                    "batch_id": f"B{index}",
                    "evidence_level": "current_project_measured",
                    "analytical_method": "validated HPLC",
                }
            )
    gaps = build_project_common_gaps(
        demo_project,
        {
            "standardized_extract_safety_validated": True,
            "route": {
                "selected_route": "health_food",
                "regulatory_review_completed": True,
            },
            "economics": {
                "estimate_status": "decision_grade",
                "missing_parameters": [],
            },
        },
    )
    assert gaps == []


@pytest.mark.parametrize(
    "status",
    ["candidate_deep_research", "report_validation", "unexpected_status"],
)
def test_noncompleted_statuses_are_interim(
    demo_project: Path,
    status: str,
) -> None:
    _write_manifest(
        demo_project,
        project_status=status,
        current_stage=status,
    )
    result = build_report_status(
        demo_project,
        validation_result={"validation_status": "pass"},
    )
    assert result["is_final"] is False
    assert result["status_title_zh"] == "阶段性系统调研报告"


def test_missing_research_cutoff_date_cannot_be_final(
    demo_project: Path,
) -> None:
    _write_manifest(
        demo_project,
        project_status="completed",
        current_stage="completed",
        research_cutoff_date=None,
        research_mode="live_research_mode",
    )
    result = build_report_status(
        demo_project,
        validation_result={"validation_status": "pass"},
    )
    assert result["is_final"] is False
    assert result["reason_zh"] == "检索截止日期尚未写入"


@pytest.mark.parametrize(
    "status",
    [
        "completed",
        "validated",
        "report_validated",
        "validated_frozen",
        "frozen_evidence_validated",
    ],
)
def test_only_allowlisted_status_with_passed_validation_is_final(
    demo_project: Path,
    status: str,
) -> None:
    _write_manifest(
        demo_project,
        project_status=status,
        current_stage=status,
        research_cutoff_date="2026-07-29",
        research_mode="live_research_mode",
    )
    passed = build_report_status(
        demo_project,
        validation_result={"validation_status": "pass"},
    )
    failed = build_report_status(
        demo_project,
        validation_result={"validation_status": "warning"},
    )
    assert passed["is_final"] is True
    assert passed["status_title_zh"] == "可追溯研究报告"
    assert failed["is_final"] is False


def test_html_docx_and_markdown_share_one_status_title(
    demo_project: Path,
) -> None:
    _prepare_generic(demo_project)
    expected = "阶段性系统调研报告"
    markdown = "\n".join(_research_detailed_markdown(demo_project, {}))
    docx_xml = _docx_xml(_research_detailed_docx(demo_project, {}))
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    payload = _html_payload(html)
    assert expected in markdown
    assert expected in docx_xml
    assert payload["report_status"]["status_title_zh"] == expected
    assert "incomplete=" not in html


def test_readme_and_package_description_use_current_positioning() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "页面首先汇报固定24项保健食品功能" not in readme
    assert "候选详情默认打开24项功能矩阵" not in readme
    assert "研究结论" in readme and "技术附录" in readme
    assert "Evidence-complete" not in pyproject


def test_docx_header_has_no_legacy_complete_wording(demo_project: Path) -> None:
    _prepare_generic(demo_project)
    xml = _docx_xml(_research_detailed_docx(demo_project, {}))
    assert "循证完整报告" not in xml
    assert "Q-Marker研究｜阶段性系统调研报告" in xml


def test_default_download_filename_when_project_and_plant_are_missing(
    demo_project: Path,
) -> None:
    _write_manifest(
        demo_project,
        project_name="",
        plant={"name": "", "accepted_botanical_name": ""},
    )
    assert project_download_filename(demo_project) == "QMarker_研究技术数据.json"


def test_missing_project_name_falls_back_to_plant_name(
    demo_project: Path,
) -> None:
    _write_manifest(
        demo_project,
        project_name="",
        plant={"name": "Panax ginseng（人参）"},
    )
    assert project_display_name(demo_project) == "Panax ginseng（人参）候选成分研究"
