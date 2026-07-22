from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT / "outputs" / "charts"
FONT_REGULAR = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\msyhbd.ttc")

BG = "#F7F4EE"
CARD = "#FFFFFF"
INK = "#17212B"
MUTED = "#64717D"
GRID = "#D8DEE3"
BLUE = "#2E6F9E"
TEAL = "#2A8C82"
AMBER = "#C98222"
RED = "#B44B4B"
GREEN = "#3D8B68"
PURPLE = "#7561A8"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def canvas(width: int, height: int, title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    draw.text((70, 48), title, fill=INK, font=font(38, True))
    draw.text((70, 102), subtitle, fill=MUTED, font=font(21))
    return image, draw


def card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    draw.rounded_rectangle(box, radius=24, fill=CARD, outline=GRID, width=2)


def label(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, *, size: int = 20,
          color: str = INK, bold: bool = False, anchor: str | None = None) -> None:
    draw.text(xy, text, fill=color, font=font(size, bold), anchor=anchor)


def save(image: Image.Image, name: str) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT / name, format="PNG", optimize=True)


def build_candidate_heatmap(ranking: list[dict]) -> None:
    image, draw = canvas(
        1900,
        1160,
        "候选成分六维评分与综合排序",
        "每项 0–10 分；综合分由 scoring.yaml 权重计算。颜色反映相对成熟度，不代表临床疗效。",
    )
    card(draw, (55, 160, 1845, 1085))
    dims = [
        ("植物/提取物", "plant_and_extract_evidence"),
        ("含量/标志物", "content_and_marker_value"),
        ("科研价值", "scientific_value"),
        ("商业潜力", "commercial_potential"),
        ("开发可行性", "development_feasibility"),
        ("安全/法规", "safety_and_regulatory_readiness"),
    ]
    short_names = {
        "Cinnamaldehyde": "桂皮醛",
        "Coumarin": "香豆素",
        "Cinnamic acid": "肉桂酸",
        "2-Methoxycinnamaldehyde": "2-甲氧基肉桂醛",
        "Epicatechin": "表儿茶素",
        "Cinnamyl alcohol": "肉桂醇",
        "Protocatechualdehyde": "原儿茶醛",
        "2-Methoxycinnamic acid": "2-甲氧基肉桂酸",
        "Type-A procyanidin oligomers": "A型原花青素低聚体",
    }
    left, top = 330, 255
    cell_w, row_h = 180, 86
    for j, (name, _) in enumerate(dims):
        label(draw, (left + j * cell_w + cell_w // 2, 225), name, size=19, bold=True, anchor="mm")
    label(draw, (1530, 225), "综合分", size=19, bold=True, anchor="mm")
    label(draw, (1710, 225), "置信度", size=19, bold=True, anchor="mm")

    palette = ["#EDF2F4", "#DDE9EC", "#C9DFE2", "#A8D0CF", "#7EBAB5", "#4A9992", "#26776F"]
    for i, row in enumerate(ranking):
        y = top + i * row_h
        label(draw, (85, y + row_h // 2), f'{row["rank"]:02d}', size=20, color=MUTED, bold=True, anchor="lm")
        label(draw, (135, y + row_h // 2), short_names[row["canonical_name"]], size=22, bold=i < 2, anchor="lm")
        for j, (_, key) in enumerate(dims):
            value = float(row[key])
            idx = min(6, max(0, int(value / 1.5)))
            x0 = left + j * cell_w + 10
            draw.rounded_rectangle((x0, y + 12, x0 + cell_w - 20, y + row_h - 12), radius=13, fill=palette[idx])
            label(draw, (x0 + (cell_w - 20) // 2, y + row_h // 2), f"{value:.1f}", size=22,
                  color="#FFFFFF" if idx >= 5 else INK, bold=True, anchor="mm")
        score = float(row["overall_score"])
        bx, by = 1445, y + 29
        draw.rounded_rectangle((bx, by, bx + 170, by + 24), radius=12, fill="#E5EAEE")
        draw.rounded_rectangle((bx, by, bx + int(170 * score / 10), by + 24), radius=12, fill=BLUE)
        label(draw, (1530, y + 62), f"{score:.3f}", size=18, color=BLUE, bold=True, anchor="mm")
        label(draw, (1710, y + row_h // 2), f'{float(row["evidence_confidence"]):.2f}', size=21, bold=True, anchor="mm")
        if i < len(ranking) - 1:
            draw.line((75, y + row_h, 1820, y + row_h), fill="#EEF1F3", width=2)
    label(draw, (80, 1120), "图 1｜Top 1 的综合优势来自植物/含量证据；安全与法规仍是主要短板。", size=20, color=MUTED)
    save(image, "01-candidate-score-profile.png")


def build_radar(ranking: list[dict]) -> None:
    image, draw = canvas(
        1500,
        1100,
        "Top 1、Top 2 与候选中位数的能力轮廓",
        "同一评分框架下比较开发强项与短板；Top 1 并不意味着所有维度均成熟。",
    )
    card(draw, (55, 160, 1445, 1015))
    dims = [
        ("植物证据", "plant_and_extract_evidence"),
        ("含量价值", "content_and_marker_value"),
        ("科研价值", "scientific_value"),
        ("商业潜力", "commercial_potential"),
        ("开发可行", "development_feasibility"),
        ("安全法规", "safety_and_regulatory_readiness"),
    ]
    cx, cy, radius = 690, 590, 335
    for level in (2, 4, 6, 8, 10):
        points = []
        for i in range(6):
            angle = -math.pi / 2 + i * 2 * math.pi / 6
            r = radius * level / 10
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
        draw.polygon(points, outline=GRID)
        label(draw, (cx + 8, cy - radius * level / 10), str(level), size=15, color=MUTED)
    for i, (name, _) in enumerate(dims):
        angle = -math.pi / 2 + i * 2 * math.pi / 6
        x, y = cx + (radius + 70) * math.cos(angle), cy + (radius + 70) * math.sin(angle)
        draw.line((cx, cy, cx + radius * math.cos(angle), cy + radius * math.sin(angle)), fill=GRID, width=2)
        label(draw, (int(x), int(y)), name, size=21, bold=True, anchor="mm")

    median_row = {}
    for _, key in dims:
        vals = sorted(float(row[key]) for row in ranking)
        median_row[key] = (vals[3] + vals[4]) / 2
    series = [
        ("桂皮醛", ranking[0], BLUE),
        ("香豆素", ranking[1], AMBER),
        ("候选中位数", median_row, MUTED),
    ]
    for name, row, color in series:
        points = []
        for i, (_, key) in enumerate(dims):
            angle = -math.pi / 2 + i * 2 * math.pi / 6
            r = radius * float(row[key]) / 10
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
        draw.line(points + [points[0]], fill=color, width=6, joint="curve")
        for x, y in points:
            draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=color, outline=CARD, width=3)

    lx, ly = 1130, 350
    for i, (name, row, color) in enumerate(series):
        y = ly + i * 88
        draw.line((lx, y, lx + 58, y), fill=color, width=7)
        label(draw, (lx + 75, y), name, size=23, bold=True, anchor="lm")
        if name != "候选中位数":
            label(draw, (lx + 75, y + 32), f'综合分 {float(row["overall_score"]):.3f}', size=18, color=MUTED, anchor="lm")
    label(draw, (1090, 690), "主要观察", size=22, bold=True)
    label(draw, (1090, 735), "• 桂皮醛：植物与含量证据强", size=19, color=BLUE)
    label(draw, (1090, 775), "• 香豆素：开发可控，但安全弱", size=19, color=AMBER)
    label(draw, (1090, 815), "• 两者商业证据均未闭环", size=19, color=MUTED)
    label(draw, (75, 1050), "图 2｜建议采用“主效标志物 + 安全标志物”的组合，而不是只看综合排名。", size=20, color=MUTED)
    save(image, "02-top-candidate-radar.png")


def build_content_ranges() -> None:
    image, draw = canvas(
        1800,
        1130,
        "含量证据跨度：按基质分层展示",
        "原药材、挥发油和食品监测值分别呈现；不能跨基质直接换算为目标提取物规格。",
    )
    panels = [
        {
            "title": "原药材｜桂皮醛（mg/g）",
            "subtitle": "Cassia bark 与去外皮 cortex；HPLC 分析提取",
            "range": (13.01, 93.83),
            "points": [(13.01, "树皮下限"), (34.0, "独立研究"), (56.93, "树皮上限"), (93.83, "去外皮 cortex")],
            "domain": (0, 100),
            "color": BLUE,
            "refs": "[S2][S5]",
        },
        {
            "title": "挥发油｜桂皮醛（质量百分比）",
            "subtitle": "蒸汽/水蒸气蒸馏油；与水提、醇提不可互换",
            "range": (42.37, 93.7),
            "points": [(42.37, "单项研究"), (93.7, "937 mg/g oil")],
            "domain": (0, 100),
            "color": TEAL,
            "refs": "[S17][S18]",
        },
        {
            "title": "Cassia 类｜香豆素（mg/g）",
            "subtitle": "混合样本研究 + 食品监测；均为风险筛查输入",
            "range": (0.01, 12.18),
            "points": [(0.01, "混合集合下限"), (3.0, "监测近似均值"), (10.0, "监测高值"), (12.18, "混合集合上限")],
            "domain": (0, 13),
            "color": AMBER,
            "refs": "[S2][S10]",
        },
    ]
    panel_w = 535
    for idx, panel in enumerate(panels):
        x0 = 55 + idx * 575
        card(draw, (x0, 170, x0 + panel_w, 1040))
        label(draw, (x0 + 28, 210), panel["title"], size=24, bold=True)
        label(draw, (x0 + 28, 254), panel["subtitle"], size=17, color=MUTED)
        axis_left, axis_right = x0 + 55, x0 + panel_w - 40
        axis_y = 570
        draw.line((axis_left, axis_y, axis_right, axis_y), fill=GRID, width=4)
        min_d, max_d = panel["domain"]
        for tick in range(6):
            value = min_d + (max_d - min_d) * tick / 5
            x = axis_left + (axis_right - axis_left) * tick / 5
            draw.line((x, axis_y - 10, x, axis_y + 10), fill=GRID, width=3)
            label(draw, (int(x), axis_y + 36), f"{value:.0f}" if value >= 1 else f"{value:.2f}", size=16, color=MUTED, anchor="mm")
        r0, r1 = panel["range"]
        xr0 = axis_left + (axis_right - axis_left) * (r0 - min_d) / (max_d - min_d)
        xr1 = axis_left + (axis_right - axis_left) * (r1 - min_d) / (max_d - min_d)
        draw.line((xr0, axis_y, xr1, axis_y), fill=panel["color"], width=16)
        for j, (value, name) in enumerate(panel["points"]):
            x = axis_left + (axis_right - axis_left) * (value - min_d) / (max_d - min_d)
            y_label = 390 if j % 2 == 0 else 735
            draw.line((x, axis_y, x, y_label + (38 if y_label < axis_y else -18)), fill=panel["color"], width=2)
            draw.ellipse((x - 11, axis_y - 11, x + 11, axis_y + 11), fill=panel["color"], outline=CARD, width=3)
            label(draw, (int(x), y_label), f"{value:g}", size=22, color=panel["color"], bold=True, anchor="mm")
            label(draw, (int(x), y_label + 32), name, size=15, color=MUTED, anchor="mm")
        label(draw, (x0 + 28, 900), "证据边界", size=20, bold=True)
        boundary = (
            "不能用原药材含量代替提取物含量" if idx == 0 else
            "仅可用于挥发油路线的工艺比较" if idx == 1 else
            "需按日剂量反推成品安全上限"
        )
        label(draw, (x0 + 28, 940), boundary, size=18, color=RED if idx == 2 else MUTED)
        label(draw, (x0 + 28, 985), f'主要来源 {panel["refs"]}', size=17, color=panel["color"], bold=True)
    label(draw, (70, 1080), "图 3｜当前没有目标肉桂提取物的实测绝对含量，因此规格值仍为空。", size=20, color=MUTED)
    save(image, "03-content-evidence-ranges.png")


def build_evidence_matrix(activity: dict, ranking: list[dict]) -> None:
    image, draw = canvas(
        1750,
        1080,
        "候选证据成熟度矩阵",
        "气泡大小代表本项目登记的证据条数；人群研究针对肉桂制剂，并非单一成分因果证据。",
    )
    card(draw, (55, 160, 1695, 1005))
    names = [row["canonical_name"] for row in ranking]
    zh = {
        "Cinnamaldehyde": "桂皮醛", "Coumarin": "香豆素", "Cinnamic acid": "肉桂酸",
        "2-Methoxycinnamaldehyde": "2-甲氧基肉桂醛", "Epicatechin": "表儿茶素",
        "Cinnamyl alcohol": "肉桂醇", "Protocatechualdehyde": "原儿茶醛",
        "2-Methoxycinnamic acid": "2-甲氧基肉桂酸",
        "Type-A procyanidin oligomers": "A型原花青素低聚体",
    }
    categories = ["含量", "细胞", "动物", "人体", "官方安全"]
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in activity["evidence"]:
        et = row.get("evidence_type")
        cat = {"cell": "细胞", "animal": "动物", "human_clinical": "人体",
               "official_risk_assessment": "官方安全"}.get(et)
        if cat:
            counts[row["compound_name"]][cat] += 1
    counts["Cinnamaldehyde"]["含量"] = 6
    counts["Coumarin"]["含量"] = 4
    left, top, col_w, row_h = 520, 250, 220, 84
    for j, cat_name in enumerate(categories):
        label(draw, (left + j * col_w, 215), cat_name, size=21, bold=True, anchor="mm")
    for i, name in enumerate(names):
        y = top + i * row_h
        label(draw, (95, y), f"{i + 1:02d}", size=18, color=MUTED, bold=True, anchor="lm")
        label(draw, (145, y), zh[name], size=21, bold=i < 2, anchor="lm")
        label(draw, (430, y), f'{ranking[i]["evidence_confidence"]:.2f}', size=18, color=MUTED, anchor="mm")
        for j, cat_name in enumerate(categories):
            count = counts[name][cat_name]
            x = left + j * col_w
            if count:
                color = {"含量": BLUE, "细胞": TEAL, "动物": GREEN, "人体": PURPLE, "官方安全": AMBER}[cat_name]
                radius = 15 + min(count, 6) * 7
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color, outline=CARD, width=4)
                label(draw, (x, y), str(count), size=18, color="#FFFFFF", bold=True, anchor="mm")
            else:
                draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill="#E6EAED")
        if i < len(names) - 1:
            draw.line((80, y + row_h // 2, 1660, y + row_h // 2), fill="#EEF1F3", width=2)
    label(draw, (350, 215), "证据置信度", size=18, color=MUTED, anchor="mm")
    label(draw, (80, 1040), "图 4｜证据集中在桂皮醛；多数辅助候选仍缺绝对含量、独立活性或安全证据。", size=20, color=MUTED)
    save(image, "04-evidence-maturity.png")


def build_route_gates() -> None:
    image, draw = canvas(
        1750,
        1050,
        "商业化路线门控",
        "功能名称匹配只是入口；安全、标准化与商业验证必须同时闭环。",
    )
    routes = [
        ("保健食品", [
            ("法规功能目录已配置", True), ("活性与功能名匹配", True), ("有人体证据线索", True),
            ("原料可食用线索", True), ("安全准备度", False), ("标准化技术可行", True), ("商业意义已验证", False),
        ], "research_reserve"),
        ("化妆品", [
            ("抗氧化/舒缓方向匹配", True), ("前临床证据线索", True), ("外用安全准备度", False),
            ("标准化技术可行", True), ("商业意义已验证", False),
        ], "research_reserve"),
    ]
    for idx, (name, gates, result) in enumerate(routes):
        x0 = 55 + idx * 850
        card(draw, (x0, 165, x0 + 810, 965))
        label(draw, (x0 + 35, 210), name, size=28, bold=True)
        label(draw, (x0 + 650, 213), result, size=17, color=AMBER, bold=True, anchor="mm")
        for i, (gate, passed) in enumerate(gates):
            y = 300 + i * 86
            draw.rounded_rectangle((x0 + 35, y - 28, x0 + 775, y + 30), radius=16,
                                   fill="#E9F4EF" if passed else "#F8E8E6")
            draw.ellipse((x0 + 55, y - 16, x0 + 87, y + 16), fill=GREEN if passed else RED)
            label(draw, (x0 + 71, y), "✓" if passed else "×", size=21, color="#FFFFFF", bold=True, anchor="mm")
            label(draw, (x0 + 105, y), gate, size=20, bold=not passed, anchor="lm")
            label(draw, (x0 + 735, y), "通过" if passed else "缺口", size=17,
                  color=GREEN if passed else RED, bold=True, anchor="rm")
        if idx == 0:
            label(draw, (x0 + 35, 920), "关键阻断：香豆素日暴露 + 人体证据异质性", size=18, color=RED, bold=True)
        else:
            label(draw, (x0 + 35, 920), "关键阻断：桂皮醛/肉桂醇/香豆素致敏", size=18, color=RED, bold=True)
    label(draw, (70, 1000), "图 5｜两条路线均不建议直接商业推进；先完成定型提取物安全与批间一致性验证。", size=20, color=MUTED)
    save(image, "05-product-route-gates.png")


def build_validation_roadmap() -> None:
    image, draw = canvas(
        1850,
        880,
        "建议的 90 天验证路线",
        "每一阶段都设置可审计的输入、输出和暂停条件；时间为项目管理建议，不是已发生事实。",
    )
    stages = [
        ("01", "身份与供应链", "物种/部位鉴别\n供应商与批次锁定", "1–2 周", BLUE),
        ("02", "两工艺三批小试", "水/醇候选工艺\n提取率与成分回收", "2–4 周", TEAL),
        ("03", "方法与规格窗口", "HPLC-DAD + 指纹\n香豆素暴露反推", "3–6 周", PURPLE),
        ("04", "安全与稳定性", "日暴露/致敏评估\n加速稳定性启动", "5–10 周", AMBER),
        ("05", "路线与经济闸门", "定型样验证方案\n1000 kg 预可行性", "8–12 周", GREEN),
    ]
    y = 390
    for i in range(len(stages) - 1):
        x1 = 170 + i * 350 + 140
        x2 = 170 + (i + 1) * 350 - 140
        draw.line((x1, y, x2, y), fill=GRID, width=8)
        draw.polygon([(x2, y), (x2 - 18, y - 12), (x2 - 18, y + 12)], fill=GRID)
    for i, (num, title, details, duration, color) in enumerate(stages):
        cx = 170 + i * 350
        draw.ellipse((cx - 66, y - 66, cx + 66, y + 66), fill=color, outline=CARD, width=6)
        label(draw, (cx, y), num, size=30, color="#FFFFFF", bold=True, anchor="mm")
        label(draw, (cx, 260), title, size=23, bold=True, anchor="mm")
        label(draw, (cx, 305), duration, size=17, color=color, bold=True, anchor="mm")
        for k, line in enumerate(details.splitlines()):
            label(draw, (cx, 510 + k * 34), line, size=18, color=MUTED, anchor="mm")
        if i < 4:
            label(draw, (cx + 175, 675), "GO / NO-GO", size=15, color=RED, bold=True, anchor="mm")
    card(draw, (70, 700, 1780, 815))
    label(draw, (100, 730), "暂停触发", size=19, color=RED, bold=True)
    label(draw, (245, 730), "身份不稳定｜桂皮醛/指纹批间失控｜香豆素日暴露不可控｜出现不可接受安全信号｜定型提取物验证无效", size=18)
    label(draw, (70, 845), "图 6｜先建立“原料—工艺—成品”闭环，再进入功效验证和放大成本测算。", size=20, color=MUTED)
    save(image, "06-validation-roadmap.png")


def build_deep_evidence_coverage(coverage: dict) -> None:
    image, draw = canvas(
        1700,
        920,
        "深度调研证据覆盖与质量",
        "记录数表示本项目逐研究/文件提取条目；自动质量分用于分诊，不等同于 GRADE。",
    )
    counts = coverage["project"]["domain_counts"]
    labels = {
        "identity_and_quality": "身份/质量",
        "content_and_process": "含量/工艺",
        "efficacy": "功效",
        "safety": "安全",
        "regulatory": "法规",
        "commercial": "商业",
        "patent": "专利",
    }
    maximum = max(counts.values())
    for index, (key, value) in enumerate(counts.items()):
        y = 190 + index * 82
        label(draw, (70, y), labels[key], size=21, bold=True, anchor="lm")
        draw.rounded_rectangle((250, y - 18, 1450, y + 18), radius=14, fill="#E6EBEF")
        width = int(1200 * value / maximum)
        color = [BLUE, TEAL, PURPLE, AMBER, GREEN, RED, "#59708A"][index]
        draw.rounded_rectangle((250, y - 18, 250 + width, y + 18), radius=14, fill=color)
        label(draw, (1480, y), str(value), size=22, color=color, bold=True, anchor="lm")
    card(draw, (70, 790, 1630, 865))
    summary = coverage["project"]
    label(draw, (100, 827), f"共 {summary['included_records']} 条｜原始研究 {summary['primary_records']} 条｜直接证据 {summary['direct_records']} 条｜平均质量分 {summary['mean_quality']:.3f}", size=20, bold=True, anchor="lm")
    save(image, "07-deep-evidence-coverage.png")


def build_clinical_contradiction() -> None:
    image, draw = canvas(
        1800,
        950,
        "血糖方向人体证据：信号与不确定性并存",
        "整肉桂/混合制剂的人体结果不能直接归因于桂皮醛或A型原花青素低聚体。",
    )
    studies = [
        ("Cochrane 2012", "10 RCT / 577人", "总体不足；HbA1c无明确优势", 0, RED),
        ("Meta-analysis 2024", "28 RCT / 3054人", "FBG -15.26 mg/dL；I² 88%", 1, AMBER),
        ("Zelicha 2024", "交叉试验 / 18人", "4 g/day；24 h血糖信号", 1, TEAL),
        ("Rachid 2022", "急性RCT / 36人", "C. burmannii水提；iAUC无差异", 0, RED),
        ("Crawford 2013", "对照试验 / 18人", "C. cassia阳性；偏倚风险高", 1, AMBER),
    ]
    for index, (name, design, finding, positive, color) in enumerate(studies):
        y = 215 + index * 125
        draw.ellipse((85, y - 28, 141, y + 28), fill=color)
        label(draw, (113, y), "+" if positive else "0", size=24, color="#FFFFFF", bold=True, anchor="mm")
        label(draw, (175, y - 20), name, size=23, bold=True, anchor="lm")
        label(draw, (570, y - 20), design, size=20, color=MUTED, anchor="lm")
        label(draw, (175, y + 25), finding, size=20, color=color, anchor="lm")
        draw.line((80, y + 61, 1720, y + 61), fill=GRID, width=2)
    card(draw, (80, 825, 1720, 900))
    label(draw, (110, 862), "可推进的是“定型制剂验证”，不是“已证实降糖”：先锁定物种、工艺、标志物、日剂量和香豆素暴露。", size=20, bold=True, anchor="lm")
    save(image, "08-clinical-evidence-contradiction.png")


def build_yield_envelope() -> None:
    image, draw = canvas(
        1800,
        900,
        "1000 kg 水提干粉：专利收率边界",
        "仅复算 US8304000B2 的申请人实施例；不是项目实测、报价或可承诺产能。",
    )
    scenarios = [
        ("保守", 4.17, 24000, 432000, 20, RED),
        ("基准", 8.33, 12000, 216000, 10, AMBER),
        ("乐观", 10.00, 10000, 180000, 9, GREEN),
    ]
    for index, (name, yield_pct, raw, water, batches, color) in enumerate(scenarios):
        x = 80 + index * 570
        card(draw, (x, 180, x + 520, 760))
        label(draw, (x + 260, 235), name, size=29, color=color, bold=True, anchor="mm")
        label(draw, (x + 260, 310), f"{yield_pct:.2f}%", size=48, color=color, bold=True, anchor="mm")
        label(draw, (x + 260, 360), "干粉总收率", size=18, color=MUTED, anchor="mm")
        label(draw, (x + 45, 455), "原料树皮", size=19, color=MUTED)
        label(draw, (x + 475, 455), f"{raw:,} kg", size=24, bold=True, anchor="ra")
        label(draw, (x + 45, 535), "三次投水毛量", size=19, color=MUTED)
        label(draw, (x + 475, 535), f"{water:,} L", size=24, bold=True, anchor="ra")
        label(draw, (x + 45, 615), "1,200 kg参照批", size=19, color=MUTED)
        label(draw, (x + 475, 615), f"{batches} 批", size=24, bold=True, anchor="ra")
        label(draw, (x + 45, 690), "成本", size=19, color=MUTED)
        label(draw, (x + 475, 690), "信息不足", size=22, color=RED, bold=True, anchor="ra")
    label(draw, (80, 820), "图示只回答“量级可能是多少”；原料价格、净水耗、蒸汽、电、人工、设备有效产能、回收率和环保费仍需询价/小试。", size=20, color=MUTED)
    save(image, "09-yield-envelope.png")


def main() -> None:
    ranking = json.loads((PROJECT / "outputs" / "candidate_ranking.json").read_text(encoding="utf-8"))
    activity = json.loads((PROJECT / "inputs" / "activity_evidence.json").read_text(encoding="utf-8"))
    build_candidate_heatmap(ranking)
    build_radar(ranking)
    build_content_ranges()
    build_evidence_matrix(activity, ranking)
    build_route_gates()
    build_validation_roadmap()
    coverage = json.loads((PROJECT / "outputs" / "evidence_coverage.json").read_text(encoding="utf-8"))
    build_deep_evidence_coverage(coverage)
    build_clinical_contradiction()
    build_yield_envelope()
    print(OUTPUT)


if __name__ == "__main__":
    main()
