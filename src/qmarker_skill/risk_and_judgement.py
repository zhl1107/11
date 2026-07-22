from __future__ import annotations

from typing import Any


RISK_CATEGORIES = [
    "identity",
    "content_evidence",
    "scientific_evidence",
    "safety",
    "process",
    "regulatory",
    "market",
    "raw_material_supply",
]


def build_risk_register(
    candidate: dict[str, Any],
    ranking: dict[str, Any],
    content_records: list[dict[str, Any]],
    activity_records: list[dict[str, Any]],
    commercial_records: list[dict[str, Any]],
) -> list[dict[str, str]]:
    quantitative = any(row.get("quantitative_mass_content") for row in content_records)
    sourced_activity = any(row.get("source_verified_in_project") for row in activity_records)
    sourced_commercial = any(row.get("source_id") or row.get("source_url") for row in commercial_records)
    reasons = {
        "identity": "身份存在冲突或未知峰。" if candidate.get("needs_review") else "项目记录未显示身份冲突；仍需以标准品/谱图确认。",
        "content_evidence": "缺少可换算的质量含量；相对峰面积未进入计算。" if not quantitative else "已有质量含量记录，但需核对基质、工艺和检测方法可比性。",
        "scientific_evidence": "缺少带来源的活性证据。" if not sourced_activity else "已有带来源记录；仍需按人体、动物、细胞层级审查外推边界。",
        "safety": "安全性记录不足，不能推断可食用或可外用。",
        "process": "缺少放大、稳定性和批间一致性验证。",
        "regulatory": "法规结论必须根据最新官方目录和具体原料身份复核。",
        "market": "缺少可核查商业证据。" if not sourced_commercial else "已有来源记录，但价格、需求和竞争格局具有时效性。",
        "raw_material_supply": "缺少产地、季节、规格和供应商验证。",
    }
    levels = {
        "identity": "high" if candidate.get("needs_review") or candidate.get("related_species_candidate") else "medium",
        "content_evidence": "high" if not quantitative else "medium",
        "scientific_evidence": "high" if not sourced_activity else "medium",
        "safety": "high" if ranking.get("safety_and_regulatory_readiness", 0) < 5 else "medium",
        "process": "medium",
        "regulatory": "high",
        "market": "high" if not sourced_commercial else "medium",
        "raw_material_supply": "high",
    }
    mitigations = {
        "identity": "使用对照品、MS/MS 与保留时间完成身份确认。",
        "content_evidence": "以同植物同部位的验证方法测定原料、过程样和成品。",
        "scientific_evidence": "优先开展与目标功效直接相关、带阳性对照的验证实验。",
        "safety": "完成原料史、杂质谱、剂量暴露和适用途径安全评估。",
        "process": "开展小试/中试回收率、稳定性和批间一致性试验。",
        "regulatory": "由法规专业人员基于最新官方文件确认原料和声称路径。",
        "market": "验证客户需求、竞品规格、成交价和供应可得性。",
        "raw_material_supply": "建立产地、采收期、鉴别、农残/重金属和双供应商方案。",
    }
    return [
        {"category": category, "level": levels[category], "rationale": reasons[category], "mitigation": mitigations[category]}
        for category in RISK_CATEGORIES
    ]


def build_judgement(
    candidate: dict[str, Any], ranking: dict[str, Any], content_records: list[dict[str, Any]], activity_records: list[dict[str, Any]]
) -> dict[str, str]:
    quantitative = [row for row in content_records if row.get("quantitative_mass_content")]
    sourced = [row for row in activity_records if row.get("source_verified_in_project")]
    strongest = "信息不足"
    if quantitative:
        best = max(quantitative, key=lambda row: row.get("evidence_priority", 0))
        strongest = f"质量含量证据：{best.get('content_value')} {best.get('content_unit')}，证据层级 {best.get('evidence_level')}，来源 {best.get('source_id') or '未提供'}。"
    if sourced:
        strongest += f" 活性方面有 {len(sourced)} 条带来源记录。"
    weakest = "成分身份与因果功效可直接外推到标准化提取物。" if candidate.get("needs_review") else "单成分证据能够代表复杂提取物的真实功效。"
    experiment = "使用目标植物、目标部位和拟定工艺制备三批样品，完成身份、绝对含量、回收率与目标功效的关联验证。"
    pause = "若身份不能确认、三批含量无法稳定控制、关键安全信号出现，或目标规格违反物料守恒，应暂停或终止。"
    return {
        "strongest_support": strongest.strip(),
        "weakest_assumption": weakest,
        "possible_overinterpretation": "网络药理学、对接、体外或近缘植物结果若被写成临床功效，将构成过度解释。",
        "priority_experiment": experiment,
        "pause_or_stop_conditions": pause,
        "final_recommendation": ranking["recommendation"],
    }

