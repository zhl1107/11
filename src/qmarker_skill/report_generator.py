from __future__ import annotations

import csv
import json
import os
import subprocess
import tempfile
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
from .risk_and_judgement import build_judgement, build_risk_register
from .scoring import SCORE_FIELDS, load_ranking
from .utils import QMarkerError, dump_json, json_default, markdown_value, slugify, write_csv, write_text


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


def _node_runtime() -> tuple[Path, Path]:
    node = Path(os.environ["QMARKER_NODE"]) if os.environ.get("QMARKER_NODE") else None
    modules = Path(os.environ["QMARKER_NODE_MODULES"]) if os.environ.get("QMARKER_NODE_MODULES") else None
    dependency_root = Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies"
    if node is None:
        candidates = [dependency_root / "node" / "bin" / "node.exe", dependency_root / "node" / "bin" / "node"]
        node = next((candidate for candidate in candidates if candidate.exists()), None)
    if modules is None:
        candidate = dependency_root / "node" / "node_modules"
        modules = candidate if candidate.exists() else None
    if node is None or modules is None:
        raise QMarkerError("XLSX 生成需要 Codex 工作区 Node 与 @oai/artifact-tool；请设置 QMARKER_NODE 和 QMARKER_NODE_MODULES。")
    return node, modules


def build_workbook(kind: str, payload: dict[str, Any], output: Path) -> None:
    node, modules = _node_runtime()
    script = Path(__file__).resolve().parents[2] / "scripts" / "build_workbooks.mjs"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, default=json_default)
        payload_path = Path(handle.name)
    env = os.environ.copy()
    env["QMARKER_NODE_MODULES"] = str(modules)
    try:
        completed = subprocess.run(
            [str(node), str(script), kind, str(payload_path), str(output)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=180,
        )
    finally:
        payload_path.unlink(missing_ok=True)
    if completed.returncode != 0:
        raise QMarkerError(f"XLSX 生成失败 ({kind}): {completed.stderr or completed.stdout}")
    if not output.exists() or output.stat().st_size < 1000:
        raise QMarkerError(f"XLSX 生成结果无效: {output}")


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
    activity = activity_for_candidate(candidate, load_activity_evidence(project_path))
    commercial = _commercial_records(project_path, compound_name)
    all_studies = load_appraised_evidence(project_path)
    deep_studies = [
        row for row in all_studies
        if name_key(row.get("compound_name")) == name_key(compound_name)
        or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
    ]
    risks = build_risk_register(candidate, score, content, activity, commercial)
    judgement = build_judgement(candidate, score, content, activity)
    directory = project_path / "outputs" / "compounds" / f"{int(score['rank']):03d}_{slugify(compound_name)}"
    directory.mkdir(parents=True, exist_ok=True)
    identity = {**candidate, "rank": score["rank"], "overall_score": score["overall_score"], "evidence_confidence": score["evidence_confidence"]}
    dump_json(directory / "identity.json", identity)
    write_csv(directory / "content_evidence.csv", content, CONTENT_FIELDS)
    write_csv(directory / "study_evidence.csv", deep_studies, [*STUDY_FIELDS, *APPRAISAL_FIELDS])
    write_csv(directory / "risk_register.csv", risks, ["category", "level", "rationale", "mitigation"])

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
        tech.append("- 信息不足：未提供含量证据。")
    tech.extend(["", "## 3. 科研调研", ""])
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
        f"`{judgement['final_recommendation']}`",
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


def generate_final_reports(project: str | Path, summary: dict[str, Any]) -> tuple[Path, Path]:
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
