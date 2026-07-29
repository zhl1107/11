from __future__ import annotations

import json
import re
from pathlib import Path

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.deep_research import DATA_ACCESS_LEVELS, STUDY_FIELDS
from qmarker_skill.evidence_reporting import _claim, generate_evidence_complete_artifacts
from qmarker_skill.health_functions import build_function_matrices
from qmarker_skill.html_report import generate_interactive_html
from qmarker_skill.report_generator import _executive_summary_lines
from qmarker_skill.research_potential import (
    FUNCTION_RECOMMENDATIONS,
    RESEARCH_RECOMMENDATIONS,
)
from qmarker_skill.scoring import score_candidates


def _prepare(project: Path) -> None:
    discover_candidates(project)
    score_candidates(project)


def test_main_summary_hides_incomplete_cells_by_default(demo_project: Path) -> None:
    _prepare(demo_project)
    report = "\n".join(_executive_summary_lines(demo_project, {}))
    assert "有证据的成分×功能潜力总览" in report
    assert "尚未完成调研" not in report


def test_completed_no_signal_is_distinct_from_incomplete(demo_project: Path) -> None:
    matrices = build_function_matrices(
        demo_project,
        [{"canonical_name": "Example", "aliases": []}],
        [],
        [],
        [
            {
                "compound_name": "Example",
                "screened_function_ids": ["HF02"],
                "signal_function_ids": [],
                "no_signal_function_ids": ["HF02"],
                "search_status": "complete_no_eligible_match",
                "query": "Example antioxidant oxidative stress DPPH ABTS",
                "database_or_search_engine": "synthetic test index",
                "searched_at": "2026-07-29T00:00:00Z",
                "results_screened": 8,
                "included_sources": [],
                "excluded_sources": [{"reason": "无合格线索", "count": 8}],
            }
        ],
    )
    antioxidant = next(
        row for row in matrices["Example"] if row["function_id"] == "HF02"
    )
    assert antioxidant["research_potential_level"] == "no_clear_signal"


def test_recommendation_enums_are_decisive_and_remove_supporting_direction() -> None:
    assert "supporting_direction" not in RESEARCH_RECOMMENDATIONS
    assert RESEARCH_RECOMMENDATIONS == {
        "primary_research_target",
        "priority_advancement_target",
        "worth_validating",
        "low_priority_reserve",
        "not_recommended_for_investment",
    }
    assert FUNCTION_RECOMMENDATIONS == {
        "first_choice_direction",
        "priority_validation_direction",
        "worth_supplementary_validation",
        "not_current_priority",
        "do_not_continue",
    }


def test_study_schema_requires_concrete_extraction_and_chinese_fields() -> None:
    required = {
        "authors_or_applicant",
        "journal_or_patent_number",
        "population_model",
        "sample_size",
        "dose_exposure",
        "duration",
        "comparator",
        "endpoint",
        "numeric_result",
        "statistical_result",
        "data_access_level",
        "result_zh",
        "supported_conclusion_zh",
        "limitation_zh",
        "population_model_zh",
        "dose_exposure_zh",
        "endpoint_zh",
    }
    assert required <= set(STUDY_FIELDS)


def test_abstract_numeric_data_is_an_explicit_access_level() -> None:
    assert {
        "full_text_extracted",
        "abstract_numeric_data",
        "abstract_qualitative_only",
        "patent_full_text_extracted",
        "official_record_extracted",
    } <= DATA_ACCESS_LEVELS


def test_claims_have_ids_and_reverse_source_links(demo_project: Path) -> None:
    claim = _claim(
        claim_id="CLM-EXAMPLE-HF19-001",
        claim_type="function_priority",
        text="示例成分应进入血脂方向验证。",
        compound="Example",
        function_id="HF19",
        rows=[
            {
                "study_id": "ST-001",
                "source_record_id": "SRC-001",
                "url": "https://example.org/study",
            }
        ],
        confidence="medium",
    )
    assert claim["claim_id"].startswith("CLM-")
    assert claim["supporting_evidence_ids"] == ["ST-001"]
    assert claim["source_record_ids"] == ["SRC-001"]
    assert claim["source_urls"] == ["https://example.org/study"]


def test_full_24_function_appendix_is_generated(demo_project: Path) -> None:
    _prepare(demo_project)
    generate_evidence_complete_artifacts(demo_project)
    rows = json.loads(
        (demo_project / "outputs" / "full_24_function_technical_appendix.json")
        .read_text(encoding="utf-8")
    )
    ranking = json.loads(
        (demo_project / "outputs" / "research_potential_ranking.json")
        .read_text(encoding="utf-8")
    )
    assert len(rows) == 24 * len(ranking)


def test_html_has_default_hidden_audit_controls_and_clickable_evidence(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    output = generate_interactive_html(demo_project, {})
    html = output.read_text(encoding="utf-8")
    assert "查看全部24项" in html
    assert "显示未发现证据的方向" in html
    assert "显示尚未完成的技术审计项" in html
    assert "查看依据" in html
    assert "openClaim" in html
    assert "evidence-drawer" in html


def test_html_concrete_evidence_card_is_not_a_broad_label_only(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    for label in (
        "作者或申请人：",
        "对象与模型：",
        "分组/样本：",
        "剂量与时间：",
        "具体结果：",
        "统计学：",
        "可支持的窄结论：",
        "局限：",
    ):
        assert label in html


def test_html_uses_rendered_visible_english_ratio_check(demo_project: Path) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "createTreeWalker(document.body" in html
    assert "可见正文英文比例" in html
    assert re.search(r"visibleEnglishRatio\(\)", html)


def test_html_restores_commercial_research_with_traceability(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    html = generate_interactive_html(demo_project, {}).read_text(encoding="utf-8")
    assert "商业机会" in html
    assert "企业/产品：" in html
    assert "规格与纯度：" in html
    assert "价格：" in html
    assert 'claim_type==="commercial_finding"' in html


def test_human_outputs_do_not_contain_removed_recommendation(
    demo_project: Path,
) -> None:
    _prepare(demo_project)
    report = "\n".join(_executive_summary_lines(demo_project, {}))
    assert "辅助研究方向" not in report
    assert "supporting_direction" not in report
    assert "`stop`" not in report
