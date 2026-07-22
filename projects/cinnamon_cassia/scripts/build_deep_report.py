from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
OUTPUTS = PROJECT / "outputs"
CHARTS = OUTPUTS / "charts"
MARKDOWN = OUTPUTS / "cinnamon_deep_research_report.md"
DOCX = OUTPUTS / "cinnamon_deep_research_report.docx"


def link(label: str, url: str) -> str:
    return f"[{label}]({url})"


def load_data() -> tuple[list[dict], list[dict], dict]:
    ranking = json.loads((OUTPUTS / "candidate_ranking.json").read_text(encoding="utf-8"))
    with (OUTPUTS / "study_evidence.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        studies = list(csv.DictReader(handle))
    coverage = json.loads((OUTPUTS / "evidence_coverage.json").read_text(encoding="utf-8"))
    return ranking, studies, coverage


def build_markdown(ranking: list[dict], studies: list[dict], coverage: dict) -> str:
    rank_rows = []
    roles = {
        "Cinnamaldehyde": "原料身份/挥发性工艺标志；候选抗炎关联",
        "Coumarin": "口服安全与日暴露控制",
        "Type-A procyanidin oligomers": "水溶性多酚路线的候选功效组分标志",
        "Cinnamic acid": "氧化/稳定性与身份辅助",
        "2-Methoxycinnamaldehyde": "指纹与前临床辅助",
        "Epicatechin": "多酚指纹辅助",
        "Cinnamyl alcohol": "身份/致敏相关辅助",
        "Protocatechualdehyde": "指纹辅助",
        "2-Methoxycinnamic acid": "低优先级指纹候选",
    }
    for row in ranking:
        rank_rows.append(
            f"| {row['rank']} | {row['canonical_name']} | {row['overall_score']:.3f} | "
            f"{row['evidence_confidence']:.2f} | {row['recommendation']} | {roles.get(row['canonical_name'], '待定义')} |"
        )

    he = link("He 等，44 样本 HPLC 研究", "https://scholars.hkbu.edu.hk/en/publications/authentication-and-quantitative-analysis-on-the-chemical-profile--3/")
    ma = link("Ma 等，42 批 UHPLC/化学计量研究", "https://pmc.ncbi.nlm.nih.gov/articles/PMC6225467/")
    drying = link("Li 等，14 种干燥方法研究", "https://pmc.ncbi.nlm.nih.gov/articles/PMC11305288/")
    cochrane = link("Cochrane 2012 系统综述", "https://pubmed.ncbi.nlm.nih.gov/22972104/")
    meta = link("2024 年 28 项 RCT Meta 分析", "https://pubmed.ncbi.nlm.nih.gov/38917435/")
    zelicha = link("Zelicha 2024 随机交叉试验", "https://pubmed.ncbi.nlm.nih.gov/38290699/")
    rachid = link("Rachid 2022 急性随机试验", "https://pubmed.ncbi.nlm.nih.gov/35458138/")
    crawford = link("Crawford 2013 C. cassia 小样本试验", "https://pubmed.ncbi.nlm.nih.gov/23882151/")
    anderson = link("Anderson 2004 A 型原花青素低聚体研究", "https://pubmed.ncbi.nlm.nih.gov/14709014/")
    inflammation = link("Gunawardena 2015 体外研究", "https://pubmed.ncbi.nlm.nih.gov/25629927/")
    liao = link("Liao 2012 细胞/动物研究", "https://pubmed.ncbi.nlm.nih.gov/22536283/")
    adme = link("2025 桂皮醛体外 ADME/相互作用研究", "https://pubmed.ncbi.nlm.nih.gov/39845339/")
    bfr = link("BfR 香豆素风险评估 FAQ", "https://www.bfr.bund.de/cm/349/faq-on-coumarin-in-cinnamon-and-other-foods.pdf")
    sccs = link("SCCS 香料接触致敏物意见", "https://ec.europa.eu/health/scientific_committees/opinions_layman/perfume-allergies/en/figtableboxes/table-13-5.htm")
    ntp = link("NTP TR-514", "https://ntp.niehs.nih.gov/publications/reports/tr/tr514")
    health = link("中国 2023 年保健功能目录及配套文件", "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/tssps/art/2023/art_491d5c9de75e425c8cd0203027af1d93.html")
    food = link("国家卫健委药食同源名单", "https://www.nhc.gov.cn/wjw/gfxwj/200203/5e9768a72af64db89acb45fe30a810af.shtml")
    cosmetic = link("NMPA 2025 年已使用化妆品原料目录管理公告", "https://english.nmpa.gov.cn/2025-07/21/c_1118071.htm")
    pat_water = link("US8304000B2 水提工艺", "https://patents.google.com/patent/US8304000B2/en")
    pat_poly = link("US9861610B2 多酚/原花青素工艺", "https://patents.google.com/patent/US9861610B2/en")
    procynci = link("procynCi 厂商页面", "https://www.akay-group.com/procynci-usa-patented-cinnamon-extract-supplement-improved-efficacy")
    cinsulin = link("CinSulin 零售产品页面", "https://alchepharma.com/products/cinnamon-ft-cinnulin-pf")
    withdrawn = link("NCT02942056 撤回记录", "https://clinicaltrials.gov/study/NCT02942056")

    text = f"""# 肉桂（Cinnamomum cassia）QMarker 深度调研与标准化提取物决策报告

> 版本：v2 深度调研重做；检索截止 2026-07-21。对象暂定为 `Cinnamomum cassia Presl.` 干燥树皮。原药材、粉末、水提物、醇提物、挥发油、孤立成分和成品严格分层，不做跨基质直接换算。

## 1. 执行结论：原结论需要实质性修正

**桂皮醛仍是当前单成分排序第一，但它更适合作为肉桂树皮的身份、挥发性工艺和批间一致性标志，不足以被称为“血糖功效主标志物”。** 44 个树皮/近缘物种样本和 42 批中国肉桂皮分析都支持桂皮醛与多峰指纹的质量控制价值；人体血糖证据研究的却是成分和物种不一致的整肉桂制剂，不能把效果归因到桂皮醛。{he} {ma} {cochrane} {meta}

**若目标是中国保健食品“有助于维持血糖健康水平”，更合理的研发对象是低香豆素的水溶性多酚提取物。** A 型原花青素低聚体有结构鉴定和体外胰岛素样活性线索，并已形成水提、去挥发油/降香豆素的专利与商业标杆；但当前仍缺同一 `C. cassia` 定型提取物的标志物暴露-人体效应因果证据。{anderson} {pat_water} {pat_poly}

**因此推荐采用双层标志物体系，而不是“桂皮醛越高越好”。** 功效候选层为方法学定义的总多酚 + A 型原花青素低聚体谱；身份/工艺层为桂皮醛 + 肉桂酸 + 肉桂醇 + 2-甲氧基肉桂醛 + 全指纹；安全层以香豆素日暴露反推成品上限。推荐仍为 `collect_more_evidence`，但已经形成可进入小试验证的清晰产品假设。

**化妆品路线不是当前优先路线。** 桂皮醛、肉桂醇和香豆素具有接触致敏风险，且本项目尚未核对最终 INCI/工艺在中国动态原料目录中的精确条目与历史使用量；“抗氧化/舒缓”前临床线索不足以抵消外用安全和配方暴露问题。{sccs} {cosmetic}

**1000 kg 只能给出收率量级，不能给出可信成本。** 一个水提专利实施例由 1,200 kg 肉桂皮得到约 50–120 kg 干粉；机械复算得到 1000 kg 干粉约需 10,000–24,000 kg 原料、8–20 个 1,200 kg 参照批，三次投水毛量约 180,000–432,000 L。该结果是申请人实施例的敏感性边界，不是本项目实测、报价或可承诺产能。{pat_water}

![深度调研证据覆盖](charts/07-deep-evidence-coverage.png)

## 2. 这次“深度调研”到底增加了什么

本次建立了 10 条可复核检索记录和 {coverage['project']['included_records']} 条逐研究/文件证据记录，覆盖身份质量、含量工艺、功效、安全、法规、商业和专利 7 个域；其中原始研究 {coverage['project']['primary_records']} 条，直接证据 {coverage['project']['direct_records']} 条。自动审计平均质量分为 {coverage['project']['mean_quality']:.3f}，偏低的主要原因是人体制剂异质性、若干来源仅能获取摘要，以及商业/专利材料本身属于低支持等级，而不是把这些材料错误升级为高质量证据。

每条研究均记录物种、部位、基质、设计、样本量、剂量/暴露、持续时间、对照、终点、结果、统计信息、可支持的窄结论、直接性、偏倚风险、全文状态、局限和适用边界。详细台账见 `outputs/study_evidence.csv`，检索式见 `outputs/search_log.csv`。

## 3. 植物身份、含量与 QMarker 基础

### 3.1 为什么不能只测桂皮醛

He 等收集 44 个田间和市场样本（包括 7 个近缘 `Cinnamomum` 物种），测定桂皮醛、肉桂酸、肉桂醇和香豆素并建立五峰指纹；`C. cassia` 树皮桂皮醛为 13.01–56.93 mg/g，去外皮 cortex 最高 93.83 mg/g，而多个掺伪物种低于 2 mg/g。该结果证明桂皮醛有身份价值，也同时证明 `C. loureirii` 等可能出现相似桂皮醛水平，所以单峰不足以排除物种混淆。{he}

Ma 等对 42 批产区/市场肉桂皮建立 12 峰指纹，鉴定 7 峰并定量 11 个分析物，方法偏差报告低于 5%；研究用化学计量学展示产地/来源差异。它支持“多成分指纹 + 定量组分”的质量策略，不支持把任一分析物等同于临床功效。{ma}

### 3.2 干燥已经足以改变标志物

2024 年研究比较日晒、阴干、9 个烘温、微波和冻干共 14 种条件；四个 QMarker 总量为 11.19–30.23 mg/g，45°C 烘干的桂皮醛为 25.73 mg/g、总 QMarker 为 30.23 mg/g。阴干样香豆素最高 0.06 mg/g，45°C 烘干为 0.05 mg/g。该研究只有窄来源材料且 AHP 权重带主观性，但足以把原料干燥列为关键工艺参数。{drying}

### 3.3 当前排序

| 排名 | 候选 | 综合分 | 置信度 | 建议 | 研发角色 |
|---:|---|---:|---:|---|---|
{chr(10).join(rank_rows)}

桂皮醛与香豆素的高排名主要来自“容易测、在树皮中有直接证据、与身份/风险强相关”，不表示它们是最有临床价值的两个功效成分。A 型原花青素低聚体虽然只排第三，却更贴合低香豆素水提产品的功能假设；其短板是组分定义、跨方法可比性和人体因果证据，而不是商业概念缺失。

![候选评分与排序](charts/01-candidate-score-profile.png)

## 4. 科研证据：血糖方向必须呈现矛盾，而不是只挑阳性

### 4.1 人体证据总览

| 研究 | 设计/样本 | 制剂与暴露 | 主要结果 | 审判性局限 |
|---|---|---|---|---|
| Cochrane 2012 | 10 项 RCT，577 人 | 多数为 `C. cassia`，平均 2 g/day，4–16 周 | 空腹血糖结论不确定；HbA1c、胰岛素、餐后血糖无明确优势 | 试验普遍高/不清楚偏倚，制剂化学异质 {cochrane} |
| 2024 Meta | 28 项 RCT，3054 人 | 物种、粉末/胶囊/提取物和剂量混合 | FBG WMD -15.26 mg/dL（95%CI -22.23~-8.30），但 I²=88%；HbA1c WMD -0.56，I²=94% | 高异质性使结果不能转移到一个定型产品 {meta} |
| Zelicha 2024 | 双盲随机交叉，18 人 | 4 g/day 整肉桂，两个 4 周期 | 24 h 连续血糖和峰值出现改善信号 | 样本小、周期短、物种/标志物暴露未在本项目中锁定 {zelicha} |
| Rachid 2022 | 随机急性试验，36 人 | `C. burmannii` 水提，6 g/100 mL，一次 | iAUC、最大血糖和变化均无显著差异 | 另一物种且只观察 120 min，但证明工艺/物种可能改变结果 {rachid} |
| Crawford 2013 | 小样本对照，18 人 | `C. cassia` 1000 mg/day，9 周 | 报告血糖约下降 30 mg/dL | 设计细节不足、样本极小、摘要报告异常强 p 值，偏倚风险高 {crawford} |

综合判断不是“肉桂无效”，也不是“肉桂已证实降糖”，而是：**存在需要用标准化定型制剂复验的人体信号，现有汇总不能回答哪个物种、哪种提取工艺、哪组标志物和哪一剂量最有效。** 这会直接影响 QMarker 选择：若开发水提多酚产品，人体试验必须测定 A 型原花青素谱、总多酚、桂皮醛和香豆素暴露，才能建立效应归因。

![人体证据矛盾](charts/08-clinical-evidence-contradiction.png)

### 4.2 A 型原花青素低聚体：比桂皮醛更贴近水提血糖产品，但证据仍停在机制/产品化之间

Anderson 等从水溶性肉桂部分分离出两个三聚体和一个四聚体，NMR/MS 支持由儿茶素/表儿茶素构成的双连接 A 型原花青素；在体外系统中，胰岛素依赖性葡萄糖代谢约提高 20 倍。该研究没有建立临床剂量、人体生物利用度或 `C. cassia` 定型提取物因果，因此适合作为活性关联组分和方法开发依据，不适合作为人体功效证明。{anderson}

美国专利提出去香豆素并富集多酚/原花青素的水溶性粉末；厂商 `procynCi` 声称多酚 >40%、原花青素 >6%、香豆素 NMT 250 ppm，零售 `CinSulin` 页面则标示 `C. burmannii` 水提物 500 mg、A 型聚合物 2%。这些资料证明市场上存在“多酚/原花青素标准化”范式，但均不能替代 COA、方法对照、独立检测、销售与价格核验。{pat_poly} {procynci} {cinsulin}

### 4.3 桂皮醛：前临床活性明确，人体归因与暴露仍缺口大

体外比较研究把 E-桂皮醛和 2-甲氧基肉桂醛识别为较强的巨噬细胞抗炎候选；另一研究在 RAW264.7 细胞和角叉菜胶小鼠足肿胀模型观察到 NO、TNF-α、PGE2、iNOS、COX-2、NF-κB 相关读数和急性炎症指标变化。两者支持体外效价/批间一致性测定，不支持人体抗炎声称。{inflammation} {liao}

2025 年体外研究显示桂皮醛在人肝微粒体/S9 中快速氧化为肉桂酸，并观察到 CYP2C9/CYP1A2 抑制及 PXR/AhR 相关信号；这些是需要人体验证的相互作用线索，而不是已证实的临床相互作用。{adme}

## 5. 安全性：香豆素和致敏性决定产品边界

### 5.1 香豆素不能用一个固定 ppm 脱离剂量讨论

BfR 使用的香豆素耐受每日摄入量为 0.1 mg/kg 体重/day，并提示敏感个体可能发生肝损伤。成品限度必须使用以下关系反推：`成品香豆素上限 (mg/kg) = 分配给该产品的允许香豆素 (mg/day) ÷ 每日产品摄入量 (kg/day)`；分配量还要扣除背景膳食暴露。{bfr}

因此本报告不直接采用专利中的 0.29% 或厂商声称的 250 ppm 作为项目规格：前者是特定申请人工艺实施例，后者是未经本项目独立核验的商业规格。正确顺序是先确定目标人群、每日提取物剂量和背景暴露分配，再用至少三批目标产品验证限度和检测方法。

### 5.2 口服与外用的风险重点不同

NTP 两年大鼠/小鼠饲料研究在试验条件下没有发现 trans-桂皮醛致癌活性，但孤立成分动物研究不能替代复杂提取物的系统安全评价。{ntp}

SCCS 资料把 cinnamal、cinnamyl alcohol 和 coumarin 列为已建立的人体香料接触致敏物；因此高桂皮醛挥发油或外用提取物必须按成品暴露、致敏人群、标签和配方整体进行评估。{sccs}

## 6. 中国产品路线

### 6.1 保健食品：有功能入口，但更可能需要注册型证据链

中国 2023 年目录包含“有助于维持血糖健康水平”，且配套评价方法给出检验框架；药食同源名单包含“肉桂”。这两点只提供路线入口，不能自动覆盖任意浓缩提取物、剂量、功效声称或备案路径。{health} {food}

建议路线为：`低香豆素水溶性肉桂多酚提取物 → 三批成分/回收率/稳定性 → 安全与日暴露 → 目标功能评价 → 人体定型制剂验证 → 注册/产品决策`。当前不建议用“桂皮醛含量高”作为血糖产品的核心卖点。

### 6.2 化妆品：科研储备，不作为第一商业化路线

抗氧化/舒缓方向只有前临床合理性，且外用致敏门槛突出；NMPA 已改为动态管理已使用原料目录，本项目尚未核对精确 INCI、工艺和最高历史使用量。现阶段结论为 `research_reserve`，不是“可以备案”。{cosmetic} {sccs}

## 7. 商业、竞品与专利：能确认什么，不能确认什么

| 类型 | 可核查事实 | 能支持 | 不能支持 |
|---|---|---|---|
| procynCi 厂商页 | 声称 Cassia、香豆素 NMT 250 ppm、多酚 >40%、原花青素 >6% | 竞品定位和索要 COA/方法的问题清单 | 独立质量、真实销量、市场份额、疗效 {procynci} |
| CinSulin 零售页 | 标示 `C. burmannii`、500 mg、水提、A 型聚合物 2% | 替代品规格/剂型参照 | `C. cassia` 可直接复制、价格可比性 {cinsulin} |
| US8304000B2 | 1,200 kg 水提、冷却去油、可选管式离心、喷雾干燥实施例 | 大规模工艺先例和收率边界 | 独立重现、当前 FTO、项目成本/质量 {pat_water} |
| US9861610B2 | 多酚/原花青素富集并降低香豆素的组合物/工艺 | 竞争性标志物架构与专利检索起点 | 临床效力、现行法律意见、无侵权结论 {pat_poly} |
| NCT02942056 | C. cassia 试验因资金或无法获得标准化片剂而撤回 | 标准化制造是真实开发风险 | 疗效阴性或阳性结论 {withdrawn} |

未获得可核验的中国 B2B 成交价格、三家可比供应商 COA、统一规格报价、市场规模或客户访谈，因此不报告市场规模、销售预测或原料/成品价格。下一轮商业调研应先固定规格，再询价；否则不同物种、提取倍数、总多酚方法和香豆素限度造成的报价不可比。

## 8. 推荐的标准化提取物研究规格

**拟开发对象：低香豆素水溶性肉桂多酚标准化提取物。** 当前所有数值下限/上限保持“待方法学和三批小试确定”，避免把专利或竞品规格写成自己的规格。

| 层级 | 项目 | 当前建议 | 定案条件 |
|---|---|---|---|
| 功效候选 | A 型原花青素低聚体谱 | LC-MS/标准品或经桥接的 HPLC 方法；至少报告三聚体/四聚体与总量定义 | 方法专属性、回收率、精密度、跨批分布和活性相关 |
| 功效候选 | 总多酚 | 采用明确方法并标明当量；不能只写“多酚 xx%” | 与色谱组分正交验证，排除方法间不可比 |
| 身份/工艺 | 桂皮醛 | HPLC-DAD 定量；血糖水提路线用于身份和去挥发油程度，不以越高越好 | 原料-中间体-成品回收和稳定性 |
| 安全 | 香豆素 | HPLC-DAD/LC-MS；按日剂量和背景暴露反推上限 | 目标人群、日服量、安全分配及三批检测 |
| 稳定性 | 肉桂酸、肉桂醇、2-甲氧基肉桂醛 | 定量/半定量 + 比值趋势 | 降解强制试验和货架期趋势 |
| 真实性 | 12 峰附近的多峰指纹 | 与合格 `C. cassia` 树皮和掺伪参照比较 | 多产地、多供应商、方法转移验证 |

基础质量控制还应包含植物学/必要时 DNA 鉴别、水分、总灰分/酸不溶性灰分、微生物、农残、重金属、黄曲霉毒素、残留溶剂（若适用）、堆密度/流动性、溶解性、包材相容性和稳定性。具体限度需依最终法规、剂型和工艺制定。

## 9. 1000 kg 生产预可行性

### 9.1 可复算的专利工艺边界

US8304000B2 的实施例以 1,200 kg `C. cassia` 树皮分装 4 个各装 300 kg 原料的罐，依次按 8:1、6:1、4:1 投水并各煮沸 1 h；过滤、静置、60–80°C 真空浓缩 24 h 得 600 L 浓缩液，0–5°C 静置 16–24 h 去除 20–60 L 油层，可选 16,000 rpm 管式离心，最后喷雾干燥。披露干粉为不离心 100–120 kg、离心 50–110 kg。{pat_water}

| 情景 | 复算总收率 | 1000 kg 所需树皮 | 8:1+6:1+4:1 投水毛量 | 1,200 kg 参照批 |
|---|---:|---:|---:|---:|
| 保守 | 4.17% | 24,000 kg | 432,000 L | 20 批 |
| 基准 | 8.33% | 12,000 kg | 216,000 L | 10 批 |
| 乐观 | 10.00% | 10,000 kg | 180,000 L | 9 批（向上取整） |

上述投水是毛投料体积，不是净耗水；没有溶剂/冷凝水回用、蒸发负荷、喷雾干燥固含量和 CIP 数据，不能直接进入水费或能源费。质量守恒仅检查 `原料量 × 总收率 = 1000 kg`，尚未检查 A 型原花青素回收或香豆素去除，因为原料和各中间体没有实测数据。

![1000 kg 收率边界](charts/09-yield-envelope.png)

### 9.2 主要设备与放大风险

设备至少涉及原料粉碎/筛分、四台或等效总容量的提取罐、固液分离、静置/冷却去油、真空浓缩、可选管式离心、喷雾干燥、混合和包装，以及 HPLC/LC-MS 质控。专利中的型号和流量只说明存在性，不代表适配本项目；喷雾进料固含、黏度、粉体收率、热降解、爆粉/粘壁和清洁验证是放大关键。

### 9.3 为什么仍不报总成本

缺少同一地区/日期/质量等级的肉桂树皮采购价、设备有效批容和利用率、蒸汽/电/水单价、人员节拍、喷雾粉回收、检测、包装、环保和损耗数据。输出任何人民币总成本都会把至少十余个假设伪装成精确结果。可用的成本公式为：`总成本 = 原料 + 能源 + 人工 + 检测 + 包装 + 环保 + 折旧/制造费用 + 失败批风险`；下一步应以定型工艺询价并保存报价单日期、税运口径和 COA。

## 10. 风险登记与审判性建议

| 风险 | 当前等级 | 最脆弱假设 | 决策性缓解 |
|---|---|---|---|
| 身份/供应 | 高 | “肉桂”供应都等于合格 `C. cassia` 树皮 | 两供应商多批次植物学 + 指纹 + 必要时 DNA 鉴别 |
| 功效归因 | 高 | 整肉桂人体结果可归因于桂皮醛或 A 型低聚体 | 定型提取物、标志物暴露和人体终点同批关联 |
| 香豆素 | 高 | 文献平均值或竞品 ppm 能替代本品日暴露 | 以日剂量反推上限；原料-中间体-成品三层检测 |
| 工艺 | 高 | 专利收率能在目标设备和原料上复现 | 3 个原料批 × 工艺变体的小试质量守恒 |
| 稳定性 | 中高 | 桂皮醛/多酚在浓缩、喷雾和贮藏中稳定 | 强制降解、过程取样、加速/长期稳定性 |
| 法规 | 高 | 药食同源 + 功能目录等于产品可备案/注册 | 定型后做原料身份、路径、剂量和功能专项核查 |
| 商业 | 高 | 存在品牌原料即证明中国客户愿意付费 | 固定规格后获取 ≥3 份可比报价和 ≥5 个客户访谈 |
| 专利/FTO | 中高 | 过期/在审状态页面等于自由实施 | 中国及目标市场同族、权利要求和法律状态专业检索 |

**最有力的支持证据：** 同植物/同部位的 44 样本和 42 批色谱研究一致支持桂皮醛 + 多峰指纹；水溶性 A 型原花青素有结构和体外活性基础；香豆素有官方日暴露风险框架。{he} {ma} {anderson} {bfr}

**最脆弱的假设：** 现有人体“cinnamon”试验可预测一个尚未定型的低香豆素 `C. cassia` 水提物。物种、剂型、提取方法、标志物暴露和试验质量的差异都可改变结果。{cochrane} {meta} {rachid}

**最可能被过度解释的结论：** “桂皮醛是排名第一，所以它是降糖功效标志物”；“Meta 分析阳性，所以产品已可声称降糖”；“药食同源，所以浓缩提取物天然安全”；“专利有工业批，所以 1000 kg 成本已知”。

**最值得优先做的实验：** 使用身份确认的至少 3 个原料批，比较基础水提、冷却去油和去油+离心三个工艺分支；在原料、提取液、浓缩液和干粉同步测总固形物、A 型原花青素谱、总多酚、桂皮醛、香豆素、肉桂酸和指纹，完成物料/标志物守恒，并对定型样做一项与血糖方向相关的体外功能测定。该实验一次回答“能否做出来、能否稳定、香豆素能否控制、哪类标志物与活性相关”。

**暂停/终止条件：** 无法稳定鉴别物种/部位；三批指纹或目标组分波动无法通过原料和工艺控制；按合理日剂量香豆素暴露不能留出安全余量；定型提取物在预设功能试验中无一致信号；喷雾/稳定性导致关键组分失控；可比报价和客户访谈不能支持差异化溢价。

**最终建议：** 产品层面 `collect_more_evidence`；进入“小试验证”而非直接商业立项。桂皮醛作为身份/工艺标志 `validate_then_proceed`；香豆素作为必须控制的安全标志；A 型原花青素低聚体作为水提血糖路线的候选功效组分 `collect_more_evidence`。

## 11. 90 天决策型验证计划

1. **第 1–2 周：原料锁定。** 两家以上供应商、至少 3 个独立批；完成物种、部位、产地、干燥方式、桂皮醛/香豆素/多峰指纹和污染物基线。
2. **第 2–5 周：三工艺分支。** 水提、冷却去油、去油+离心；逐级称量、取样和回收率，记录时间、温度、固液比、pH、浓缩温度、喷雾进/出口温度、粉体收率。
3. **第 4–7 周：方法与规格窗口。** 桥接 HPLC-DAD、LC-MS 和总多酚方法；定义 A 型低聚体“测什么、怎么算”；用日剂量情景反推香豆素窗口。
4. **第 6–10 周：功能、安全与稳定性。** 定型样体外功能测试、基础细胞毒性/相互作用筛查、强制降解和加速稳定性启动。
5. **第 8–12 周：路线与经济闸门。** 三家同规格询价、设备节拍和能耗实测、5 个目标客户访谈；再决定是否进入安全/人体方案和中试。

![90 天验证路线](charts/06-validation-roadmap.png)

## 12. 当前限制

- 本轮不是完整系统综述：检索平台结果集和部分摘要访问受限，没有完成双人独立筛选、完整 PRISMA 流程、原始数据复算或正式 GRADE；因此报告是“可审计的深度预可行性调研”，不是临床指南。
- 市场、价格、企业销量、客户需求和专利法律状态仍缺一手核验；公司网页只作为声称和竞品规格线索。
- 没有用户项目实测、供应商 COA、目标剂量和成本参数；数值规格、1000 kg 总成本与每 kg 成本保持空缺。
- 中国法规在正式立项/申报时必须按当时有效版本、精确原料身份、工艺、剂量、声称和剂型复核。

## 附录 A：逐研究证据台账

完整可筛选字段见 `outputs/study_evidence.csv`。以下为本轮纳入记录及直接来源：
"""
    for row in studies:
        text += f"\n- **{row['study_id']}｜{row['domain']}｜{row['appraisal_status']}（{float(row['quality_score']):.3f}）**：{row['supports']} {link(row['citation'], row['url'])} 局限：{row['limitation']}"
    return text.rstrip() + "\n"


def set_font(run, size: float = 10.5, bold: bool = False, color: str = "17212B") -> None:
    run.font.name = "Microsoft YaHei"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def add_hyperlink(paragraph, label: str, url: str) -> None:
    part = paragraph.part
    rel_id = part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "2E6F9E")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.extend([color, underline])
    run.append(properties)
    text = OxmlElement("w:t")
    text.text = label
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


TOKEN = re.compile(r"(\[[^\]]+\]\(https?://[^)]+\)|\*\*[^*]+\*\*|`[^`]+`)")


def add_rich_text(paragraph, value: str, size: float = 10.5) -> None:
    cursor = 0
    for match in TOKEN.finditer(value):
        if match.start() > cursor:
            set_font(paragraph.add_run(value[cursor:match.start()]), size=size)
        token = match.group(0)
        if token.startswith("["):
            label, url = re.match(r"\[([^\]]+)\]\((https?://[^)]+)\)", token).groups()
            add_hyperlink(paragraph, label, url)
        elif token.startswith("**"):
            set_font(paragraph.add_run(token[2:-2]), size=size, bold=True)
        else:
            run = paragraph.add_run(token[1:-1])
            set_font(run, size=size, color="7A5A00")
            run.font.name = "Consolas"
        cursor = match.end()
    if cursor < len(value):
        set_font(paragraph.add_run(value[cursor:]), size=size)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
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


def set_table_geometry(table, widths: list[int]) -> None:
    total = sum(widths)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.first_child_found_in("w:tblInd")
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = Inches(widths[index] / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tc_w = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)


def shade(cell, fill: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def configure_doc(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, "2E74B5", 16, 8),
        ("Heading 2", 13, "2E74B5", 12, 6),
        ("Heading 3", 12, "1F4D78", 8, 4),
    ):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    for name in ("List Bullet", "List Number"):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(10.5)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.167

    header = section.header
    p = header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(p.add_run("QMARKER DEEP RESEARCH  |  CINNAMOMUM CASSIA"), size=8.5, bold=True, color="64717D")
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(p.add_run("Research cut-off 2026-07-21  |  "), size=8, color="64717D")
    run = p.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, end])


def add_cover(doc: Document, coverage: dict) -> None:
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(16)
    set_font(p.add_run("QMARKER DEEP RESEARCH"), size=11, bold=True, color="C98222")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    set_font(p.add_run("肉桂质量标志物、科研证据与商业化决策报告"), size=26, bold=True, color="203748")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(36)
    set_font(p.add_run("Cinnamomum cassia Presl. 干燥树皮  |  深度调研重做版"), size=13, color="2E6F9E")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run(f"{coverage['project']['included_records']} 条逐研究证据  ·  7 个证据域  ·  10 条检索记录"), size=12, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run("研究截止：2026-07-21  |  性质：可审计的深度预可行性调研"), size=10, color="64717D")
    doc.add_page_break()


def widths_for(columns: int) -> list[int]:
    patterns = {
        2: [2700, 6660],
        3: [1800, 2700, 4860],
        4: [1500, 1800, 2700, 3360],
        5: [1200, 1500, 2100, 2160, 2400],
        6: [600, 2100, 900, 900, 1800, 3060],
    }
    return patterns.get(columns, [9360 // columns] * (columns - 1) + [9360 - (9360 // columns) * (columns - 1)])


def add_markdown_table(doc: Document, rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.style = "Table Grid"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for index, value in enumerate(rows[0]):
        cell = table.cell(0, index)
        cell.text = ""
        add_rich_text(cell.paragraphs[0], value, size=8.5)
        for run in cell.paragraphs[0].runs:
            run.bold = True
            run.font.color.rgb = RGBColor.from_string("FFFFFF")
        shade(cell, "2E6F9E")
    for row_index, values in enumerate(rows[1:], start=1):
        cells = table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = ""
            add_rich_text(cells[index].paragraphs[0], value, size=8.0)
            if row_index % 2 == 0:
                shade(cells[index], "F2F4F7")
    set_table_geometry(table, widths_for(len(rows[0])))
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)


def build_docx(markdown: str, coverage: dict) -> None:
    doc = Document()
    configure_doc(doc)
    add_cover(doc, coverage)
    lines = markdown.splitlines()
    index = 1
    while index < len(lines):
        line = lines[index].rstrip()
        if not line:
            index += 1
            continue
        if line.startswith("# "):
            index += 1
            continue
        if line.startswith("### "):
            p = doc.add_heading(level=2)
            add_rich_text(p, line[4:], size=12)
        elif line.startswith("## "):
            p = doc.add_heading(level=1)
            add_rich_text(p, line[3:], size=13)
        elif line.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.18)
            p.paragraph_format.right_indent = Inches(0.12)
            p.paragraph_format.space_after = Pt(9)
            p_pr = p._p.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:fill"), "F4F6F9")
            p_pr.append(shd)
            add_rich_text(p, line[2:])
        elif line.startswith("!["):
            match = re.match(r"!\[([^\]]+)\]\(([^)]+)\)", line)
            if match:
                alt, relative = match.groups()
                image_path = OUTPUTS / relative
                if image_path.exists():
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    shape = p.add_run().add_picture(str(image_path), width=Inches(6.35))
                    shape._inline.docPr.set("descr", alt)
                    caption = doc.add_paragraph()
                    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    set_font(caption.add_run(alt), size=8.5, color="64717D")
        elif line.startswith("|") and index + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[index + 1]):
            rows: list[list[str]] = []
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
            index += 2
            while index < len(lines) and lines[index].startswith("|"):
                rows.append([cell.strip() for cell in lines[index].strip("|").split("|")])
                index += 1
            add_markdown_table(doc, rows)
            continue
        elif re.match(r"^\d+\. ", line):
            p = doc.add_paragraph(style="List Number")
            add_rich_text(p, re.sub(r"^\d+\. ", "", line))
        elif line.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            add_rich_text(p, line[2:])
        else:
            p = doc.add_paragraph()
            add_rich_text(p, line)
        index += 1
    doc.core_properties.title = "肉桂 QMarker 深度调研与标准化提取物决策报告"
    doc.core_properties.subject = "Cinnamomum cassia study-level evidence, commercialization and pre-feasibility"
    doc.core_properties.author = "QMarker Research Skill"
    doc.save(DOCX)


def main() -> None:
    ranking, studies, coverage = load_data()
    markdown = build_markdown(ranking, studies, coverage)
    MARKDOWN.write_text(markdown, encoding="utf-8")
    (OUTPUTS / "final_project_report.md").write_text(markdown, encoding="utf-8")
    build_docx(markdown, coverage)
    (OUTPUTS / "final_project_report.docx").write_bytes(DOCX.read_bytes())
    decision = {
        "research_status": "deep_pre_feasibility_complete",
        "product_recommendation": "collect_more_evidence",
        "preferred_concept": "low_coumarin_water_soluble_cinnamon_polyphenol_extract",
        "primary_candidate_efficacy_group_marker": "Type-A procyanidin oligomers",
        "primary_identity_process_marker": "Cinnamaldehyde",
        "safety_marker": "Coumarin",
        "cost_status": "information_insufficient",
        "patent_yield_envelope": {"conservative": 0.0417, "baseline": 0.0833, "optimistic": 0.10},
    }
    (OUTPUTS / "deep_research_decision.json").write_text(json.dumps(decision, ensure_ascii=False, indent=2), encoding="utf-8")
    judgement = """# 最终审判意见

## 结论

- **总体建议：`collect_more_evidence`。** 当前可推进分析方法、小试和三批验证，不建议直接把现有证据转化为人体功效承诺。
- **拟推进对象：低香豆素水溶性肉桂多酚标准化提取物。** A 型原花青素低聚体作为候选功效关联组分，桂皮醛作为身份/挥发性工艺标志，香豆素作为安全限量标志。[Anderson 2004](https://pubmed.ncbi.nlm.nih.gov/14709014/) [US8304000B2](https://patents.google.com/patent/US8304000B2/en)
- **桂皮醛不应被直接定义为血糖功效主标志物。** 它的植物身份和批次质量价值较强，但现有人体研究针对不同物种、粉末或未充分定型的提取物，不能完成单成分因果归因。[Ma 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC6225467/) [Cochrane 2012](https://pubmed.ncbi.nlm.nih.gov/22972104/)

## 审判性问题

- **最有力支持证据：** `C. cassia` 的多批定量/指纹研究，以及水溶性 A 型原花青素的结构与体外活性研究，共同支持“指纹 + 多标志物”的产品逻辑。[He 2005](https://scholars.hkbu.edu.hk/en/publications/authentication-and-quantitative-analysis-on-the-chemical-profile--3/) [Anderson 2004](https://pubmed.ncbi.nlm.nih.gov/14709014/)
- **最脆弱假设：** 低香豆素水提物中的 A 型原花青素暴露能够解释并复现人体血糖效应；当前没有同一化学规格贯通原料、制剂、剂量和人体终点。
- **最容易过度解释：** 2024 Meta 分析虽然呈阳性均值，但 FBG 与 HbA1c 的异质性分别达到 I²=88% 和 94%，不能据此承诺某一肉桂提取物有效。[2024 Meta 分析](https://pubmed.ncbi.nlm.nih.gov/38917435/)
- **优先实验：** 对三批肉桂皮执行物种鉴别、12 峰指纹、桂皮醛/香豆素绝对定量、A 型原花青素 LC-MS/HPLC 方法确认；再用拟定水提工艺做三批小试并闭合固形物与四类标志物回收率。
- **暂停条件：** 物种/部位不可追溯、香豆素在实际每日剂量下无法留出安全余量、三批指纹或关键回收率不可复现、A 型原花青素方法不能唯一/稳定表征、法规咨询否定目标原料与剂量路径。

## 1000 kg 边界

专利实施例只能支持约 4.17%–10.0% 的干粉收率敏感性边界，对应约 10,000–24,000 kg 原料；缺少原料、能源、人工、设备、检测、包装和环保的有效报价，所以成本状态保持 `information_insufficient`，不输出虚假单价。[US8304000B2](https://patents.google.com/patent/US8304000B2/en)
"""
    (OUTPUTS / "final_judgement.md").write_text(judgement, encoding="utf-8")
    print(MARKDOWN)
    print(DOCX)


if __name__ == "__main__":
    main()
