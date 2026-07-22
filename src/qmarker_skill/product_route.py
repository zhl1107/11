from __future__ import annotations

from pathlib import Path
from typing import Any

from .input_parser import load_project
from .utils import load_yaml, markdown_value, resolve_config, write_text


MATURITY_ORDER = {
    "database_prediction": 1,
    "molecular_docking": 1,
    "network_pharmacology": 1,
    "biochemical": 2,
    "cell": 3,
    "animal": 4,
    "human_observational": 5,
    "human_clinical": 6,
}


def _maturity_at_least(actual: str, required: str) -> bool:
    return MATURITY_ORDER.get(actual, 0) >= MATURITY_ORDER.get(required, 0)


def evaluate_product_route(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    rules = load_yaml(resolve_config(project_path, "product_route_rules.yaml"))
    evidence = context["inputs"].get("route_evidence") or {}
    if isinstance(evidence, list):
        evidence = evidence[0] if evidence else {}
    allowed = set(rules.get("allowed_health_functions") or [])
    health_matches = set(evidence.get("health_function_matches") or [])
    permitted_matches = sorted(allowed & health_matches)
    health_minimums = rules.get("minimums", {}).get("health_food", {})
    health_checks = {
        "regulatory_list_configured": bool(allowed),
        "activity_matches_allowed_function": bool(permitted_matches),
        "evidence_maturity": _maturity_at_least(str(evidence.get("evidence_maturity", "")), str(health_minimums.get("evidence_maturity", "animal"))),
        "food_suitability": bool(evidence.get("food_suitability")),
        "safety_readiness": bool(evidence.get("safety_readiness")),
        "standardization_feasible": bool(evidence.get("standardization_feasible")),
        "commercial_meaningful": bool(evidence.get("commercial_meaningful")),
    }
    health_viable = all(health_checks.values())

    cosmetic_allowed = set(rules.get("cosmetic_claims") or [])
    cosmetic_matches = sorted(cosmetic_allowed & set(evidence.get("cosmetic_claim_matches") or []))
    cosmetic_minimums = rules.get("minimums", {}).get("cosmetic", {})
    cosmetic_checks = {
        "claim_match": bool(cosmetic_matches),
        "evidence_maturity": _maturity_at_least(str(evidence.get("evidence_maturity", "")), str(cosmetic_minimums.get("evidence_maturity", "cell"))),
        "topical_safety": bool(evidence.get("topical_safety")),
        "standardization_feasible": bool(evidence.get("standardization_feasible")),
        "commercial_meaningful": bool(evidence.get("commercial_meaningful")),
    }
    cosmetic_viable = all(cosmetic_checks.values())
    if health_viable:
        route = "health_food"
        recommendation = "validate_then_proceed"
    elif cosmetic_viable:
        route = "cosmetic"
        recommendation = "validate_then_proceed"
    elif any(health_checks.values()) or any(cosmetic_checks.values()):
        route = "research_reserve"
        recommendation = "collect_more_evidence"
    else:
        route = "pause"
        recommendation = "pause"
    result = {
        "selected_route": route,
        "recommendation": recommendation,
        "health_food": {"viable": health_viable, "matches": permitted_matches, "checks": health_checks},
        "cosmetic": {"viable": cosmetic_viable, "matches": cosmetic_matches, "checks": cosmetic_checks},
        "regulatory_config": rules.get("metadata", {}),
    }
    lines = [
        "# 产品商业化路线报告",
        "",
        f"- 建议路线：`{route}`",
        f"- 建议：`{recommendation}`",
        f"- 法规配置状态：{markdown_value(result['regulatory_config'].get('status'))}",
        f"- 法规配置日期：{markdown_value(result['regulatory_config'].get('as_of'))}",
        "",
        "## 保健食品路线",
        "",
        f"- 是否可行：{health_viable}",
        f"- 匹配允许功能：{markdown_value(permitted_matches)}",
    ]
    lines.extend(f"- {key}: {value}" for key, value in health_checks.items())
    if not allowed:
        lines.append("- 重要限制：允许功能配置为空，必须从当前官方来源更新后才能作出保健食品法规匹配结论。")
    lines.extend(["", "## 化妆品路线", "", f"- 是否可行：{cosmetic_viable}", f"- 匹配功效：{markdown_value(cosmetic_matches)}"])
    lines.extend(f"- {key}: {value}" for key, value in cosmetic_checks.items())
    lines.extend(["", "## 审慎结论", "", "本报告是路线初筛，不替代原料目录核查、安全评估、注册/备案策略或功效评价。"])
    write_text(project_path / "outputs" / "product_route_report.md", "\n".join(lines))
    return result

