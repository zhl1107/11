from __future__ import annotations

import json
import zipfile
from pathlib import Path

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.evidence_attribution import classify_evidence_attribution
from qmarker_skill.evidence_reporting import generate_evidence_complete_artifacts
from qmarker_skill.html_report import generate_interactive_html
from qmarker_skill.report_generator import (
    _research_detailed_docx,
    _research_detailed_markdown,
)
from qmarker_skill.research_potential import assess_research_potential
from qmarker_skill.scoring import score_candidates


def _study(**overrides: object) -> dict:
    row = {
        "study_id": "ST-1",
        "compound_name": "Example",
        "evidence_object_type": "compound",
        "function_evidence_role": "compound_direct_function_evidence",
        "directness": "direct",
        "evidence_level": "animal",
        "finding_direction": "positive",
        "dose_exposure": "50 mg/kg",
        "endpoint": "direct functional endpoint",
        "url": "https://example.org/study",
        "appraisal_status": "usable_with_caution",
    }
    row.update(overrides)
    return row


def _prepare(project: Path) -> None:
    discover_candidates(project)
    score_candidates(project)


def test_extract_cannot_become_direct_evidence_for_multiple_compounds() -> None:
    extract = _study(
        compound_name="whole_extract",
        evidence_object_type="plant_extract",
        function_evidence_role="plant_extract_direct_function_evidence",
        matrix="Chenpi extract",
    )
    for compound in ("Hesperidin", "Nobiletin"):
        role, _ = classify_evidence_attribution(
            extract,
            target_compound=compound,
        )
        assert role == "extract_background_evidence"


def test_review_mention_cannot_receive_direct_compound_role() -> None:
    role, _ = classify_evidence_attribution(
        _study(
            evidence_level="systematic_review",
            study_design="review",
            review_relationship="review_mentions_compound",
        ),
        target_compound="Example",
    )
    assert role == "class_level_background_evidence"


def test_direct_compound_study_requires_dose_or_concentration() -> None:
    role, _ = classify_evidence_attribution(
        _study(dose_exposure="not_reported"),
        target_compound="Example",
    )
    assert role == "compound_specific_secondary_evidence"


def test_peer_reviewed_full_text_is_not_mistaken_for_a_review() -> None:
    role, _ = classify_evidence_attribution(
        _study(
            source_type="peer_reviewed_full_text",
            study_design="controlled animal experiment",
        ),
        target_compound="Example",
    )
    assert role == "compound_direct_evidence"


def test_background_only_candidate_has_no_direct_animal_studies() -> None:
    result = assess_research_potential(
        [],
        [
            _study(
                compound_name="whole_extract",
                evidence_object_type="plant_extract",
                function_evidence_role="plant_extract_direct_function_evidence",
                matrix="Chenpi extract",
            )
        ],
        prioritized=True,
        completed_search=False,
        compound_name="Unstudied",
        function_id="HF18",
        function_name="辅助保护胃黏膜",
    )
    assert result["direct_compound_studies"] == 0
    assert result["highest_direct_evidence_level"] == "information_missing"
    assert result["research_potential_level"] == "early_signal"


def test_function_specific_experiments_are_not_identical() -> None:
    lipid = assess_research_potential(
        [_study()],
        [],
        prioritized=True,
        completed_search=False,
        compound_name="Example",
        function_id="HF19",
        function_name="有助于维持血脂健康水平",
    )
    memory = assess_research_potential(
        [_study()],
        [],
        prioritized=True,
        completed_search=False,
        compound_name="Example",
        function_id="HF03",
        function_name="辅助改善记忆",
    )
    assert lipid["recommended_next_experiment"] != memory["recommended_next_experiment"]
    assert "LDL-C" in lipid["recommended_next_experiment"]
    assert "Morris水迷宫" in memory["recommended_next_experiment"]


def test_attribution_audit_files_are_generated(demo_project: Path) -> None:
    _prepare(demo_project)
    generate_evidence_complete_artifacts(demo_project)
    assert (demo_project / "outputs" / "evidence_attribution_audit.json").exists()
    assert (demo_project / "outputs" / "evidence_attribution_audit.csv").exists()


def test_markdown_merges_ranking_and_removes_transposed_comparison(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    report = "\n".join(_research_detailed_markdown(demo_project, {}))
    assert "核心结论与候选优先级" in report
    assert "重点功能的候选成分比较" not in report
    assert "CLM-" not in report


def test_docx_has_no_standalone_function_comparison(demo_project: Path) -> None:
    _prepare(demo_project)
    path = _research_detailed_docx(demo_project, {})
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "核心结论与候选优先级" in xml
    assert "重点功能的候选成分比较" not in xml
    assert "CLM-" not in xml


def test_html_uses_drawers_and_defaults_to_collapsed_audit(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "按成分查看" in html and "按功能查看" in html
    assert "openCandidate" in html and "openCell" in html
    assert "candidate-detail" not in html
    assert "技术附录（默认折叠）" in html
    assert "<details class=\"fold\"><summary>5. 技术附录" in html


def test_html_defaults_to_ten_key_studies_and_collapsed_commercial_details(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "rows.slice(0,10)" in html
    assert "展开全部供应商、规格、价格、专利与产品记录" in html


def test_scores_use_one_decimal_in_human_reports(demo_project: Path) -> None:
    _prepare(demo_project)
    report = "\n".join(_research_detailed_markdown(demo_project, {}))
    ranking = json.loads(
        (demo_project / "outputs" / "research_potential_ranking.json").read_text(
            encoding="utf-8"
        )
    )
    for row in ranking:
        assert f"{float(row['research_potential_score']):.3f}" not in report


def test_incomplete_status_never_uses_evidence_complete_title(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "研究证据完整报告" not in html
    assert "系统性研究潜力报告" in html
