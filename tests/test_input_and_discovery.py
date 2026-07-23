from __future__ import annotations

from pathlib import Path

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.input_parser import inspect_project, load_aliases, load_file, map_columns


def test_input_recognition_and_xlsx(demo_project: Path) -> None:
    report = inspect_project(demo_project)
    assert report["status"] == "ready"
    assert any(item["file"].endswith("processed_transcript_pathways.xlsx") for item in report["files"])
    workbook = load_file(demo_project / "inputs" / "processed_transcript_pathways.xlsx")
    assert len(workbook["Processed pathways"]) == 3


def test_raw_data_is_blocked_with_guidance(demo_project: Path) -> None:
    raw = demo_project / "inputs" / "sample.fastq"
    raw.write_text("@synthetic\nACGT\n+\n!!!!\n", encoding="utf-8")
    report = inspect_project(demo_project)
    assert "inputs/sample.fastq" in report["blocked_raw_files"]
    assert "处理后的结果表" in (demo_project / "outputs" / "data_quality_report.md").read_text(encoding="utf-8")


def test_column_alias_mapping(demo_project: Path) -> None:
    mapped = map_columns([{"化合物名称": "A", "含量": 2, "单位": "mg/g"}], load_aliases(demo_project))
    assert mapped[0] == {"compound_name": "A", "content_value": 2, "content_unit": "mg/g"}


def test_dedup_related_species_and_unknown(demo_project: Path) -> None:
    candidates = discover_candidates(demo_project)
    assert len(candidates) == 8
    verdol = next(item for item in candidates if item["canonical_name"] == "Verdol glycoside")
    assert "Verdol-G" in verdol["aliases"]
    related = next(item for item in candidates if item["canonical_name"] == "Kinasein")
    assert related["has_related_species_evidence"] is True
    assert related["related_species_only_candidate"] is True
    unknown = next(item for item in candidates if item["canonical_name"].startswith("Unknown peak"))
    assert unknown["needs_review"] is True


def test_plant_only_project_starts(tmp_path: Path) -> None:
    project = tmp_path / "plant_only"
    project.mkdir()
    (project / "project.yaml").write_text(
        "project_name: plant only\nplant:\n  name: Minimalis testii\n  part: root\n  extraction_method: water\n",
        encoding="utf-8",
    )
    candidates = discover_candidates(project)
    assert candidates == []
    assert (project / "outputs" / "candidate_search_plan.md").exists()
