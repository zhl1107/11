from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key
from .content_evidence import load_content_evidence
from .deep_research import (
    APPRAISAL_FIELDS,
    STUDY_FIELDS,
    audit_research,
    load_appraised_evidence,
)
from .input_parser import load_project, record_list
from .health_functions import (
    MATRIX_FIELDS,
    function_for_row,
    load_function_matrices,
    load_research_scope,
)
from .risk_and_judgement import build_judgement, build_project_judgement, build_risk_register
from .scoring import SCORE_FIELDS, load_ranking
from .utils import QMarkerError, dump_json, markdown_value, slugify, write_csv, write_text
from .xlsx_writer import build_workbook
from .web_access import web_access_status


CONTENT_FIELDS = [
    "compound_name",
    "content_value",
    "content_unit",
    "mass_fraction",
    "quantitative_mass_content",
    "matrix",
    "plant_part",
    "extraction_method",
    "analytical_method",
    "source_id",
    "evidence_level",
    "evidence_priority",
    "conversion_note",
]
COMMERCIAL_FIELDS = [
    "commercial_id", "compound_name", "topic", "summary", "observation_type", "company_or_product",
    "geography", "grade", "quantity_basis", "price", "currency", "unit", "source_title", "source_url",
    "source_id", "as_of", "accessed", "limitation",
]


def generate_ranking_workbook(project: str | Path) -> Path:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    from .utils import load_yaml, resolve_config

    scoring = load_yaml(resolve_config(project_path, "scoring.yaml"))
    output = project_path / "outputs" / "candidate_ranking.xlsx"
    build_workbook("ranking", {"project": context["manifest"], "ranking": ranking, "weights": scoring["weights"]}, output)
    return output


def generate_specification_workbook(project: str | Path, specification: dict[str, Any]) -> Path:
    output = Path(project).resolve() / "outputs" / "standardized_extract_specification.xlsx"
    build_workbook("specification", specification, output)
    return output


def generate_economics_workbooks(project: str | Path, economics: dict[str, Any]) -> tuple[Path, Path]:
    outputs = Path(project).resolve() / "outputs"
    mass_path = outputs / "mass_balance.xlsx"
    cost_path = outputs / "cost_model.xlsx"
    build_workbook("mass_balance", economics, mass_path)
    build_workbook("cost_model", economics, cost_path)
    return mass_path, cost_path


def _commercial_records(project: Path, compound_name: str) -> list[dict[str, Any]]:
    context = load_project(project)
    all_rows = record_list(context["inputs"].get("commercial_evidence"))
    return [row for row in all_rows if name_key(row.get("compound_name")) == name_key(compound_name)]


def _source_line(row: dict[str, Any]) -> str:
    return str(row.get("source_id") or row.get("source_url") or "未提供可核查来源")


def _study_reference(row: dict[str, Any]) -> str:
    title = markdown_value(row.get("citation") or row.get("study_id") or "来源")
    url = str(row.get("url") or "").strip()
    return f"[{title}]({url})" if url.startswith(("https://", "http://")) else title


def _scoped_studies(project: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scope = load_research_scope(project)
    return [
        row
        for row in rows
        if row.get("domain") != "efficacy" or function_for_row(row, scope) is not None
    ]


def _scoped_activities(project: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scope = load_research_scope(project)
    return [
        row
        for row in rows
        if str(row.get("topic") or "").lower() == "safety"
        or function_for_row(row, scope) is not None
    ]


def generate_compound_report(project: str | Path, compound_name: str) -> Path:
    project_path = Path(project).resolve()
    candidates = load_candidates(project_path)
    ranking = load_ranking(project_path)
    candidate = next((row for row in candidates if row["canonical_name"] == compound_name), None)
    score = next((row for row in ranking if row["canonical_name"] == compound_name), None)
    if not candidate or not score:
        raise QMarkerError(f"候选或评分不存在: {compound_name}")
    content_all = load_content_evidence(project_path)
    keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
    content = [row for row in content_all if row["compound_key"] in keys]
    activity = _scoped_activities(
        project_path,
        activity_for_candidate(candidate, load_activity_evidence(project_path)),
    )
    commercial = _commercial_records(project_path, compound_name)
    all_studies = load_appraised_evidence(project_path)
    deep_studies = _scoped_studies(project_path, [
        row for row in all_studies
        if name_key(row.get("compound_name")) == name_key(compound_name)
        or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
    ])
    risks = build_risk_register(candidate, score, content, activity, commercial)
    judgement = build_judgement(candidate, score, content, activity, commercial, deep_studies)
    function_matrix = load_function_matrices(project_path).get(compound_name, [])
    directory = project_path / "outputs" / "compounds" / f"{int(score['rank']):03d}_{slugify(compound_name)}"
    directory.mkdir(parents=True, exist_ok=True)
    identity = {**candidate, "rank": score["rank"], "overall_score": score["overall_score"], "evidence_confidence": score["evidence_confidence"]}
    dump_json(directory / "identity.json", identity)
    dump_json(directory / "judgement.json", judgement)
    write_csv(directory / "content_evidence.csv", content, CONTENT_FIELDS)
    write_csv(directory / "commercial_evidence.csv", commercial, COMMERCIAL_FIELDS)
    write_csv(directory / "study_evidence.csv", deep_studies, [*STUDY_FIELDS, *APPRAISAL_FIELDS])
    write_csv(directory / "risk_register.csv", risks, ["category", "level", "rationale", "mitigation"])
    write_csv(directory / "health_function_matrix.csv", function_matrix, MATRIX_FIELDS)
    dump_json(directory / "health_function_matrix.json", function_matrix)

    quantitative = [row for row in content if row.get("quantitative_mass_content")]
    relative = [row for row in content if not row.get("quantitative_mass_content")]
    tech = [
        f"# {compound_name} 技术调研报告",
        "",
        "> 本报告只汇总项目中带来源的结构化证据。空白处不以模型常识补写。",
        "",
        "## 1. 基础信息",
        "",
        f"- 名称：{compound_name}",
        f"- 别名：{markdown_value(candidate.get('aliases'))}",
        f"- CAS：{markdown_value(candidate.get('cas'))}",
        f"- PubChem：{markdown_value(candidate.get('pubchem_cid'))}",
        f"- 分子式：{markdown_value(candidate.get('formula'))}",
        f"- 分子量：{markdown_value(candidate.get('molecular_weight'))}",
        f"- 化学类别：{markdown_value(candidate.get('chemical_class'))}",
        f"- 候选来源：{markdown_value(candidate.get('source_types'))}",
        f"- 身份状态：{'needs_review' if candidate.get('needs_review') else 'provisional_identity'}",
        "",
        "## 2. 含量与质量标志物价值",
        "",
        f"- 可换算质量含量记录：{len(quantitative)}",
        f"- 相对信号记录（不进入质量计算）：{len(relative)}",
        f"- 标志物评分：{score['content_and_marker_value']}/10",
    ]
    for row in content:
        tech.append(
            f"- {row.get('matrix') or 'matrix_missing'}：{row.get('content_value')} {row.get('content_unit')}；"
            f"方法 {row.get('analytical_method') or '未提供'}；证据 {row.get('evidence_level')}；来源 {_source_line(row)}；"
            f"质量计算={'是' if row.get('quantitative_mass_content') else '否'}。"
        )
    if not content:
        tech.extend(["- 信息不足：未提供含量证据。", "- information_missing:content_evidence"])
    tech.extend(["", "## 3. 科研调研", ""])
    tech.extend(
        [
            "### 固定24项保健食品功能匹配矩阵",
            "",
            "| ID | 功能 | 匹配 | 直接证据 | 证据层级 | 功能分 | 局限 |",
            "|---|---|---|---:|---|---:|---|",
        ]
    )
    for row in function_matrix:
        tech.append(
            f"| {row['function_id']} | {row['official_function_name']} | {row['match_state']} | "
            f"{row['direct_evidence_count']} | {markdown_value(row['evidence_level'])} | "
            f"{float(row['function_score']):.3f} | {markdown_value(row['limitations'])} |"
        )
    tech.extend(
        [
            "",
            "> 24项以外的活性不进入科研价值、商业潜力、Top-N、主功效标志物或保健食品路线判断。",
            "",
        ]
    )
    if deep_studies:
        tech.extend([
            "> 下列条目按研究/文件逐条提取；每个结论句后直接给出主要来源。自动质量分仅用于完整性与直接性分诊。",
            "",
            "### 3.1 逐研究证据",
            "",
        ])
        for row in deep_studies:
            tech.extend(
                [
                    f"#### {markdown_value(row.get('study_id'))}｜{markdown_value(row.get('study_design'))}",
                    "",
                    f"- **对象与材料**：{markdown_value(row.get('population_model'))}；物种 {markdown_value(row.get('plant_species'))}；"
                    f"部位 {markdown_value(row.get('plant_part'))}；基质 {markdown_value(row.get('matrix'))}。{_study_reference(row)}",
                    f"- **暴露与比较**：{markdown_value(row.get('dose_exposure'))}；持续 {markdown_value(row.get('duration'))}；"
                    f"对照 {markdown_value(row.get('comparator'))}。{_study_reference(row)}",
                    f"- **终点与结果**：{markdown_value(row.get('endpoint'))}；{markdown_value(row.get('result'))}；"
                    f"统计信息 {markdown_value(row.get('statistical_result'))}。{_study_reference(row)}",
                    f"- **可支持的窄结论**：{markdown_value(row.get('supports'))}。{_study_reference(row)}",
                    f"- **审阅判断**：直接性 `{row.get('directness')}`；偏倚风险 `{row.get('risk_of_bias')}`；"
                    f"质量分 `{float(row.get('quality_score') or 0):.3f}`；局限：{markdown_value(row.get('limitation'))}。",
                    "",
                ]
            )
        tech.extend(["### 3.2 主题补充证据", ""])
    else:
        tech.extend(["- information_missing:technical_research", ""])
    topics = ["activity", "mechanism", "target", "pathway", "cell", "animal", "human_clinical", "safety", "process"]
    for topic in topics:
        rows = [row for row in activity if str(row.get("topic") or row.get("evidence_type")) == topic]
        tech.append(f"### {topic}")
        tech.append("")
        if rows:
            tech.extend(f"- {markdown_value(row.get('summary') or row.get('finding'))}（来源：{_source_line(row)}；层级：{row.get('evidence_type')}）" for row in rows)
        else:
            tech.append("- 信息不足。")
        tech.append("")
    tech.extend(
        [
            "## 4. 研究空白",
            "",
            f"- {markdown_value(score.get('missing_information'))}",
            "- 单成分证据不能自动代表复杂提取物；需要成分-工艺-功效关联验证。",
        ]
    )
    write_text(directory / "technical_report.md", "\n".join(tech))

    commercial_topics = [
        ("applications", "应用场景"),
        ("product_forms", "产品形式"),
        ("market_demand", "市场需求"),
        ("competitors", "竞品"),
        ("substitutes", "替代品"),
        ("companies", "企业"),
        ("patents", "专利"),
        ("prices", "价格"),
        ("supply_chain", "供应链"),
        ("commercialization_difficulty", "商业化难点"),
    ]
    commercial_md = [f"# {compound_name} 商业调研报告", "", "> 市场、企业、专利和价格具有时效性；无来源记录均标记为信息不足。", ""]
    if not commercial and not any(row.get("domain") in {"commercial", "patent"} for row in deep_studies):
        commercial_md.extend(["- information_missing:commercial_research", ""])
    commercial_studies = [row for row in deep_studies if row.get("domain") in {"commercial", "patent", "regulatory"}]
    if commercial_studies:
        commercial_md.extend(["## 可审计商业、专利与法规记录", ""])
        for row in commercial_studies:
            commercial_md.extend(
                [
                    f"### {markdown_value(row.get('study_id'))}｜{markdown_value(row.get('domain'))}",
                    "",
                    f"- {markdown_value(row.get('result'))}。{_study_reference(row)}",
                    f"- 可支持：{markdown_value(row.get('supports'))}。适用边界：{markdown_value(row.get('applicability'))}。",
                    f"- 局限：{markdown_value(row.get('limitation'))}；证据角色 `{row.get('evidence_level')}`，质量分 `{float(row.get('quality_score') or 0):.3f}`。",
                    "",
                ]
            )
    for topic, label in commercial_topics:
        commercial_md.extend([f"## {label}", ""])
        rows = [row for row in commercial if row.get("topic") == topic]
        if rows:
            commercial_md.extend(f"- {markdown_value(row.get('summary'))}（来源：{_source_line(row)}；截至：{row.get('as_of') or '未提供'}）" for row in rows)
        else:
            commercial_md.append("- 信息不足。")
        commercial_md.append("")
    commercial_md.extend(["## 商业评分", "", f"- commercial_potential：{score['commercial_potential']}/10", f"- development_feasibility：{score['development_feasibility']}/10"])
    write_text(directory / "commercial_report.md", "\n".join(commercial_md))

    judgement_md = [
        f"# {compound_name} 审判性建议",
        "",
        "## 最有力的支持证据是什么",
        "",
        judgement["strongest_support"],
        "",
        "## 最脆弱的假设是什么",
        "",
        judgement["weakest_assumption"],
        "",
        "## 哪些结论可能被过度解释",
        "",
        judgement["possible_overinterpretation"],
        "",
        "## 哪个实验最值得优先做",
        "",
        judgement["priority_experiment"],
        "",
        "## 什么情况下应该暂停或终止",
        "",
        judgement["pause_or_stop_conditions"],
        "",
        "## 最终是否建议推进",
        "",
        f"- score_based_recommendation: `{judgement['score_based_recommendation']}`",
        f"- red_team_recommendation: `{judgement['red_team_recommendation']}`",
        f"- final_decision: `{judgement['final_decision']}`",
        f"- override_reason: {markdown_value(judgement['override_reason'])}",
    ]
    write_text(directory / "judgement.md", "\n".join(judgement_md))
    return directory


def _set_cell_margins(cell: Any, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _set_table_geometry(table: Any, widths: list[int]) -> None:
    if sum(widths) != 9360:
        raise QMarkerError("DOCX 表格列宽必须合计 9360 DXA")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), "9360")
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = OxmlElement("w:tblInd")
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_ind)
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            tc_w = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths[idx]))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Inches(widths[idx] / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_margins(cell)


def _set_font(run: Any, *, size: float = 11, bold: bool = False, color: str = "000000") -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = section.right_margin = section.bottom_margin = section.left_margin = Inches(1)
    section.header_distance = section.footer_distance = Inches(0.492)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for style_name, size, color, before, after in (
        ("Heading 1", 16, "2E74B5", 16, 8),
        ("Heading 2", 13, "2E74B5", 12, 6),
        ("Heading 3", 12, "1F4D78", 8, 4),
    ):
        style = doc.styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _set_font(header.add_run("Q-Marker研究｜循证完整报告"), size=9, color="666666")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("第 ")
    _set_font(run, size=9, color="666666")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    _set_font(footer.add_run(" 页"), size=9, color="666666")


def generate_final_docx(project: str | Path, summary: dict[str, Any]) -> Path:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    doc = Document()
    _configure_document(doc)
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(16)
    title.paragraph_format.space_after = Pt(4)
    _set_font(title.add_run("QMarker Research 项目报告"), size=24, bold=True, color="000000")
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(16)
    _set_font(subtitle.add_run(str(context["manifest"].get("project_name") or "Unnamed project")), size=14, color="373737")
    plant = context["manifest"].get("plant") or {}
    for label, value in (
        ("植物", plant.get("name")),
        ("部位", plant.get("part")),
        ("提取方式", plant.get("extraction_method")),
        ("报告状态", "预可行性研究；非注册、临床或工程定案"),
    ):
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(2)
        _set_font(paragraph.add_run(f"{label}: "), bold=True)
        _set_font(paragraph.add_run(markdown_value(value)))

    doc.add_heading("执行结论", level=1)
    doc.add_paragraph(f"共形成 {len(ranking)} 个去重候选。当前第一候选为 {ranking[0]['canonical_name'] if ranking else '信息不足'}。所有结论受项目来源完整性约束。")
    doc.add_heading("候选排名", level=1)
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    headers = ["排名", "候选成分", "综合分", "建议"]
    for idx, header_text in enumerate(headers):
        cell = table.rows[0].cells[idx]
        cell.text = header_text
        for run in cell.paragraphs[0].runs:
            _set_font(run, bold=True)
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), "F2F4F7")
        cell._tc.get_or_add_tcPr().append(shading)
    header_properties = table.rows[0]._tr.get_or_add_trPr()
    repeat_header = OxmlElement("w:tblHeader")
    repeat_header.set(qn("w:val"), "true")
    header_properties.append(repeat_header)
    for row in ranking[:10]:
        cells = table.add_row().cells
        values = [row["rank"], row["canonical_name"], row["overall_score"], row["recommendation"]]
        for idx, value in enumerate(values):
            cells[idx].text = str(value)
            for run in cells[idx].paragraphs[0].runs:
                _set_font(run, size=9.5)
    _set_table_geometry(table, [720, 3600, 1440, 3600])

    route = summary.get("route") or {}
    doc.add_heading("商业化路线", level=1)
    doc.add_paragraph(f"初筛路线：{route.get('selected_route') or '信息不足'}；建议：{route.get('recommendation') or '信息不足'}。保健食品路线只有在允许功能配置已由当前官方来源更新后才可定案。")
    spec = summary.get("specification") or {}
    doc.add_heading("标准化提取物", level=1)
    doc.add_paragraph(f"产品：{spec.get('product_name') or '信息不足'}；状态：{spec.get('status') or '信息不足'}。")
    for marker in spec.get("markers", []):
        doc.add_paragraph(f"{marker.get('role')}: {marker.get('compound_name')}；范围 {marker.get('recommended_min_fraction')} - {marker.get('recommended_max_fraction')}；检测 {marker.get('analytical_method')}")
    economics = summary.get("economics") or {}
    baseline_scenario = next((item for item in economics.get("scenarios", []) if item.get("scenario") == "baseline"), {})
    target_output_kg = baseline_scenario.get("parameters", {}).get("target_output_kg", 1000)
    doc.add_heading(f"{target_output_kg:g} kg 物料与成本", level=1)
    doc.add_paragraph(f"估算状态：{economics.get('estimate_status') or '信息不足'}；币种：{economics.get('currency') or '未提供'}。")
    for scenario in economics.get("scenarios", []):
        doc.add_paragraph(
            f"{scenario['scenario']}: 原料 {scenario['raw_material_required_kg']:.2f} kg，批次 {scenario['total_batches']}，总成本 {scenario['total_cost']:.2f}，单位成本 {scenario['cost_per_kg']:.2f}/kg。"
        )
    doc.add_heading("风险与审判性结论", level=1)
    doc.add_paragraph("最脆弱的共同假设是单成分证据可以直接代表复杂提取物。应优先完成身份、绝对定量、三批一致性、回收率与目标功效的关联验证。若身份、稳定规格、安全性或物料守恒任一失败，应暂停。")
    doc.add_heading("当前限制", level=1)
    doc.add_paragraph("v1 不处理 FASTQ、mzML、厂商原始质谱或原始测序数据；不自动访问付费数据库；不替代法规、临床、安全、专利自由实施或工程设计意见；成本不应作为采购或投资定案。")
    output = project_path / "outputs" / "final_project_report.docx"
    doc.save(output)
    return output


def _generate_final_reports_legacy(project: str | Path, summary: dict[str, Any]) -> tuple[Path, Path]:
    project_path = Path(project).resolve()
    ranking = load_ranking(project_path)
    route = summary.get("route") or {}
    economics = summary.get("economics") or {}
    baseline = next((item for item in economics.get("scenarios", []) if item["scenario"] == "baseline"), None)
    judgement_lines = [
        "# 最终审判意见",
        "",
        f"- 综合第一候选：{ranking[0]['canonical_name'] if ranking else '信息不足'}",
        f"- 产品路线：{route.get('selected_route') or '信息不足'}",
        f"- 总体建议：{route.get('recommendation') or 'collect_more_evidence'}",
        f"- 基准单位成本：{baseline['cost_per_kg'] if baseline else '信息不足'} {economics.get('currency') or ''}/kg",
        "",
        "## 推进前置条件",
        "",
        "- 关键候选身份唯一确认。",
        "- 同植物、同部位、拟定工艺的绝对含量和三批一致性成立。",
        "- 目标功效、安全性和适用产品路线有直接证据。",
        "- 标准化规格通过物料守恒且中试回收率可复现。",
        "",
        "## 暂停或终止条件",
        "",
        "身份不能确认、关键规格无法稳定实现、出现不可接受安全信号、法规路径不成立或商业成本失去意义时暂停或终止。",
    ]
    judgement_path = project_path / "outputs" / "final_judgement.md"
    write_text(judgement_path, "\n".join(judgement_lines))
    report_lines = [
        "# QMarker Research 最终项目报告",
        "",
        f"候选数：{len(ranking)}。本项目结论为证据约束下的初步筛选，缺失事实没有被自动补写。",
        "",
        "## 排名摘要",
        "",
    ]
    report_lines.extend(f"- Top {row['rank']} {row['canonical_name']}：{row['overall_score']}；{row['recommendation']}；置信度 {row['evidence_confidence']}。" for row in ranking)
    report_lines.extend(
        [
            "",
            "## 产品路线",
            "",
            f"- {route.get('selected_route') or '信息不足'}：{route.get('recommendation') or '信息不足'}。",
            "",
            "## 生产经济性",
            "",
            f"- 状态：{economics.get('estimate_status') or '信息不足'}。",
        ]
    )
    for scenario in economics.get("scenarios", []):
        report_lines.append(f"- {scenario['scenario']}：原料 {scenario['raw_material_required_kg']:.2f} kg；总成本 {scenario['total_cost']:.2f}；每 kg {scenario['cost_per_kg']:.2f}。")
    report_lines.extend(["", "## 限制", "", "v1 不处理原始组学/质谱文件，不替代法规、安全、临床、工程或投资决策。"])
    markdown_path = project_path / "outputs" / "final_project_report.md"
    write_text(markdown_path, "\n".join(report_lines))
    docx_path = generate_final_docx(project_path, summary)
    return markdown_path, docx_path


def _plain(value: Any, fallback: str = "信息不足") -> str:
    if value in (None, "", [], {}):
        return fallback
    if isinstance(value, list):
        return "；".join(str(item) for item in value) if value else fallback
    if isinstance(value, dict):
        return "；".join(f"{key}: {item}" for key, item in value.items()) if value else fallback
    return str(value)


def _inline_reference(row: dict[str, Any]) -> str:
    title = _plain(row.get("citation") or row.get("study_id") or row.get("source_id"), "来源")
    url = str(row.get("url") or row.get("source_id") or row.get("source_url") or "").strip()
    if url.startswith(("https://", "http://")):
        return f"[{title}]({url})"
    return f"[{title}；项目中未提供可点击链接]"


def _detailed_markdown(project_path: Path, summary: dict[str, Any]) -> list[str]:
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    studies = _scoped_studies(project_path, load_appraised_evidence(project_path))
    content = load_content_evidence(project_path)
    from .deep_research import audit_research

    audit = audit_research(project_path)
    web = web_access_status(project_path)
    route = summary.get("route") or {}
    specification = summary.get("specification") or {}
    economics = summary.get("economics") or {}
    project_judgement = summary.get("project_judgement") or {}
    plant = context["manifest"].get("plant") or {}
    project_name = context["manifest"].get("project_name") or "QMarker Research 项目"
    top = ranking[0] if ranking else None
    lines = [
        f"# {project_name}｜QMarker Research 详细项目报告",
        "",
        "> 本报告由项目中带来源的结构化证据、确定性评分及物料成本模型生成。未提供的数据保留为信息缺口；图表用于比较和审阅，不提高证据等级。",
        "",
        "## 1. 项目范围与执行结论",
        "",
        f"- 植物：{_plain(plant.get('name'))}",
        f"- 使用部位：{_plain(plant.get('part'))}",
        f"- 提取方式：{_plain(plant.get('extraction_method'))}",
        f"- 候选数：{len(ranking)}",
        f"- 当前第一候选：{_plain(top.get('canonical_name') if top else None)}",
        f"- 第一候选综合分：{_plain(top.get('overall_score') if top else None)} / 10",
        f"- 第一候选证据置信度：{float(top.get('evidence_confidence') or 0):.1%}" if top else "- 第一候选证据置信度：信息不足",
        f"- 路线初筛：`{_plain(route.get('selected_route'))}`；建议：`{_plain(route.get('recommendation'))}`",
        "",
        "![候选成分综合排名](charts/candidate_ranking.svg)",
        "",
        "## 2. 数据质量与证据边界",
        "",
        f"- 联网状态：`{web.get('web_access_status')}`",
        f"- 研究状态：`{web.get('research_status')}`",
        f"- 检索截止日期：{_plain(web.get('research_cutoff_date'))}",
        f"- 是否源自冻结证据：{_plain(web.get('derived_from_frozen_evidence'))}",
        f"- 原始研究截止日期：{_plain(web.get('original_research_cutoff_date'))}",
        f"- 搜索日志数量：{audit.get('searches_logged', 0)}",
        "- 固定研究范围：`user_defined_24_functions`；范围外健康功能不进入评分或排序。",
        f"- 深度调研审计状态：`{_plain(audit.get('status'))}`",
        f"- 检索记录：{audit.get('searches_logged', 0)}",
        f"- 纳入研究/文件：{audit.get('project', {}).get('included_records', 0)}；可用记录：{audit.get('project', {}).get('usable_records', 0)}",
        f"- 证据域覆盖：{float(audit.get('project', {}).get('coverage') or 0):.1%}",
        f"- 平均自动审阅质量分：{float(audit.get('project', {}).get('mean_quality') or 0):.3f}",
        f"- 缺失证据域：{_plain(audit.get('project', {}).get('missing_domains'), '无')}",
        "- 自动质量分用于完整性、直接性、全文状态和偏倚风险的初筛，不等同于正式 GRADE、Cochrane RoB、毒理或法规评价。",
        "",
        "![证据域覆盖](charts/evidence_domain_coverage.svg)",
        "",
        "## 3. 候选排名与逐项判断",
        "",
        "| 排名 | 候选成分 | 综合分 | 置信度 | 科研价值 | 商业潜力 | 安全/法规 | 建议 |",
        "|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in ranking:
        lines.append(
            f"| {row.get('rank')} | {row.get('canonical_name')} | {float(row.get('overall_score') or 0):.3f} | "
            f"{float(row.get('evidence_confidence') or 0):.1%} | {float(row.get('scientific_value') or 0):.1f} | "
            f"{float(row.get('commercial_potential') or 0):.1f} | {float(row.get('safety_and_regulatory_readiness') or 0):.1f} | {row.get('recommendation')} |"
        )
    lines.extend(["", "![第一候选六维评分](charts/top_candidate_score_profile.svg)", ""])
    for row in ranking[:10]:
        lines.extend(
            [
                f"### Top {row.get('rank')}｜{row.get('canonical_name')}",
                "",
                f"- 综合分与建议：{float(row.get('overall_score') or 0):.3f}；`{row.get('recommendation')}`。该分数是配置权重下的决策排序，不是临床效应量。",
                f"- 证据置信度：{float(row.get('evidence_confidence') or 0):.1%}；深度调研覆盖：{_plain(row.get('deep_research_coverage'))}。",
                f"- 六维子项：植物/提取物 {row.get('plant_and_extract_evidence')}；含量/标志物 {row.get('content_and_marker_value')}；科研 {row.get('scientific_value')}；商业 {row.get('commercial_potential')}；开发 {row.get('development_feasibility')}；安全/法规 {row.get('safety_and_regulatory_readiness')}。",
                f"- 主要信息缺口：{_plain(row.get('missing_information'))}。",
                "",
            ]
        )
    lines.extend(
        [
            "## 4. 研究证据与主要参考来源",
            "",
            "> 下列每条事实性结果和可支持结论均在句后给出主要来源。专利、企业页面及数据库预测仅按其证据角色使用。",
            "",
        ]
    )
    if studies:
        domain_order = ["identity_and_quality", "content_and_process", "efficacy", "safety", "regulatory", "commercial", "patent"]
        for domain in domain_order:
            rows = [row for row in studies if row.get("domain") == domain]
            if not rows:
                continue
            lines.extend([f"### {domain}", ""])
            for row in sorted(rows, key=lambda item: float(item.get("quality_score") or 0), reverse=True):
                reference = _inline_reference(row)
                lines.extend(
                    [
                        f"#### {_plain(row.get('study_id'))}｜{_plain(row.get('study_design'))}",
                        "",
                        f"- 研究对象与材料：{_plain(row.get('population_model'))}；物种 {_plain(row.get('plant_species'))}；部位 {_plain(row.get('plant_part'))}；基质 {_plain(row.get('matrix'))}。{reference}",
                        f"- 暴露、比较与终点：{_plain(row.get('dose_exposure'))}；持续 {_plain(row.get('duration'))}；对照 {_plain(row.get('comparator'))}；终点 {_plain(row.get('endpoint'))}。{reference}",
                        f"- 主要结果：{_plain(row.get('result'))}；统计信息：{_plain(row.get('statistical_result'))}。{reference}",
                        f"- 可支持的窄结论：{_plain(row.get('supports'))}。{reference}",
                        f"- 审阅判断：证据角色 `{_plain(row.get('evidence_level'))}`；直接性 `{_plain(row.get('directness'))}`；偏倚风险 `{_plain(row.get('risk_of_bias'))}`；质量分 {float(row.get('quality_score') or 0):.3f}。",
                        f"- 局限与适用边界：{_plain(row.get('limitation'))}；{_plain(row.get('applicability'))}。",
                        "",
                    ]
                )
    else:
        lines.extend(["- 信息不足：项目中没有研究级证据台账。", ""])
    quantitative = [row for row in content if row.get("quantitative_mass_content")]
    relative = [row for row in content if not row.get("quantitative_mass_content")]
    lines.extend(
        [
            "## 5. 含量证据与质量标志物设计",
            "",
            f"- 可进入质量换算的绝对含量记录：{len(quantitative)}；不能进入质量计算的相对信号或其他记录：{len(relative)}。",
            "- 原植物、目标部位、分析提取液和成品提取物属于不同基质；不得在没有工艺回收率和收率桥接时直接互换。",
            "",
            "![绝对质量含量记录](charts/content_mass_fraction.svg)",
            "",
            f"- 标准化产品：{_plain(specification.get('product_name'))}；状态：`{_plain(specification.get('status'))}`。",
        ]
    )
    for marker in specification.get("markers", []):
        lines.append(
            f"- {_plain(marker.get('role'))}：{_plain(marker.get('compound_name'))}；推荐范围 "
            f"{_plain(marker.get('recommended_min_fraction'))}–{_plain(marker.get('recommended_max_fraction'))}；检测方法 {_plain(marker.get('analytical_method'))}。"
        )
    lines.extend(["", "## 6. 商业化路线", "", f"- 建议路线：`{_plain(route.get('selected_route'))}`；建议：`{_plain(route.get('recommendation'))}`。", ""])
    for title, key in (("保健食品", "health_food"), ("化妆品", "cosmetic")):
        group = route.get(key) or {}
        lines.extend([f"### {title}", "", f"- 当前是否通过全部门控：{group.get('viable', False)}；匹配方向：{_plain(group.get('matches'))}。"])
        lines.extend(f"- {check}: {'通过' if passed else '缺口'}" for check, passed in (group.get("checks") or {}).items())
        lines.append("")
    lines.extend(["![产品路线门控](charts/product_route_gates.svg)", "", "## 7. 1000 kg 生产与成本预估", "", f"- 估算状态：`{_plain(economics.get('estimate_status'))}`；币种：{_plain(economics.get('currency'))}。"])
    if economics.get("scenarios"):
        lines.extend(["", "| 情景 | 原料需求 kg | 批次 | 人员工时 | 总成本 | 每 kg 成本 | 质量守恒 |", "|---|---:|---:|---:|---:|---:|---|"])
        for scenario in economics["scenarios"]:
            lines.append(
                f"| {scenario.get('scenario')} | {float(scenario.get('raw_material_required_kg') or 0):,.2f} | {scenario.get('total_batches')} | "
                f"{float(scenario.get('labor_hours') or 0):,.1f} | {float(scenario.get('total_cost') or 0):,.2f} | "
                f"{float(scenario.get('cost_per_kg') or 0):,.2f} | {'通过' if (scenario.get('mass_balance') or {}).get('passes') else '未通过'} |"
            )
        lines.extend(["", "![保守、基准和乐观成本情景](charts/economics_scenarios.svg)", "", "### 成本敏感参数", ""])
        for item in economics.get("key_cost_parameters", []):
            impact = item.get("plus_10_percent_cost_per_kg_impact")
            lines.append(f"- {item.get('parameter')} 增加 10% 时，每 kg 成本影响：{impact} {_plain(economics.get('currency'), '')}/kg。")
    else:
        lines.extend(["", f"- 信息不足，缺失参数：{_plain(economics.get('missing_parameters'))}。不得据此输出虚假精确成本。"])
    lines.extend(
        [
            "",
            "## 8. 风险、审判与下一步",
            "",
            f"- 基于评分的项目建议：`{_plain(project_judgement.get('score_based_project_recommendation'))}`。",
            f"- 项目 red-team 建议：`{_plain(project_judgement.get('red_team_project_recommendation'))}`。",
            f"- 最终项目决定：`{_plain(project_judgement.get('final_project_decision'))}`。",
            f"- 推翻或限制原因：{_plain(project_judgement.get('override_reasons'))}。",
            "",
            "### 可改变决策的实验",
            "",
            *[f"- {item}" for item in project_judgement.get("decision_changing_experiments", [])],
            "",
            "### 暂停或终止条件",
            "",
            *[f"- {item}" for item in project_judgement.get("pause_or_stop_conditions", [])],
            "",
            "## 9. 交互式审阅入口",
            "",
            "打开同目录下的 `interactive_report.html`，可搜索候选、联动评分图、筛选研究、展开证据详情、审阅含量与路线门控，并下载嵌入的结构化报告数据。",
            "",
            "## 10. 来源索引",
            "",
        ]
    )
    seen: set[str] = set()
    for row in studies:
        reference = _inline_reference(row)
        if reference not in seen:
            seen.add(reference)
            lines.append(f"- {reference}｜证据角色：{_plain(row.get('evidence_level'))}｜全文状态：{_plain(row.get('full_text_status'))}")
    top_matrix = (
        load_function_matrices(project_path).get(str(top.get("canonical_name")), [])
        if top
        else []
    )
    lines.extend(
        [
            "",
            "## 11. Top候选固定24项功能匹配矩阵",
            "",
            "| ID | 官方功能名称 | 匹配状态 | 直接证据数 | 证据层级 | 功能分 | 局限 |",
            "|---|---|---|---:|---|---:|---|",
        ]
    )
    for row in top_matrix:
        lines.append(
            f"| {row.get('function_id')} | {row.get('official_function_name')} | "
            f"{row.get('match_state')} | {row.get('direct_evidence_count')} | "
            f"{_plain(row.get('evidence_level'))} | {float(row.get('function_score') or 0):.3f} | "
            f"{_plain(row.get('limitations'))} |"
        )
    return lines


def _docx_labeled_paragraph(doc: Document, label: str, value: Any) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(4)
    _set_font(paragraph.add_run(label), bold=True)
    _set_font(paragraph.add_run(_plain(value)))


def generate_detailed_docx(project: str | Path, summary: dict[str, Any]) -> Path:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    studies = _scoped_studies(project_path, load_appraised_evidence(project_path))
    content = load_content_evidence(project_path)
    from .deep_research import audit_research

    audit = audit_research(project_path)
    web = web_access_status(project_path)
    route = summary.get("route") or {}
    specification = summary.get("specification") or {}
    economics = summary.get("economics") or {}
    project_judgement = summary.get("project_judgement") or {}
    plant = context["manifest"].get("plant") or {}
    doc = Document()
    _configure_document(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(5)
    _set_font(title.add_run("QMarker Research 详细项目报告"), size=23, bold=True, color="17324D")
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    _set_font(subtitle.add_run(str(context["manifest"].get("project_name") or "Unnamed project")), size=14, color="4B6075")
    notice = doc.add_paragraph()
    notice.paragraph_format.space_after = Pt(12)
    _set_font(
        notice.add_run("本报告只使用项目中带来源的结构化证据。未提供的信息保持为空；评分与图表不提高证据等级。"),
        size=9.5,
        color="805500",
    )

    doc.add_heading("1. 项目范围与执行结论", level=1)
    _docx_labeled_paragraph(doc, "植物：", plant.get("name"))
    _docx_labeled_paragraph(doc, "使用部位：", plant.get("part"))
    _docx_labeled_paragraph(doc, "提取方式：", plant.get("extraction_method"))
    top = ranking[0] if ranking else {}
    _docx_labeled_paragraph(doc, "综合第一候选：", top.get("canonical_name"))
    _docx_labeled_paragraph(doc, "当前路线与建议：", f"{_plain(route.get('selected_route'))}；{_plain(route.get('recommendation'))}")

    doc.add_heading("2. 数据质量与证据边界", level=1)
    project_audit = audit.get("project") or {}
    _docx_labeled_paragraph(doc, "联网状态：", web.get("web_access_status"))
    _docx_labeled_paragraph(doc, "研究状态：", web.get("research_status"))
    _docx_labeled_paragraph(doc, "检索截止日期：", web.get("research_cutoff_date"))
    _docx_labeled_paragraph(doc, "是否源自冻结证据：", web.get("derived_from_frozen_evidence"))
    _docx_labeled_paragraph(doc, "原始研究截止日期：", web.get("original_research_cutoff_date"))
    _docx_labeled_paragraph(doc, "固定研究范围：", "user_defined_24_functions（范围外功能不进入评分或排序）")
    _docx_labeled_paragraph(doc, "深度调研状态：", audit.get("status"))
    _docx_labeled_paragraph(doc, "检索与证据记录：", f"检索 {audit.get('searches_logged', 0)}；纳入 {project_audit.get('included_records', 0)}；可用 {project_audit.get('usable_records', 0)}")
    _docx_labeled_paragraph(doc, "证据域覆盖：", f"{float(project_audit.get('coverage') or 0):.1%}")
    _docx_labeled_paragraph(doc, "缺失证据域：", project_audit.get("missing_domains"))
    doc.add_paragraph("自动证据质量分用于完整性、直接性、全文状态和偏倚风险初筛，不等同于正式 GRADE、Cochrane RoB、毒理或法规评价。")

    doc.add_heading("3. 候选排名与逐项判断", level=1)
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    headers = ["排名", "候选", "综合分", "置信度", "建议", "主要缺口"]
    for index, text_value in enumerate(headers):
        table.rows[0].cells[index].text = text_value
        for run in table.rows[0].cells[index].paragraphs[0].runs:
            _set_font(run, size=9, bold=True)
    for row in ranking:
        cells = table.add_row().cells
        values = [
            row.get("rank"),
            row.get("canonical_name"),
            f"{float(row.get('overall_score') or 0):.3f}",
            f"{float(row.get('evidence_confidence') or 0):.1%}",
            row.get("recommendation"),
            _plain(row.get("missing_information")),
        ]
        for index, value in enumerate(values):
            cells[index].text = str(value)
            for run in cells[index].paragraphs[0].runs:
                _set_font(run, size=8.2)
    _set_table_geometry(table, [600, 1900, 900, 950, 1700, 3310])
    for row in ranking[:10]:
        doc.add_heading(f"Top {row.get('rank')}｜{row.get('canonical_name')}", level=2)
        _docx_labeled_paragraph(doc, "综合判断：", f"{float(row.get('overall_score') or 0):.3f} / 10；{row.get('recommendation')}；证据置信度 {float(row.get('evidence_confidence') or 0):.1%}")
        _docx_labeled_paragraph(
            doc,
            "六维子项：",
            f"植物/提取物 {row.get('plant_and_extract_evidence')}；含量/标志物 {row.get('content_and_marker_value')}；科研 {row.get('scientific_value')}；商业 {row.get('commercial_potential')}；开发 {row.get('development_feasibility')}；安全/法规 {row.get('safety_and_regulatory_readiness')}",
        )
        _docx_labeled_paragraph(doc, "主要信息缺口：", row.get("missing_information"))

    doc.add_heading("4. 研究证据与句后来源", level=1)
    doc.add_paragraph("下列记录逐项保留研究设计、材料、暴露、结果、可支持结论、审阅判断、局限及适用边界。结果与可支持结论后直接列出主要来源。")
    if studies:
        domains = ["identity_and_quality", "content_and_process", "efficacy", "safety", "regulatory", "commercial", "patent"]
        for domain in domains:
            rows = [row for row in studies if row.get("domain") == domain]
            if not rows:
                continue
            doc.add_heading(domain, level=2)
            for row in sorted(rows, key=lambda item: float(item.get("quality_score") or 0), reverse=True):
                doc.add_heading(f"{_plain(row.get('study_id'))}｜{_plain(row.get('citation'))}", level=3)
                source = str(row.get("url") or "项目中未提供可点击链接")
                _docx_labeled_paragraph(doc, "研究设计与对象：", f"{_plain(row.get('study_design'))}；{_plain(row.get('population_model'))}；样本量 {_plain(row.get('sample_size'))}")
                _docx_labeled_paragraph(doc, "材料与基质：", f"物种 {_plain(row.get('plant_species'))}；部位 {_plain(row.get('plant_part'))}；基质 {_plain(row.get('matrix'))}")
                _docx_labeled_paragraph(doc, "暴露、对照与终点：", f"{_plain(row.get('dose_exposure'))}；持续 {_plain(row.get('duration'))}；对照 {_plain(row.get('comparator'))}；终点 {_plain(row.get('endpoint'))}")
                _docx_labeled_paragraph(doc, "主要结果：", f"{_plain(row.get('result'))} 主要来源：{source}")
                _docx_labeled_paragraph(doc, "统计信息：", row.get("statistical_result"))
                _docx_labeled_paragraph(doc, "可支持的窄结论：", f"{_plain(row.get('supports'))} 主要来源：{source}")
                _docx_labeled_paragraph(doc, "审阅判断：", f"证据角色 {_plain(row.get('evidence_level'))}；直接性 {_plain(row.get('directness'))}；偏倚风险 {_plain(row.get('risk_of_bias'))}；质量分 {float(row.get('quality_score') or 0):.3f}")
                _docx_labeled_paragraph(doc, "局限与适用边界：", f"{_plain(row.get('limitation'))}；{_plain(row.get('applicability'))}")
    else:
        doc.add_paragraph("信息不足：项目中没有研究级证据台账，不能将候选评分解释为完成了深度调研。")

    doc.add_heading("4.1 Top候选固定24项功能匹配矩阵", level=2)
    top_matrix = (
        load_function_matrices(project_path).get(str(top.get("canonical_name")), [])
        if top
        else []
    )
    matrix_table = doc.add_table(rows=1, cols=5)
    matrix_table.style = "Table Grid"
    for index, header in enumerate(["ID", "官方功能名称", "状态", "直接证据数", "功能分"]):
        matrix_table.rows[0].cells[index].text = header
    for row in top_matrix:
        cells = matrix_table.add_row().cells
        for index, value in enumerate(
            [
                row.get("function_id"),
                row.get("official_function_name"),
                row.get("match_state"),
                row.get("direct_evidence_count"),
                row.get("function_score"),
            ]
        ):
            cells[index].text = str(value)
            for run in cells[index].paragraphs[0].runs:
                _set_font(run, size=8)
    _set_table_geometry(matrix_table, [800, 4100, 1000, 1500, 1960])

    doc.add_heading("5. 含量与质量标志物", level=1)
    quantitative = [row for row in content if row.get("quantitative_mass_content")]
    relative = [row for row in content if not row.get("quantitative_mass_content")]
    _docx_labeled_paragraph(doc, "记录边界：", f"绝对质量含量 {len(quantitative)} 条；相对信号或其他不可换算记录 {len(relative)} 条。相对峰面积不进入物料或规格计算。")
    if content:
        table = doc.add_table(rows=1, cols=6)
        table.style = "Table Grid"
        headers = ["成分", "含量", "基质", "方法", "质量计算", "来源"]
        for index, text_value in enumerate(headers):
            table.rows[0].cells[index].text = text_value
        for row in content[:40]:
            cells = table.add_row().cells
            values = [row.get("compound_name"), f"{row.get('content_value')} {row.get('content_unit')}", row.get("matrix"), row.get("analytical_method"), "是" if row.get("quantitative_mass_content") else "否", row.get("source_id")]
            for index, value in enumerate(values):
                cells[index].text = _plain(value)
                for run in cells[index].paragraphs[0].runs:
                    _set_font(run, size=7.8)
        _set_table_geometry(table, [1500, 1100, 1300, 1800, 900, 2760])
    _docx_labeled_paragraph(doc, "标准化产品：", f"{_plain(specification.get('product_name'))}；状态 {_plain(specification.get('status'))}")
    for marker in specification.get("markers", []):
        _docx_labeled_paragraph(doc, f"{_plain(marker.get('role'))}：", f"{_plain(marker.get('compound_name'))}；范围 {_plain(marker.get('recommended_min_fraction'))}–{_plain(marker.get('recommended_max_fraction'))}；检测 {_plain(marker.get('analytical_method'))}")

    doc.add_heading("6. 商业化路线门控", level=1)
    _docx_labeled_paragraph(doc, "建议路线：", f"{_plain(route.get('selected_route'))}；{_plain(route.get('recommendation'))}")
    for title_text, key in (("保健食品", "health_food"), ("化妆品", "cosmetic")):
        group = route.get(key) or {}
        doc.add_heading(title_text, level=2)
        _docx_labeled_paragraph(doc, "整体门控：", "通过" if group.get("viable") else "存在缺口")
        _docx_labeled_paragraph(doc, "匹配方向：", group.get("matches"))
        for check, passed in (group.get("checks") or {}).items():
            _docx_labeled_paragraph(doc, f"{'●' if passed else '○'} {check}：", "通过" if passed else "缺口")

    doc.add_heading("7. 生产与成本情景", level=1)
    _docx_labeled_paragraph(doc, "估算状态：", economics.get("estimate_status"))
    if economics.get("scenarios"):
        table = doc.add_table(rows=1, cols=7)
        table.style = "Table Grid"
        headers = ["情景", "原料 kg", "批次", "工时", "总成本", "每 kg", "守恒"]
        for index, text_value in enumerate(headers):
            table.rows[0].cells[index].text = text_value
        for row in economics["scenarios"]:
            cells = table.add_row().cells
            values = [row.get("scenario"), f"{float(row.get('raw_material_required_kg') or 0):,.2f}", row.get("total_batches"), f"{float(row.get('labor_hours') or 0):,.1f}", f"{float(row.get('total_cost') or 0):,.2f}", f"{float(row.get('cost_per_kg') or 0):,.2f}", "通过" if (row.get("mass_balance") or {}).get("passes") else "未通过"]
            for index, value in enumerate(values):
                cells[index].text = str(value)
                for run in cells[index].paragraphs[0].runs:
                    _set_font(run, size=8)
        _set_table_geometry(table, [1200, 1450, 750, 1000, 1600, 1500, 1860])
        doc.add_heading("关键敏感参数", level=2)
        for item in economics.get("key_cost_parameters", []):
            _docx_labeled_paragraph(doc, f"{item.get('parameter')}：", f"参数增加 10% 时，每 kg 成本影响 {item.get('plus_10_percent_cost_per_kg_impact')} {_plain(economics.get('currency'), '')}/kg")
    else:
        _docx_labeled_paragraph(doc, "缺失参数：", economics.get("missing_parameters"))
        doc.add_paragraph("关键数据不足，因此未输出虚假精确的总成本或单位成本。")

    doc.add_heading("8. 风险、审判与下一步", level=1)
    _docx_labeled_paragraph(doc, "基于评分的项目建议：", project_judgement.get("score_based_project_recommendation"))
    _docx_labeled_paragraph(doc, "项目 red-team 建议：", project_judgement.get("red_team_project_recommendation"))
    _docx_labeled_paragraph(doc, "最终项目决定：", project_judgement.get("final_project_decision"))
    _docx_labeled_paragraph(doc, "推翻或限制原因：", project_judgement.get("override_reasons"))
    doc.add_heading("可改变决策的实验", level=2)
    for item in project_judgement.get("decision_changing_experiments", []):
        doc.add_paragraph(item, style="List Bullet")
    doc.add_heading("暂停或终止条件", level=2)
    for item in project_judgement.get("pause_or_stop_conditions", []):
        doc.add_paragraph(item, style="List Bullet")

    doc.add_heading("9. 可视化与交互审阅", level=1)
    doc.add_paragraph("同目录的 final_project_report.md 引用 outputs/charts 下六幅可审阅 SVG 图；interactive_report.html 提供候选搜索、评分联动、研究筛选、证据展开、路线与成本查看及嵌入数据下载。")
    doc.add_heading("10. 当前限制", level=1)
    doc.add_paragraph("本报告是证据约束下的预可行性输出，不替代法规、临床、安全、毒理、专利自由实施、工程设计或投资定案。v1 不处理 FASTQ、mzML、厂商原始质谱或原始测序数据。")

    output = project_path / "outputs" / "final_project_report.docx"
    doc.save(output)
    return output


_PUBLIC_LABELS = {
    "high_priority": "优先深入研究",
    "promising": "具有较好潜力",
    "early_signal": "存在早期线索",
    "no_clear_signal": "暂未发现明确线索",
    "not_yet_researched": "尚未完成调研",
    "primary_research_target": "首要研究对象",
    "priority_advancement_target": "重点推进对象",
    "worth_validating": "值得验证",
    "low_priority_reserve": "低优先级储备",
    "not_recommended_for_investment": "暂不建议投入",
    "first_choice_direction": "首选研究方向",
    "priority_validation_direction": "重点验证方向",
    "worth_supplementary_validation": "值得补充验证",
    "not_current_priority": "目前不建议优先",
    "do_not_continue": "不支持继续投入",
    "consistent_positive": "结果方向一致且以阳性为主",
    "mixed": "阳性与无显著结果并存",
    "inconsistent": "结果存在矛盾或反向信号",
    "no_positive_result": "当前未见阳性结果",
    "insufficient_evidence": "证据不足，尚不能判断一致性",
    "evidence_synthesis": "系统综述或Meta分析",
    "human": "人体研究",
    "animal": "动物研究",
    "cell": "细胞研究",
    "biochemical": "生化机制研究",
    "mechanistic_hypothesis": "机制假设或计算预测",
    "limited_disclosure": "专利或申请人有限披露",
    "not_available": "尚无可用证据层级",
    "systematic_review": "系统综述",
    "meta_analysis": "Meta分析",
    "randomized_controlled_trial": "随机对照人体研究",
    "controlled_human_trial": "对照人体研究",
    "human_clinical": "人体临床研究",
    "human_observational": "观察性人体研究",
    "observational_human": "观察性人体研究",
    "animal": "动物研究",
    "cell": "细胞研究",
    "biochemical": "生化研究",
    "network_pharmacology": "网络药理学",
    "molecular_docking": "分子对接",
    "database_prediction": "数据库预测",
    "patent": "专利申请人数据",
    "information_missing": "信息不足",
    "insufficient": "资料不足",
    "preliminary": "仅达到初步准备状态",
    "positive": "阳性",
    "null": "无显著结果",
    "negative": "阴性",
    "contradictory": "矛盾",
    "adverse": "不利结果",
    "not_classified": "尚未分类",
    "regulatory_review_required": "尚需法规核查",
    "collect_more_evidence": "需要补充产品开发证据",
    "research_only": "当前仅适合作为科研储备",
    "pause": "产品开发暂缓",
    "stop": "产品开发停止",
    "prioritize": "产品开发优先推进",
    "validate_then_proceed": "完成验证后推进产品开发",
    "information_insufficient": "尚不具备可靠成本测算条件",
    "pre_feasibility_estimate": "仅达到预可行性估算",
    "decision_grade": "达到决策级估算",
    "live_search_available": "实时联网检索已验证",
    "research_in_progress": "调研持续进行",
    "research_complete": "本轮调研已完成",
    "draft_requires_route_and_efficacy_validation": "规格草案仍需产品路线与功效验证",
    "whole_extract": "陈皮或陈皮提取物",
    "plant_extract": "植物提取物",
    "compound": "候选单体",
    "mechanism": "机制证据",
}

_MISSING_LABELS = {
    "content_and_marker_value": "缺少目标样品的批次含量数据",
    "scientific_value": "该成分的直接功效研究较少",
    "safety_evidence": "尚未完成安全性资料整理",
    "safety_and_regulatory_readiness": "安全与法规资料仍不完整",
    "regulatory_evidence": "尚未核查当前法规状态",
    "traceable_commercial_evidence": "尚未获得可追溯的市场资料",
    "commercial_potential": "商业证据尚未完成整理",
    "development_feasibility": "工艺放大与开发可行性资料不足",
    "same_species_validation": "仍需完成目标植物同物种验证",
    "unambiguous_identity": "成分身份仍需进一步确认",
}


def _public(value: Any) -> str:
    if value in (None, "", [], {}):
        return "信息不足"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, list):
        return "；".join(_public(item) for item in value)
    if isinstance(value, dict):
        return "；".join(f"{_public(key)}：{_public(item)}" for key, item in value.items())
    text = str(value)
    return _PUBLIC_LABELS.get(text, _MISSING_LABELS.get(text, text))


def _public_missing(values: list[Any]) -> str:
    translated = []
    for item in values or []:
        text = str(item)
        if text.startswith("deep_research:"):
            domain = text.split(":", 1)[1]
            translated.append(
                {
                    "minimum_compound_records": "该成分的研究记录数量仍不足",
                    "commercial": "商业资料尚未完成整理",
                    "safety": "安全资料尚未完成整理",
                    "regulatory": "法规资料尚未完成整理",
                    "content_and_process": "含量与工艺资料尚未完成整理",
                    "efficacy": "功效研究资料尚未完成整理",
                    "patent": "专利资料尚未完成整理",
                    "identity_and_quality": "身份与质量资料尚未完成整理",
                }.get(domain, "该方向仍需要继续调研")
            )
        else:
            translated.append(_MISSING_LABELS.get(text, "该方向仍需要继续调研"))
    return "；".join(dict.fromkeys(translated)) or "未记录重大信息缺口"


def _top_cells(matrix: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    signal = [
        row
        for row in matrix
        if row.get("research_potential_level")
        in {"high_priority", "promising", "early_signal"}
    ]
    return sorted(
        signal or matrix,
        key=lambda row: -float(row.get("research_potential_score") or 0),
    )[:limit]


def _featured_candidates(
    ranking: list[dict[str, Any]], limit: int = 6
) -> list[dict[str, Any]]:
    featured = list(ranking[:limit])
    requested_case_names = {"hesperidin", "nobiletin", "tangeretin"}
    for row in ranking:
        if str(row.get("canonical_name") or "").casefold() not in requested_case_names:
            continue
        if row in featured:
            continue
        if len(featured) >= limit:
            featured[-1] = row
        else:
            featured.append(row)
    return featured


_COMPOUND_DISPLAY = {
    "hesperidin": "Hesperidin（橙皮苷）",
    "nobiletin": "Nobiletin（川陈皮素）",
    "tangeretin": "Tangeretin（橘皮素）",
    "naringin": "Naringin（柚皮苷）",
    "heptamethoxyflavone": "3,5,6,7,8,3',4'-Heptamethoxyflavone",
    "5-demethylnobiletin": "5-Hydroxy-6,7,8,3',4'-pentamethoxyflavone（5DN）",
    "whole_extract": "陈皮或陈皮提取物",
    "project_level": "项目整体",
}


def _compound_display(value: Any) -> str:
    text = str(value or "")
    return _COMPOUND_DISPLAY.get(text.casefold(), text)


def _load_evidence_complete(project_path: Path) -> dict[str, Any]:
    from .evidence_reporting import generate_evidence_complete_artifacts

    return generate_evidence_complete_artifacts(project_path)


def _claim_reference(
    claims: list[dict[str, Any]],
    compound: str,
    *,
    claim_type: str,
    function_id: str = "",
) -> str:
    for claim in claims:
        if (
            name_key(claim.get("compound_name")) == name_key(compound)
            and claim.get("claim_type") == claim_type
            and (not function_id or claim.get("function_id") == function_id)
        ):
            claim_id = str(claim.get("claim_id") or "")
            urls = claim.get("source_urls") or []
            return f" [{claim_id}]({urls[0]})" if urls else f" [{claim_id}]"
    return ""


def _claim_suffix(claim: dict[str, Any]) -> str:
    urls = claim.get("source_urls") or []
    claim_id = str(claim.get("claim_id") or "")
    return f" [{claim_id}]({urls[0]})" if urls else f" [{claim_id}]"


def _meaningful_function_ids(
    matrices: dict[str, list[dict[str, Any]]], compounds: list[str]
) -> list[str]:
    ordered: list[str] = []
    for compound in compounds:
        for cell in _top_cells(matrices.get(compound, []), 6):
            function_id = str(cell.get("function_id") or "")
            if (
                function_id
                and cell.get("research_potential_level")
                in {"high_priority", "promising", "early_signal"}
                and function_id not in ordered
            ):
                ordered.append(function_id)
    return ordered


def _executive_summary_lines(project_path: Path, summary: dict[str, Any]) -> list[str]:
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    matrices = load_function_matrices(project_path)
    evidence_complete = _load_evidence_complete(project_path)
    claims = evidence_complete["claims"]
    key_data = evidence_complete["key_experimental_data"]
    commercial = evidence_complete["commercial_research"]
    name = context["manifest"].get("project_name") or "植物候选成分研究"
    lines = [
        f"# {name}执行摘要",
        "",
        "## 1. 最重要的研究发现",
        "",
        "本摘要首先回答哪些成分和功能方向最值得研究。研究潜力不等于功能宣称成立；不能宣称，也不等于没有科研价值。",
        "",
    ]
    featured = _featured_candidates(ranking)
    for row in featured:
        compound = str(row.get("canonical_name"))
        cells = _top_cells(matrices.get(compound, []))
        directions = "；".join(
            f"{cell.get('official_function_name')}（{_public(cell.get('function_recommendation'))}，"
            f"{_public(cell.get('highest_evidence_level'))}）"
            for cell in cells
        )
        lines.append(
            f"- **{_compound_display(compound)}**：当前排名第{row.get('rank')}，科研潜力 "
            f"{float(row.get('research_potential_score') or 0):.2f}/10，明确建议“"
            f"{_public(row.get('research_recommendation'))}”。优先方向：{directions or '当前没有进入优先列表的功能方向'}。"
            f"{_claim_reference(claims, compound, claim_type='candidate_ranking')}"
        )
    top_names = [str(row.get("canonical_name")) for row in featured]
    meaningful_ids = _meaningful_function_ids(matrices, top_names)
    function_lookup = {
        str(row.get("function_id")): row
        for row in (matrices.get(top_names[0], []) if top_names else [])
    }
    lines.extend(
        [
            "",
            "## 2. 有证据的成分×功能潜力总览",
            "",
            "正文只展示已经形成研究信号的方向；全部24项检索状态见详细报告技术附录。",
            "",
            "| 功能 | " + " | ".join(_compound_display(item) for item in top_names) + " |",
            "|---|" + "|".join(["---"] * len(top_names)) + "|",
        ]
    )
    for function_id in meaningful_ids:
        function = function_lookup.get(function_id, {})
        cells = []
        for compound in top_names:
            row = next(
                (item for item in matrices.get(compound, []) if item.get("function_id") == function_id),
                {},
            )
            level = row.get("research_potential_level")
            cells.append(
                _public(row.get("function_recommendation"))
                if level in {"high_priority", "promising", "early_signal"}
                else "—"
            )
        lines.append(
            f"| {function.get('official_function_name')} | " + " | ".join(cells) + " |"
        )
    lines.extend(["", "## 3. 关键实验数据", ""])
    lines.extend(
        [
            "| 成分 | 功能 | 模型/人群 | 剂量 | 时间 | 主要结果 | 统计学 | 数据来源 |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    featured_keys = {name_key(item) for item in top_names}
    for datum in [
        row for row in key_data if name_key(row.get("compound_name")) in featured_keys
    ][:12]:
        reference = (
            f"[{datum.get('evidence_id')}]({datum.get('source_url')})"
            if datum.get("source_url")
            else str(datum.get("evidence_id") or "")
        )
        lines.append(
            f"| {_compound_display(datum.get('compound_name'))} | {datum.get('official_function_name')} | "
            f"{_public(datum.get('model_or_population'))} | {_public(datum.get('dose_or_concentration'))} | "
            f"{_public(datum.get('duration'))} | {_public(datum.get('numeric_result'))} | "
            f"{_public(datum.get('statistical_result'))} | {datum.get('data_access_level_zh')}；{reference} |"
        )
    lines.extend(["", "## 4. 重点成分分析", ""])
    for row in featured:
        compound = str(row.get("canonical_name"))
        lines.extend([f"### {_compound_display(compound)}", ""])
        for cell in _top_cells(matrices.get(compound, []), 3):
            ref = _claim_reference(
                claims,
                compound,
                claim_type="function_priority",
                function_id=str(cell.get("function_id") or ""),
            )
            lines.extend(
                [
                    f"- **{cell.get('official_function_name')}**：{_public(cell.get('function_recommendation'))}，"
                    f"{float(cell.get('research_potential_score') or 0):.2f}/10；"
                    f"证据对象：单体直接支持{'有' if cell.get('compound_direct_support') else '无'}、"
                    f"提取物背景支持{'有' if cell.get('extract_level_support') else '无'}、"
                    f"机制支持{'有' if cell.get('mechanism_support') else '无'}。{ref}",
                    f"  判断理由：{cell.get('research_rationale')}",
                    f"  主要不确定性：{_public(cell.get('main_uncertainties'))}",
                    f"  推荐实验：{cell.get('recommended_next_experiment')}",
                ]
            )
        lines.append("")
    experiment_claims = [
        claim
        for claim in claims
        if claim.get("claim_type") == "recommended_experiment"
        and claim.get("claim_text_zh")
    ][:8]
    lines.extend(
        [
            "## 5. 研究策略建议",
            "",
            *[
                f"- {claim.get('claim_text_zh')}{_claim_suffix(claim)}"
                for claim in experiment_claims
            ],
            "",
            "## 6. 商业机会与产品开发附加评估",
            "",
        ]
    )
    for item in commercial[:6]:
        source = (
            f"[查看来源]({item.get('source_url')})"
            if item.get("source_url")
            else "本次未获得公开链接"
        )
        lines.append(
            f"- **{_compound_display(item.get('compound_name'))}**：{item.get('finding_zh')} "
            f"{source}"
        )
    lines.append("")
    for row in featured:
        lines.append(
            f"- {_compound_display(row.get('canonical_name'))}：Q-Marker适用性 "
            f"{float(row.get('qmarker_suitability_score') or 0):.2f}/10；产品开发准备度 "
            f"{float(row.get('product_development_readiness_score') or 0):.2f}/10。"
        )
    lines.extend(
        [
            "",
            "功能宣称、法规准入、规格冻结和成本测算需要各自的额外证据。上述不足不改变科研潜力排序，也不会把科研候选自动判为停止。",
        ]
    )
    return lines


def _research_detailed_markdown(
    project_path: Path, summary: dict[str, Any]
) -> list[str]:
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    matrices = load_function_matrices(project_path)
    evidence_complete = _load_evidence_complete(project_path)
    claims = evidence_complete["claims"]
    key_data = evidence_complete["key_experimental_data"]
    commercial_findings = evidence_complete["commercial_research"]
    studies = _scoped_studies(project_path, load_appraised_evidence(project_path))
    audit = audit_research(project_path)
    web = web_access_status(project_path)
    route = summary.get("route") or {}
    specification = summary.get("specification") or {}
    economics = summary.get("economics") or {}
    plant = context["manifest"].get("plant") or {}
    name = context["manifest"].get("project_name") or "植物候选成分研究"
    lines = [
        f"# {name}详细研究报告",
        "",
        "> 本报告以24项健康功能中的研究潜力为主线。研究潜力、Q-Marker适用性与产品开发准备度相互独立；机制、细胞及提取物证据可以构成早期线索，但不能单独支持功能宣称。",
        "",
        "## 1. 项目概览",
        "",
        f"- 目标植物：{_public(plant.get('name'))}",
        f"- 使用部位：{_public(plant.get('part'))}",
        f"- 起始材料与提取边界：{_public(plant.get('extraction_method'))}",
        f"- 候选成分数量：{len(ranking)}",
        f"- 检索截止日期：{_public(web.get('research_cutoff_date'))}",
        f"- 联网状态：{_public(web.get('web_access_status'))}",
        f"- 当前检索状态：{_public(web.get('research_status'))}",
        "",
        "## 2. 核心研究发现",
        "",
    ]
    featured = _featured_candidates(ranking)
    for row in featured:
        compound = str(row.get("canonical_name"))
        cells = _top_cells(matrices.get(compound, []))
        lines.append(
            f"- **{_compound_display(compound)}**（当前排名第{row.get('rank')}，"
            f"{float(row.get('research_potential_score') or 0):.2f}/10，"
            f"{_public(row.get('research_recommendation'))}）："
            + "；".join(
                f"{cell.get('official_function_name')}—{_public(cell.get('function_recommendation'))}"
                for cell in cells
            )
            + _claim_reference(claims, compound, claim_type="candidate_ranking")
        )
    top_names = [str(row.get("canonical_name")) for row in featured]
    full_function_rows = matrices.get(top_names[0], []) if top_names else []
    meaningful_ids = _meaningful_function_ids(matrices, top_names)
    function_rows = [
        row for row in full_function_rows if row.get("function_id") in meaningful_ids
    ]
    lines.extend(
        [
            "",
            "## 3. 有证据的功能潜力总览",
            "",
            "正文隐藏未发现证据和未完成的技术项；全部24项检索覆盖见第12节技术附录。",
            "",
            "| 功能 | " + " | ".join(_compound_display(item) for item in top_names) + " |",
            "|---|" + "|".join(["---"] * len(top_names)) + "|",
        ]
    )
    for function in function_rows:
        values = []
        for compound in top_names:
            cell = next(
                (
                    item for item in matrices.get(compound, [])
                    if item.get("function_id") == function.get("function_id")
                ),
                {},
            )
            values.append(
                (
                    f"{_public(cell.get('function_recommendation'))} "
                    f"({float(cell.get('research_potential_score') or 0):.1f})"
                    if cell.get("research_potential_level")
                    in {"high_priority", "promising", "early_signal"}
                    else "—"
                )
            )
        lines.append(
            f"| {function.get('official_function_name')} | " + " | ".join(values) + " |"
        )
    lines.extend(
        [
            "",
            "## 4. 候选成分科研潜力排名",
            "",
            "| 排名 | 候选成分 | 科研潜力分 | 最值得研究的功能 | 最高证据层级 | 证据一致性 | 建议 |",
            "|---:|---|---:|---|---|---|---|",
        ]
    )
    for row in ranking:
        top_function = (row.get("top_research_directions") or [{}])[0].get(
            "official_function_name", "当前没有进入优先列表的功能方向"
        )
        lines.append(
            f"| {row.get('rank')} | {_compound_display(row.get('canonical_name'))} | "
            f"{float(row.get('research_potential_score') or 0):.2f} | {top_function} | "
            f"{_public(row.get('highest_evidence_level'))} | "
            f"{_public(row.get('evidence_consistency'))} | "
            f"{_public(row.get('research_recommendation'))} |"
        )
    lines.extend(["", "## 5. 每个重点成分的功能方向分析", ""])
    for row in featured:
        compound = str(row.get("canonical_name"))
        lines.extend(
            [
                f"### {_compound_display(compound)}",
                "",
                f"科研潜力分：{float(row.get('research_potential_score') or 0):.2f}/10；"
                f"建议：{_public(row.get('research_recommendation'))}。",
                "",
            ]
        )
        for cell in _top_cells(matrices.get(compound, [])):
            ref = _claim_reference(
                claims,
                compound,
                claim_type="function_priority",
                function_id=str(cell.get("function_id") or ""),
            )
            lines.extend(
                [
                    f"#### {cell.get('official_function_name')}｜{_public(cell.get('function_recommendation'))}",
                    "",
                    f"- 评分与证据阶段：{float(cell.get('research_potential_score') or 0):.2f}/10；"
                    f"{_public(cell.get('evidence_stage'))}；最高层级为{_public(cell.get('highest_evidence_level'))}。",
                    f"- 证据对象：单体直接支持{'有' if cell.get('compound_direct_support') else '无'}；"
                    f"提取物背景支持{'有' if cell.get('extract_level_support') else '无'}；"
                    f"机制支持{'有' if cell.get('mechanism_support') else '无'}。",
                    f"- 结果方向：阳性 {cell.get('positive_evidence_count', 0)}；无显著 {cell.get('null_evidence_count', 0)}；"
                    f"阴性或不利 {cell.get('negative_evidence_count', 0)}；矛盾 {cell.get('contradictory_evidence_count', 0)}。",
                    f"- 判断理由：{cell.get('research_rationale')}{ref}",
                    f"- 主要不确定性：{_public(cell.get('main_uncertainties'))}",
                    f"- 推荐下一步实验：{cell.get('recommended_next_experiment')}",
                    f"- 主要来源：{'; '.join(cell.get('key_sources') or []) or '尚无可追溯来源'}",
                    "",
                ]
            )
    lines.extend(
        [
            "## 6. 重点功能的候选成分比较",
            "",
            "| 功能 | 候选成分与潜力 |",
            "|---|---|",
        ]
    )
    for function in function_rows:
        comparisons = []
        for compound in top_names:
            cell = next(
                item for item in matrices.get(compound, [])
                if item.get("function_id") == function.get("function_id")
            )
            if cell.get("research_potential_level") in {
                "high_priority",
                "promising",
                "early_signal",
            }:
                comparisons.append(
                    f"{_compound_display(compound)}：{_public(cell.get('function_recommendation'))}"
                )
        if comparisons:
            lines.append(
                f"| {function.get('official_function_name')} | {'；'.join(comparisons)} |"
            )
    lines.extend(
        [
            "",
            "## 7. 证据层级、机制与研究一致性",
            "",
            "阳性结果用于提高研究潜力；无显著、阴性、不利和矛盾结果分别计数并降低一致性。提取物研究只作为单体方向的背景支持，单体研究也不能自动证明复杂提取物。",
            "",
            "### 关键实验数据",
            "",
            "| 来源 | 模型/人群 | 剂量 | 时间 | 主要结果 | 统计学 | 证据对象 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for datum in [
        row
        for row in key_data
        if re.search(
            r"[\u3400-\u9fff]",
            str(row.get("numeric_result") or "") + str(row.get("model_or_population") or ""),
        )
    ][:30]:
        source = (
            f"[{datum.get('source_title')}]({datum.get('source_url')})"
            if datum.get("source_url")
            else str(datum.get("source_title") or datum.get("evidence_id"))
        )
        lines.append(
            f"| {source}（{datum.get('data_access_level_zh')}） | "
            f"{_public(datum.get('model_or_population'))} | {_public(datum.get('dose_or_concentration'))} | "
            f"{_public(datum.get('duration'))} | {_public(datum.get('numeric_result'))} | "
            f"{_public(datum.get('statistical_result'))} | {_public(datum.get('evidence_object'))} |"
        )
    lines.extend(["", "### 逐项研究证据", ""])
    for study in studies:
        if study.get("domain") != "efficacy":
            continue
        conclusion = study.get("supported_conclusion_zh") or study.get("supports")
        if not re.search(r"[\u3400-\u9fff]", str(conclusion or "")):
            continue
        lines.append(
            f"- {_compound_display(study.get('compound_name'))}｜{_public(study.get('evidence_level'))}｜"
            f"结果方向：{_public(study.get('finding_direction'))}｜"
            f"{_public(conclusion)}｜{_inline_reference(study)}"
        )
    experiment_claims = [
        claim
        for claim in claims
        if claim.get("claim_type") == "recommended_experiment"
        and claim.get("claim_text_zh")
    ]
    lines.extend(
        [
            "",
            "## 8. 推荐的下一步实验",
            "",
            *[
                f"- {claim.get('claim_text_zh')}{_claim_suffix(claim)}"
                for claim in experiment_claims
            ],
            "",
            "## 9. 商业调研",
            "",
            "| 成分或原料 | 企业/产品 | 规格与纯度 | 价格 | 商业发现 | 截止日期 | 来源 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for item in commercial_findings:
        source = (
            f"[查看来源]({item.get('source_url')})"
            if item.get("source_url")
            else "未获得公开链接"
        )
        lines.append(
            f"| {_compound_display(item.get('compound_name'))} | "
            f"{_public(item.get('supplier_or_company'))} / {_public(item.get('product_name'))} | "
            f"{_public(item.get('specification'))}；{_public(item.get('purity'))} | "
            f"{_public(item.get('price')) or '未获得公开价格'} | {item.get('finding_zh')} | "
            f"{_public(item.get('as_of'))} | {source} |"
        )
    lines.extend(
        [
            "",
            "## 10. Q-Marker适用性分析",
            "",
            "| 排名 | 候选成分 | Q-Marker适用性分 | 当前解释 |",
            "|---:|---|---:|---|",
        ]
    )
    qmarker_rows = sorted(
        ranking, key=lambda row: -float(row.get("qmarker_suitability_score") or 0)
    )
    for index, row in enumerate(qmarker_rows, 1):
        lines.append(
            f"| {index} | {_compound_display(row.get('canonical_name'))} | "
            f"{float(row.get('qmarker_suitability_score') or 0):.2f} | "
            f"{_public_missing(row.get('missing_information') or [])} |"
        )
    lines.extend(
        [
            "",
            "## 11. 产品开发与法规附加评估",
            "",
            "| 排名 | 候选成分 | 产品开发准备度 | 产品阶段建议 |",
            "|---:|---|---:|---|",
        ]
    )
    product_rows = sorted(
        ranking,
        key=lambda row: -float(row.get("product_development_readiness_score") or 0),
    )
    for index, row in enumerate(product_rows, 1):
        lines.append(
            f"| {index} | {_compound_display(row.get('canonical_name'))} | "
            f"{float(row.get('product_development_readiness_score') or 0):.2f} | "
            f"{_public_missing(row.get('missing_information') or [])} |"
        )
    lines.extend(
        [
            "",
            f"- 当前产品路线评估：{_public(route.get('selected_route'))}；{_public(route.get('recommendation'))}。",
            f"- 当前规格状态：{_public(specification.get('status'))}。",
            f"- 当前成本测算条件：{_public(economics.get('estimate_status'))}。",
            "- 上述产品开发不足不会清零科研潜力，也不会改变最值得研究的功能方向排序。",
            "",
            "## 12. 证据来源与技术审计附录",
            "",
            "### 数据质量与证据边界",
            "",
            f"- 搜索日志数量：{audit.get('searches_logged', 0)}",
            f"- 纳入证据记录：{audit.get('project', {}).get('included_records', 0)}",
            f"- 可用证据记录：{audit.get('project', {}).get('usable_records', 0)}",
            f"- 证据域覆盖率：{float(audit.get('project', {}).get('coverage') or 0):.1%}",
            "",
            "### 候选排名与逐项判断",
            "",
            "候选排序已经重构为科研潜力、Q-Marker适用性和产品开发准备度三个独立榜单。",
            "",
            "![候选成分科研潜力排名](charts/candidate_ranking.svg)",
            "",
            "### 研究证据与主要参考来源",
            "",
            "主要研究结论均保留句后来源，并在下方列出可追溯记录。",
            "",
            "### 最终项目决定",
            "",
            "本报告的科研潜力判断独立于产品开发门控；产品路线结论仅见第11节附加评估。",
            "",
            "### 完整24项检索覆盖表",
            "",
            "| 成分 | 功能 | 潜力状态 | 检索状态 |",
            "|---|---|---|---|",
        ]
    )
    for compound, matrix in matrices.items():
        for cell in matrix:
            lines.append(
                f"| {_compound_display(compound)} | {cell.get('official_function_name')} | "
                f"{_public(cell.get('research_potential_level'))} | "
                f"{'完成相关性扫描' if cell.get('research_potential_level') != 'not_yet_researched' else '尚未完成技术审计'} |"
            )
    lines.extend(["", "### 来源记录", ""])
    for study in studies:
        lines.append(f"- {_inline_reference(study)}")
    return lines


def _add_docx_table(
    doc: Document,
    headers: list[str],
    rows: list[list[Any]],
    widths: list[int],
    *,
    font_size: float = 8.2,
) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, header in enumerate(headers):
        table.rows[0].cells[index].text = header
        for run in table.rows[0].cells[index].paragraphs[0].runs:
            _set_font(run, size=font_size, bold=True, color="17365D")
    header_properties = table.rows[0]._tr.get_or_add_trPr()
    repeat_header = OxmlElement("w:tblHeader")
    repeat_header.set(qn("w:val"), "true")
    header_properties.append(repeat_header)
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            cells[index].text = _public(value)
            for run in cells[index].paragraphs[0].runs:
                _set_font(run, size=font_size)
    _set_table_geometry(table, widths)


def _research_detailed_docx(project_path: Path, summary: dict[str, Any]) -> Path:
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    matrices = load_function_matrices(project_path)
    evidence_complete = _load_evidence_complete(project_path)
    key_data = evidence_complete["key_experimental_data"]
    commercial_findings = evidence_complete["commercial_research"]
    claims = evidence_complete["claims"]
    studies = _scoped_studies(project_path, load_appraised_evidence(project_path))
    route = summary.get("route") or {}
    specification = summary.get("specification") or {}
    economics = summary.get("economics") or {}
    plant = context["manifest"].get("plant") or {}
    doc = Document()
    _configure_document(doc)
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(5)
    _set_font(title.add_run("候选成分24项健康功能研究潜力报告"), size=23, bold=True, color="17324D")
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    _set_font(
        subtitle.add_run(str(context["manifest"].get("project_name") or "植物候选成分研究")),
        size=14,
        color="4B6075",
    )
    lead = doc.add_paragraph()
    _set_font(
        lead.add_run(
            "核心原则：研究潜力不等于功能宣称成立；不能宣称也不等于没有科研价值。"
        ),
        size=10.5,
        bold=True,
        color="805500",
    )

    doc.add_heading("1. 项目概览", level=1)
    _docx_labeled_paragraph(doc, "目标植物：", plant.get("name"))
    _docx_labeled_paragraph(doc, "使用部位：", plant.get("part"))
    _docx_labeled_paragraph(doc, "提取边界：", plant.get("extraction_method"))
    _docx_labeled_paragraph(doc, "候选成分数量：", len(ranking))

    doc.add_heading("2. 核心研究发现", level=1)
    for row in _featured_candidates(ranking):
        compound = str(row.get("canonical_name"))
        cells = _top_cells(matrices.get(compound, []))
        paragraph = doc.add_paragraph(style="List Bullet")
        _set_font(
            paragraph.add_run(
                f"{_compound_display(compound)}：当前排名第{row.get('rank')}，"
                f"{float(row.get('research_potential_score') or 0):.2f}/10，"
                f"{_public(row.get('research_recommendation'))}。"
            ),
            bold=True,
        )
        _set_font(
            paragraph.add_run(
                "重点方向：" + "；".join(
                    f"{cell.get('official_function_name')}（{_public(cell.get('function_recommendation'))}）"
                    for cell in cells
                )
                + _claim_reference(claims, compound, claim_type="candidate_ranking")
            )
        )

    doc.add_heading("3. 有证据的功能潜力总览", level=1)
    doc.add_paragraph("正文只展示已经形成研究信号的方向；全部24项状态见第12节技术附录。")
    featured = _featured_candidates(ranking)
    top_names = [str(row.get("canonical_name")) for row in featured]
    full_base = matrices.get(top_names[0], []) if top_names else []
    meaningful_ids = _meaningful_function_ids(matrices, top_names)
    base = [row for row in full_base if row.get("function_id") in meaningful_ids]
    matrix_rows = []
    for function in base:
        matrix_rows.append(
            [
                function.get("official_function_name"),
                *[
                    (
                        _public(cell.get("function_recommendation"))
                        if cell.get("research_potential_level")
                        in {"high_priority", "promising", "early_signal"}
                        else "—"
                    )
                    for name in top_names
                    for cell in [
                        next(
                            item for item in matrices.get(name, [])
                            if item.get("function_id") == function.get("function_id")
                        )
                    ]
                ],
            ]
        )
    if top_names:
        candidate_width = int(6860 / len(top_names))
        widths = [2500, *([candidate_width] * len(top_names))]
        widths[-1] += 9360 - sum(widths)
        _add_docx_table(
            doc,
            ["功能", *[_compound_display(item) for item in top_names]],
            matrix_rows,
            widths,
            font_size=7.3,
        )

    doc.add_heading("4. 候选成分科研潜力排名", level=1)
    rank_rows = []
    for row in ranking:
        top_direction = (row.get("top_research_directions") or [{}])[0]
        rank_rows.append(
            [
                row.get("rank"),
                _compound_display(row.get("canonical_name")),
                f"{float(row.get('research_potential_score') or 0):.2f}",
                top_direction.get("official_function_name", "当前无优先方向"),
                _public(row.get("highest_evidence_level")),
                _public(row.get("evidence_consistency")),
                _public(row.get("research_recommendation")),
            ]
        )
    _add_docx_table(
        doc,
        ["排名", "候选成分", "科研潜力分", "重点功能", "最高证据", "一致性", "建议"],
        rank_rows,
        [520, 1500, 900, 2300, 1100, 1450, 1590],
        font_size=7.6,
    )

    doc.add_heading("5. 每个重点成分的功能方向分析", level=1)
    for row in featured:
        compound = str(row.get("canonical_name"))
        doc.add_heading(_compound_display(compound), level=2)
        _docx_labeled_paragraph(
            doc,
            "总体判断：",
            f"{float(row.get('research_potential_score') or 0):.2f}/10；"
            f"{_public(row.get('research_recommendation'))}",
        )
        for cell in _top_cells(matrices.get(compound, [])):
            doc.add_heading(
                f"{cell.get('official_function_name')}｜{_public(cell.get('function_recommendation'))}",
                level=3,
            )
            _docx_labeled_paragraph(
                doc,
                "判断理由：",
                f"{cell.get('research_rationale')}"
                f"{_claim_reference(claims, compound, claim_type='function_priority', function_id=str(cell.get('function_id') or ''))}",
            )
            _docx_labeled_paragraph(
                doc,
                "证据对象：",
                f"单体直接支持{'有' if cell.get('compound_direct_support') else '无'}；"
                f"提取物背景支持{'有' if cell.get('extract_level_support') else '无'}；"
                f"机制支持{'有' if cell.get('mechanism_support') else '无'}",
            )
            _docx_labeled_paragraph(
                doc,
                "结果方向：",
                f"阳性 {cell.get('positive_evidence_count', 0)}；无显著 {cell.get('null_evidence_count', 0)}；"
                f"阴性或不利 {cell.get('negative_evidence_count', 0)}；矛盾 {cell.get('contradictory_evidence_count', 0)}",
            )
            _docx_labeled_paragraph(
                doc, "主要不确定性：", _public(cell.get("main_uncertainties"))
            )
            _docx_labeled_paragraph(
                doc, "推荐实验：", cell.get("recommended_next_experiment")
            )
            _docx_labeled_paragraph(
                doc, "主要来源：", "; ".join(cell.get("key_sources") or [])
            )

    doc.add_heading("6. 重点功能的候选成分比较", level=1)
    comparison_rows = []
    for function in base:
        comparisons = []
        for name in top_names:
            cell = next(
                item for item in matrices.get(name, [])
                if item.get("function_id") == function.get("function_id")
            )
            if cell.get("research_potential_level") in {
                "high_priority",
                "promising",
                "early_signal",
            }:
                comparisons.append(
                    f"{_compound_display(name)}：{_public(cell.get('function_recommendation'))}"
                )
        if comparisons:
            comparison_rows.append(
                [function.get("official_function_name"), "；".join(comparisons)]
            )
    if comparison_rows:
        _add_docx_table(
            doc,
            ["功能", "候选成分与潜力"],
            comparison_rows,
            [3000, 6360],
            font_size=8.5,
        )

    doc.add_heading("7. 证据层级、机制与研究一致性", level=1)
    doc.add_heading("关键实验数据", level=2)
    key_rows = [
        [
            datum.get("evidence_id"),
            datum.get("model_or_population"),
            datum.get("dose_or_concentration"),
            datum.get("duration"),
            datum.get("numeric_result"),
            datum.get("statistical_result"),
            datum.get("data_access_level_zh"),
        ]
        for datum in key_data
        if re.search(
            r"[\u3400-\u9fff]",
            str(datum.get("numeric_result") or "")
            + str(datum.get("model_or_population") or ""),
        )
    ]
    if key_rows:
        _add_docx_table(
            doc,
            ["来源编号", "模型/人群", "剂量", "时间", "主要结果", "统计学", "数据层级"],
            key_rows,
            [1000, 1600, 1250, 900, 2350, 1000, 1260],
            font_size=7.0,
        )
    doc.add_heading("研究证据与句后来源", level=2)
    doc.add_paragraph(
        "阳性结果提高研究潜力；无显著、阴性、不利和矛盾结果分别计数并降低一致性。"
        "提取物证据只能作为单体方向的背景支持，单体证据也不能自动证明复杂提取物。"
    )
    efficacy_rows = [
        [
            _compound_display(study.get("compound_name")),
            _public(study.get("evidence_level")),
            _public(study.get("finding_direction")),
            study.get("supported_conclusion_zh") or study.get("supports"),
            study.get("url"),
        ]
        for study in studies
        if study.get("domain") == "efficacy"
        and re.search(
            r"[\u3400-\u9fff]",
            str(study.get("supported_conclusion_zh") or ""),
        )
    ]
    if efficacy_rows:
        _add_docx_table(
            doc,
            ["证据对象", "层级", "结果方向", "可支持结论", "来源"],
            efficacy_rows,
            [1250, 1200, 950, 3160, 2800],
            font_size=7.5,
        )

    doc.add_heading("8. 推荐的下一步实验", level=1)
    experiment_claims = [
        claim
        for claim in claims
        if claim.get("claim_type") == "recommended_experiment"
        and claim.get("claim_text_zh")
    ]
    for claim in experiment_claims:
        urls = claim.get("source_urls") or []
        suffix = f" [{claim.get('claim_id')}] {urls[0]}" if urls else f" [{claim.get('claim_id')}]"
        doc.add_paragraph(
            f"{claim.get('claim_text_zh')}{suffix}", style="List Bullet"
        )

    doc.add_heading("9. 商业调研", level=1)
    commercial_rows = [
        [
            _compound_display(item.get("compound_name")),
            item.get("supplier_or_company"),
            f"{item.get('specification') or ''}；{item.get('purity') or ''}",
            item.get("price") or "未获得公开价格",
            item.get("finding_zh"),
            item.get("as_of"),
            item.get("source_url"),
        ]
        for item in commercial_findings
    ]
    if commercial_rows:
        _add_docx_table(
            doc,
            ["成分/原料", "企业或产品", "规格/纯度", "价格", "商业发现", "日期", "来源"],
            commercial_rows,
            [1100, 1300, 1100, 950, 2600, 850, 1460],
            font_size=6.8,
        )

    doc.add_heading("10. Q-Marker适用性分析", level=1)
    qmarker_rows = sorted(
        ranking, key=lambda row: -float(row.get("qmarker_suitability_score") or 0)
    )
    _add_docx_table(
        doc,
        ["排名", "候选成分", "适用性分", "当前主要缺口"],
        [
            [
                index,
                _compound_display(row.get("canonical_name")),
                f"{float(row.get('qmarker_suitability_score') or 0):.2f}",
                _public_missing(row.get("missing_information") or []),
            ]
            for index, row in enumerate(qmarker_rows, 1)
        ],
        [700, 1900, 1000, 5760],
        font_size=8,
    )

    doc.add_heading("11. 产品开发与法规附加评估", level=1)
    doc.add_heading("商业化路线门控", level=2)
    product_rows = sorted(
        ranking,
        key=lambda row: -float(row.get("product_development_readiness_score") or 0),
    )
    _add_docx_table(
        doc,
        ["排名", "候选成分", "准备度", "当前主要缺口"],
        [
            [
                index,
                _compound_display(row.get("canonical_name")),
                f"{float(row.get('product_development_readiness_score') or 0):.2f}",
                _public_missing(row.get("missing_information") or []),
            ]
            for index, row in enumerate(product_rows, 1)
        ],
        [700, 1900, 1000, 5760],
        font_size=8,
    )
    _docx_labeled_paragraph(
        doc, "当前产品路线评估：", f"{_public(route.get('selected_route'))}；{_public(route.get('recommendation'))}"
    )
    _docx_labeled_paragraph(doc, "当前规格状态：", _public(specification.get("status")))
    _docx_labeled_paragraph(doc, "当前成本测算条件：", _public(economics.get("estimate_status")))
    doc.add_paragraph(
        "产品开发信息不足不会清零科研潜力，也不会改变最值得研究的功能方向排序。"
    )

    doc.add_heading("12. 证据来源与技术审计附录", level=1)
    doc.add_heading("完整24项检索覆盖表", level=2)
    appendix_rows = [
        [
            _compound_display(compound),
            cell.get("official_function_name"),
            _public(cell.get("research_potential_level")),
            (
                "完成相关性扫描"
                if cell.get("research_potential_level") != "not_yet_researched"
                else "尚未完成技术审计"
            ),
        ]
        for compound, matrix in matrices.items()
        for cell in matrix
    ]
    _add_docx_table(
        doc,
        ["成分", "功能", "潜力状态", "检索状态"],
        appendix_rows,
        [1650, 3350, 1900, 2460],
        font_size=7.0,
    )
    doc.add_heading("可视化与交互审阅", level=2)
    doc.add_paragraph(
        "同目录的交互式HTML用于浏览核心发现、24项潜力矩阵、候选详情、推荐实验和三个独立榜单。"
    )
    for study in studies:
        doc.add_paragraph(
            f"{_public(study.get('citation') or study.get('study_id'))}："
            f"{_public(study.get('url'))}",
            style="List Bullet",
        )
    output = project_path / "outputs" / "final_project_report.docx"
    doc.save(output)
    return output


def generate_final_reports(project: str | Path, summary: dict[str, Any]) -> tuple[Path, ...]:
    project_path = Path(project).resolve()
    from .html_report import generate_interactive_html
    from .visualization import generate_static_visualizations

    generate_static_visualizations(project_path, summary)
    ranking = load_ranking(project_path)
    top = ranking[0] if ranking else {}
    route = summary.get("route") or {}
    judgement_path = project_path / "outputs" / "final_judgement.md"
    candidate_judgements = []
    for path in sorted((project_path / "outputs" / "compounds").glob("*/judgement.json")):
        try:
            candidate_judgements.append(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    if top:
        candidates = load_candidates(project_path)
        candidate = next(row for row in candidates if row["canonical_name"] == top["canonical_name"])
        keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        content = [row for row in load_content_evidence(project_path) if row["compound_key"] in keys]
        activity = activity_for_candidate(candidate, load_activity_evidence(project_path))
        commercial = _commercial_records(project_path, candidate["canonical_name"])
        studies = [row for row in load_appraised_evidence(project_path) if name_key(row.get("compound_name")) in keys]
        top_judgement = build_judgement(
            candidate,
            top,
            content,
            activity,
            commercial,
            studies,
            route=route,
            specification=summary.get("specification") or {},
            economics=summary.get("economics") or {},
        )
        if not any(item.get("compound_name") == top["canonical_name"] for item in candidate_judgements):
            candidate_judgements.append(top_judgement)
    final_judgement = build_project_judgement(
        ranking,
        candidate_judgements,
        route,
        summary.get("specification") or {},
        summary.get("economics") or {},
    )
    dump_json(project_path / "outputs" / "final_judgement.json", final_judgement)
    write_text(
        judgement_path,
        "\n".join([
            "# 项目级独立审判",
            "",
            f"- 综合第一候选：{markdown_value(final_judgement.get('top_candidate'))}",
            f"- 基于评分的项目建议：`{final_judgement['score_based_project_recommendation']}`",
            f"- 项目 red-team 建议：`{final_judgement['red_team_project_recommendation']}`",
            f"- 最终项目决定：`{final_judgement['final_project_decision']}`",
            f"- 推翻或限制原因：{markdown_value(final_judgement['override_reasons'])}",
            "",
            "## 可改变决策的优先实验",
            "",
            *[f"- {item}" for item in final_judgement["decision_changing_experiments"]],
            "",
            "## 暂停或终止条件",
            "",
            *[f"- {item}" for item in final_judgement["pause_or_stop_conditions"]],
            "",
            "## 单成分 red-team 汇总",
            "",
            *[
                f"- {item.get('compound_name')}: `{item.get('score_based_recommendation')}` → "
                f"`{item.get('red_team_recommendation')}`；原因 {markdown_value(item.get('override_reason'))}"
                for item in final_judgement["candidate_red_team_results"]
            ],
        ]),
    )
    summary = {**summary, "project_judgement": final_judgement}
    executive_path = project_path / "outputs" / "executive_summary.md"
    write_text(
        executive_path,
        "\n".join(_executive_summary_lines(project_path, summary)),
    )
    markdown_path = project_path / "outputs" / "final_project_report.md"
    write_text(
        markdown_path,
        "\n".join(_research_detailed_markdown(project_path, summary)),
    )
    docx_path = _research_detailed_docx(project_path, summary)
    html_path = generate_interactive_html(project_path, summary)
    return executive_path, markdown_path, docx_path, html_path
