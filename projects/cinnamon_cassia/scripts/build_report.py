from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches, Pt

from qmarker_skill.report_generator import _configure_document, _set_font, _set_table_geometry


PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT / "outputs" / "final_project_report.docx"
CHARTS = PROJECT / "outputs" / "charts"


SOURCES = [
    ("S1", "ISO — Traditional Chinese medicine: Cinnamomum cassia bark", "https://www.iso.org/standard/90826.html"),
    ("S2", "Authentication and quantitative analysis on the chemical profile of cassia bark by HPLC", "https://doi.org/10.1021/jf048116s"),
    ("S3", "Chemical fingerprinting and quantification of Chinese Cinnamomi Cortex", "https://pmc.ncbi.nlm.nih.gov/articles/PMC6225467/"),
    ("S4", "Differential compositions of aqueous bark and twig extracts", "https://pmc.ncbi.nlm.nih.gov/articles/PMC10004064/"),
    ("S5", "Anti-inflammatory activity of cinnamon extracts—E-cinnamaldehyde and o-methoxy cinnamaldehyde", "https://pubmed.ncbi.nlm.nih.gov/25629927/"),
    ("S6", "Anti-inflammatory activities of C. cassia constituents in vitro and in vivo", "https://pubmed.ncbi.nlm.nih.gov/22536283/"),
    ("S7", "Cochrane review: Cinnamon for diabetes mellitus", "https://pubmed.ncbi.nlm.nih.gov/22972104/"),
    ("S8", "2024 randomized crossover trial in adults with prediabetes", "https://pubmed.ncbi.nlm.nih.gov/38290699/"),
    ("S9", "2003 cinnamon trial record with 2025 Expression of Concern", "https://pubmed.ncbi.nlm.nih.gov/14633804/"),
    ("S10", "BfR FAQ on coumarin in cinnamon and other foods", "https://www.bfr.bund.de/cm/349/faq-on-coumarin-in-cinnamon-and-other-foods.pdf"),
    ("S11", "SCCS fragrance allergen evidence: cinnamal", "https://ec.europa.eu/health/scientific_committees/opinions_layman/perfume-allergies/en/figtableboxes/table-7-1.htm"),
    ("S12", "SCCS established fragrance contact allergens of special concern", "https://ec.europa.eu/health/scientific_committees/opinions_layman/perfume-allergies/en/figtableboxes/table-13-5.htm"),
    ("S13", "NTP TR-514: trans-cinnamaldehyde toxicology and carcinogenesis studies", "https://ntp.niehs.nih.gov/publications/reports/tr/tr514"),
    ("S14", "允许保健食品声称的保健功能目录（2023年版）", "https://www.samr.gov.cn/cms_files/filemanager/1647978232/attach/20239/18ab87cb32744e16bb2cbd6953ae272d.pdf"),
    ("S15", "卫生部关于进一步规范保健食品原料管理的通知", "https://zwfw.nhc.gov.cn/kzx/zcfg/xspylsp_237/200202/t20020228_1316.html"),
    ("S16", "NMPA 2025 cosmetic ingredient inventory management update", "https://english.nmpa.gov.cn/2025-07/21/c_1118071.htm"),
    ("S17", "C. cassia bark essential-oil composition study", "https://pmc.ncbi.nlm.nih.gov/articles/PMC5432840/"),
    ("S18", "2026 Cinnamomum tissue/essential-oil study, PubMed 41853597", "https://pubmed.ncbi.nlm.nih.gov/41853597/"),
]


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def mark_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = tr_pr.find(qn("w:tblHeader"))
    if header is None:
        header = OxmlElement("w:tblHeader")
        tr_pr.append(header)
    header.set(qn("w:val"), "true")


def style_callout(paragraph, fill: str, border: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    borders = OxmlElement("w:pBdr")
    for edge in ("top", "left", "bottom", "right"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), "6")
        node.set(qn("w:color"), border)
        node.set(qn("w:space"), "4")
        borders.append(node)
    p_pr.append(borders)


def set_cell_text(cell, text: str, *, bold: bool = False, color: str | None = None, size: int = 9) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(str(text))
    if color is None:
        _set_font(run, size=size, bold=bold)
    else:
        _set_font(run, size=size, bold=bold, color=color)


def add_cited_paragraph(doc: Document, text: str, refs: tuple[str, ...] = (), *, style: str | None = None):
    paragraph = doc.add_paragraph(style=style)
    paragraph.paragraph_format.space_after = Pt(6)
    _set_font(paragraph.add_run(text), size=10.5)
    if refs:
        run = paragraph.add_run(" " + "".join(f"[{ref}]" for ref in refs))
        _set_font(run, size=9, bold=True, color="2E74B5")
    return paragraph


def add_bullet(doc: Document, text: str, refs: tuple[str, ...] = ()) -> None:
    add_cited_paragraph(doc, text, refs, style="List Bullet")


def add_figure(doc: Document, name: str, caption: str, alt_text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_together = True
    shape = paragraph.add_run().add_picture(str(CHARTS / name), width=Inches(6.35))
    shape._inline.docPr.set("descr", alt_text)
    shape._inline.docPr.set("title", caption)
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    _set_font(cap.add_run(caption), size=8.5, color="64717D")


def add_hyperlink(paragraph, text: str, url: str) -> None:
    rid = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rid)
    run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "2E74B5")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(color)
    r_pr.append(underline)
    run.append(r_pr)
    text_node = OxmlElement("w:t")
    text_node.text = text
    run.append(text_node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    heading = doc.add_heading(text, level=level)
    heading.paragraph_format.keep_with_next = True


def build() -> None:
    ranking = json.loads((PROJECT / "outputs" / "candidate_ranking.json").read_text(encoding="utf-8"))
    spec = json.loads((PROJECT / "outputs" / "standardized_extract_specification.json").read_text(encoding="utf-8"))

    doc = Document()
    _configure_document(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(16)
    title.paragraph_format.space_after = Pt(4)
    _set_font(title.add_run("肉桂质量标志物、科研证据与商业化初步调研"), size=21, bold=True, color="111827")
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(12)
    _set_font(subtitle.add_run("QMarker Research Skill v1｜Cinnamomum cassia 干燥树皮｜2026-07-21"), size=11, color="2E74B5")

    for label, value in (
        ("研究范围", "用户仅提供“肉桂”；暂按 C. cassia 干燥树皮，提取工艺与产品剂型未指定"),
        ("证据边界", "原药材、水提物、醇提物、挥发油与食品监测数据分层，不跨基质直接外推"),
        ("引用规则", "关键外部事实在结论句后标注 [S#]，完整来源和链接见报告末尾"),
        ("报告性质", "研究/预可行性筛选，不替代法规、安全、临床或工程定案"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        _set_font(p.add_run(f"{label}："), bold=True)
        _set_font(p.add_run(value))

    add_heading(doc, "1. 执行结论")
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(7)
    p.paragraph_format.right_indent = Pt(7)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    style_callout(p, "EAF2F8", "9EC5DF")
    _set_font(p.add_run("优先验证桂皮醛，把香豆素设为安全控制指标；整体产品维持研究储备，不直接进入保健食品或化妆品商业开发。"), size=11, bold=True, color="1F4D78")
    add_bullet(doc, "Top 1 桂皮醛：7.300/10，validate_then_proceed；同植物/部位含量和前临床活性证据最强。", ("S2", "S3", "S5", "S6"))
    add_bullet(doc, "Top 2 香豆素：6.110/10；更适合作为日暴露与安全限度指标，而不是功效卖点。", ("S10",))
    add_bullet(doc, "路线：research_reserve / collect_more_evidence；功能名称匹配不能替代安全和标准化证据。", ("S14",))
    add_bullet(doc, "1000 kg 经济模型：information_insufficient；关键工艺与价格参数缺失，未输出虚假精确值。")

    add_figure(doc, "01-candidate-score-profile.png", "图 1｜候选成分六维评分与综合排序",
               "8 个候选成分在植物证据、含量价值、科研价值、商业潜力、开发可行性和安全法规六个维度的热图，以及综合分和置信度。")

    add_heading(doc, "2. 研究范围与证据规则")
    add_cited_paragraph(doc, "ISO 标准页面将对象描述为 Cinnamomum cassia Presl. 的干燥树皮；正式规格立项仍需复核标准状态。", ("S1",))
    add_cited_paragraph(doc, "同一植物的树皮与桂枝水提物存在明显成分差异，因此桂枝证据不能直接替代肉桂皮。", ("S4",))
    add_bullet(doc, "当前项目实测 > 同植物同部位相近工艺 > 同植物其他工艺 > 其他部位 > 近缘植物。")
    add_bullet(doc, "相对峰面积不进入真实质量计算；原药材和挥发油含量不直接换算为目标提取物规格。")
    add_bullet(doc, "网络药理学、分子对接和数据库预测仅可作为低等级线索；本项目未用其抬高证据成熟度。")

    add_heading(doc, "3. 候选池与排序")
    add_cited_paragraph(doc, "42 批肉桂皮 UHPLC/化学计量研究使用多成分指纹；本项目据此及其他文献归并出 8 个优先候选。", ("S3",))
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    _set_table_geometry(table, [650, 2400, 900, 900, 1980, 2530])
    mark_header(table.rows[0])
    for idx, value in enumerate(("排名", "候选", "综合分", "置信度", "建议", "拟定角色")):
        set_cell_text(table.cell(0, idx), value, bold=True, color="FFFFFF", size=8.5)
        shade(table.cell(0, idx), "2E74B5")
    roles = ["主身份/候选功效", "安全控制", "真实性/稳定性", "研究型辅助", "多酚储备", "指纹/致敏", "指纹辅助", "暂缓"]
    for row, role in zip(ranking, roles):
        cells = table.add_row().cells
        values = (row["rank"], row["canonical_name"], f'{row["overall_score"]:.3f}', f'{row["evidence_confidence"]:.2f}', row["recommendation"], role)
        for idx, value in enumerate(values):
            set_cell_text(cells[idx], str(value), size=8.0)
            if int(row["rank"]) % 2 == 0:
                shade(cells[idx], "F3F6F8")

    add_figure(doc, "02-top-candidate-radar.png", "图 2｜桂皮醛、香豆素与候选中位数的能力轮廓",
               "雷达图比较桂皮醛、香豆素和 8 个候选中位数的六维评分，显示桂皮醛植物和含量证据强，香豆素安全法规短板突出。")

    add_heading(doc, "4. 含量证据与 QMarker 价值")
    add_heading(doc, "4.1 桂皮醛", level=2)
    add_cited_paragraph(doc, "44 样本 HPLC 研究报道 Cassia bark 桂皮醛 13.01–56.93 mg/g，去外皮 cortex 最高 93.83 mg/g；这些是原药材/分析样，不是标准化提取物规格。", ("S2",))
    add_cited_paragraph(doc, "独立分析提取研究给出约 34 mg 桂皮醛/g cinnamon，可作同部位交叉检查，但其溶剂体系与未来产品不等同。", ("S5",))
    add_cited_paragraph(doc, "树皮挥发油研究报告的桂皮醛组成从 42.37% 到 937 mg/g oil；该跨度只说明挥发油受材料与蒸馏工艺影响，不能外推到水提物或醇提物。", ("S17", "S18"))
    add_heading(doc, "4.2 香豆素", level=2)
    add_cited_paragraph(doc, "44 样本混合集合中的香豆素为 0.01–12.18 mg/g；因包含近缘物种，本项目已降级。", ("S2",))
    add_cited_paragraph(doc, "BfR 对 Cassia cinnamon 食品监测给出近似均值 3000 mg/kg、高值约 10000 mg/kg；这些数值仅用于风险筛查，不能替代目标供应链实测。", ("S10",))
    add_cited_paragraph(doc, "当前没有目标提取物三批绝对含量、提取率或标志物回收率，因此桂皮醛下限与香豆素上限均保持空值。")

    add_figure(doc, "03-content-evidence-ranges.png", "图 3｜按原药材、挥发油和食品监测分层的含量证据",
               "三个独立面板分别展示原药材桂皮醛、挥发油桂皮醛和 Cassia 类香豆素的文献区间，强调不能跨基质直接换算。")

    add_heading(doc, "5. 科研证据")
    add_heading(doc, "5.1 抗炎活性与机制", level=2)
    add_cited_paragraph(doc, "在活化巨噬细胞模型中，E-桂皮醛与 o-甲氧基肉桂醛是所测成分中较强的候选，研究观察到 NO、TNF-α 等读数下降；这是体外证据。", ("S5",))
    add_cited_paragraph(doc, "另一项细胞/小鼠研究报告桂皮醛影响 NO、TNF-α、PGE2、iNOS、COX-2 和 NF-κB 相关读数，并降低急性足肿胀模型的炎症指标；该结果不能直接推断人体疾病效果。", ("S6",))
    add_cited_paragraph(doc, "因此桂皮醛适合用于建立含量—体外活性—批间一致性的关联；2-甲氧基肉桂醛保留为协同/指纹候选，但仍缺人体和独立安全证据。", ("S5",))

    add_heading(doc, "5.2 血糖方向", level=2)
    add_cited_paragraph(doc, "2012 年 Cochrane 综述纳入 10 项试验、577 人，主要为 C. cassia；其结论是整体证据不足，HbA1c 等结局未显示明确优势，制剂与质量控制存在异质性。", ("S7",))
    add_cited_paragraph(doc, "2024 年 18 人随机交叉试验报告 4 g/day cinnamon 与连续血糖读数改善相关，但样本小，也不能证明桂皮醛或本项目未来提取物的因果作用。", ("S8",))
    add_cited_paragraph(doc, "2003 年常被引用的阳性试验在 PubMed 已关联 2025 年 Expression of Concern，因此本项目将其降级，不作为决定性支持。", ("S9",))

    add_heading(doc, "5.3 安全性", level=2)
    add_cited_paragraph(doc, "BfR 给出的香豆素耐受每日摄入量为 0.1 mg/kg 体重/天，并提示敏感个体可能发生肝损伤；成品限度必须由目标人群、日服量和其他膳食暴露反推。", ("S10",))
    add_cited_paragraph(doc, "SCCS 资料把 cinnamal、cinnamyl alcohol 和 coumarin 列为已确认的人体香料接触致敏物；外用路线必须做暴露、致敏和标签评估。", ("S11", "S12"))
    add_cited_paragraph(doc, "NTP 两年饲喂研究在所用条件下未发现 trans-cinnamaldehyde 的致癌活性，但单成分动物研究不能替代目标提取物的整体安全评价。", ("S13",))

    add_figure(doc, "04-evidence-maturity.png", "图 4｜候选成分证据成熟度矩阵",
               "气泡矩阵按含量、细胞、动物、人体和官方安全证据计数，证据集中于桂皮醛；人体条目针对肉桂制剂而非单成分因果。")

    add_heading(doc, "6. 商业化路线")
    add_heading(doc, "6.1 保健食品", level=2)
    add_cited_paragraph(doc, "中国 2023 年目录包含“有助于维持血糖健康水平”和“有助于抗氧化”，历史卫生文件列有肉桂；这只是法规入口，不代表特定提取物、剂量和声称已获准。", ("S14", "S15"))
    add_cited_paragraph(doc, "当前不建议直接推进：人体制剂异质、目标日剂量和香豆素限度未定义、无三批一致性/稳定性，也无经过核验的客户和价格数据。", ("S7", "S8", "S10"))
    add_heading(doc, "6.2 化妆品", level=2)
    add_cited_paragraph(doc, "抗氧化/舒缓可作为研究方向，但桂皮醛、肉桂醇和香豆素的接触致敏属性使外用安全门控未通过。", ("S11", "S12"))
    add_cited_paragraph(doc, "NMPA 在 2025 年把已使用化妆品原料目录改为动态管理；本项目未核对具体 INCI 条目和使用目的，因此不能给出备案可行性结论。", ("S16",))

    add_figure(doc, "05-product-route-gates.png", "图 5｜保健食品与化妆品路线门控",
               "两条产品路线的通过和缺口矩阵；保健食品缺安全和商业验证，化妆品缺外用安全和商业验证。")

    add_heading(doc, "7. 标准化提取物研究规格")
    marker_table = doc.add_table(rows=1, cols=4)
    marker_table.style = "Table Grid"
    _set_table_geometry(marker_table, [2100, 2400, 2100, 2760])
    mark_header(marker_table.rows[0])
    for idx, value in enumerate(("标志物", "角色", "建议方法", "规格状态")):
        set_cell_text(marker_table.cell(0, idx), value, bold=True, color="FFFFFF", size=8.5)
        shade(marker_table.cell(0, idx), "2E74B5")
    role_zh = {
        "primary_identity_and_candidate_efficacy_marker": "主身份/候选功效",
        "safety_control_marker": "安全控制",
        "supporting_identity_and_degradation_marker": "真实性/降解辅助",
        "supporting_identity_and_allergen_marker": "指纹/致敏辅助",
    }
    for marker in spec["markers"]:
        cells = marker_table.add_row().cells
        values = (marker["compound_name"], role_zh[marker["role"]], marker["analytical_method"], "待方法学、三批与回收率")
        for idx, value in enumerate(values):
            set_cell_text(cells[idx], str(value), size=8.0)
    add_cited_paragraph(doc, "多成分指纹用于补充单指标的真实性、部位和批间一致性判断；这一设计与 42 批肉桂皮化学计量研究的证据方向一致。", ("S3",))
    add_cited_paragraph(doc, "基础质控还应覆盖植物鉴别、水分/灰分、农残、重金属、微生物、黄曲霉毒素、残留溶剂和稳定性；具体限度需依据最终剂型、工艺和适用法规确定。")

    add_heading(doc, "8. 优先实验与 90 天决策计划")
    add_cited_paragraph(doc, "用完成物种/部位鉴别的同一批树皮，对水提和醇提两个候选工艺各制备至少三份独立样品；同步测定桂皮醛、香豆素、肉桂酸、肉桂醇、2-甲氧基肉桂醛和全指纹，并记录各级收率、标志物回收率和稳定性。")
    add_cited_paragraph(doc, "若走血糖路线，应优先设计标准化制剂的人体试验与香豆素日暴露安全监测，而不是继续堆叠网络药理学或分子对接结果。", ("S7", "S8", "S10"))
    add_figure(doc, "06-validation-roadmap.png", "图 6｜建议的 90 天验证路线与暂停触发",
               "从身份与供应链、两工艺三批小试、方法规格、安全稳定性到路线经济闸门的五阶段路线图。")

    add_heading(doc, "9. 风险登记与审判性建议")
    risk_table = doc.add_table(rows=1, cols=4)
    risk_table.style = "Table Grid"
    _set_table_geometry(risk_table, [1500, 1000, 3300, 3560])
    mark_header(risk_table.rows[0])
    for idx, value in enumerate(("风险", "等级", "触发原因", "优先缓解")):
        set_cell_text(risk_table.cell(0, idx), value, bold=True, color="FFFFFF", size=8.5)
        shade(risk_table.cell(0, idx), "2E74B5")
    risks = [
        ("身份", "高", "物种/部位可能混淆", "组合鉴别与供应商锁定"),
        ("含量", "高", "文献矩阵不等于目标提取物", "两工艺三批实测与质量守恒"),
        ("科学", "高", "人体证据针对异质肉桂制剂", "定型样品做声称对应验证"),
        ("安全", "高", "香豆素肝风险与香料致敏", "日暴露、成品限度、致敏评估"),
        ("工艺", "中高", "桂皮醛挥发/氧化，回收未知", "密闭低温、回收率与稳定性"),
        ("法规", "高", "功能匹配不等于准入", "定型后做中国法规专项核查"),
        ("市场", "高", "无真实客户/价格/竞品核验", "访谈、询价与可比竞品送检"),
        ("供应", "中高", "产地、物种、批次差异", "双供应商与进厂指纹"),
    ]
    for i, values in enumerate(risks):
        cells = risk_table.add_row().cells
        for idx, value in enumerate(values):
            set_cell_text(cells[idx], value, size=8.0)
            if i % 2:
                shade(cells[idx], "F3F6F8")
    add_bullet(doc, "最有力的支持：桂皮醛有多批绝对含量、指纹以及独立细胞和动物活性证据。", ("S2", "S3", "S5", "S6"))
    add_bullet(doc, "最脆弱的假设：不同物种、部位、粉末、提取物和挥发油的结果可以代表未来标准化提取物。", ("S4", "S7", "S8"))
    add_bullet(doc, "最可能过度解释：把肉桂制剂可能影响血糖写成桂皮醛已被临床证实降糖。", ("S7", "S8"))
    add_bullet(doc, "暂停条件：身份不稳、桂皮醛/指纹批间失控、香豆素日暴露不可控、不可接受安全信号或定型提取物验证无效。")
    add_bullet(doc, "最终建议：桂皮醛 QMarker 候选 validate_then_proceed；整体产品 collect_more_evidence。")

    add_heading(doc, "10. 1000 kg 经济模型状态")
    add_cited_paragraph(doc, "状态为 information_insufficient。缺少原料采购价、拟定工艺、粗提/浓缩干燥/总收率、标志物回收率、目标规格、批容量、人工、溶剂、能源、检测、包装和环保费用，因此不计算原料量、批次数或单位成本。")
    add_cited_paragraph(doc, "进入预可行性估算的最低数据包：3 批原料含量、2 套工艺小试收率、桂皮醛与香豆素回收率、目标规格、主设备有效容积/周期，以及同地区带日期的价格参数。")

    add_heading(doc, "11. 主要来源")
    for source_id, title_text, url in SOURCES:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(3)
        _set_font(paragraph.add_run(f"[{source_id}] {title_text} — "), size=8.5, bold=True)
        add_hyperlink(paragraph, "打开来源", url)

    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(7)
    p.paragraph_format.right_indent = Pt(7)
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(6)
    style_callout(p, "FFF4E5", "E5B866")
    _set_font(p.add_run("审阅提示："), size=9, bold=True, color="9A5A12")
    _set_font(p.add_run("[S#] 只表示该句的主要依据，不支持跨物种、跨部位、跨工艺或跨剂型外推。法规和市场信息在正式立项时须按届时有效版本复核。"), size=9)

    doc.core_properties.title = "肉桂质量标志物、科研证据与商业化初步调研"
    doc.core_properties.subject = "QMarker Research Skill v1 cinnamon research report"
    doc.core_properties.author = "QMarker Research Skill v1"
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
