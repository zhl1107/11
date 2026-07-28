from __future__ import annotations

import csv
import json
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
from .deep_research import APPRAISAL_FIELDS, STUDY_FIELDS, load_appraised_evidence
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
    _set_font(header.add_run("QMarker Research | Preliminary Project Report"), size=9, color="666666")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("Page ")
    _set_font(run, size=9, color="666666")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)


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
    markdown_path = project_path / "outputs" / "final_project_report.md"
    write_text(markdown_path, "\n".join(_detailed_markdown(project_path, summary)))
    docx_path = generate_detailed_docx(project_path, summary)
    html_path = generate_interactive_html(project_path, summary)
    return markdown_path, docx_path, html_path
