from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .input_parser import load_project
from .utils import QMarkerError, as_float, dump_json, load_yaml, resolve_config, write_text


REQUIRED = [
    "target_output_kg",
    "raw_marker_content_fraction",
    "raw_material_price_per_kg",
    "crude_extract_yield",
    "concentration_drying_yield",
    "total_extract_yield",
    "marker_recovery",
    "target_marker_content_fraction",
    "batch_raw_capacity_kg",
    "batch_time_hours",
    "personnel_count",
    "labor_rate_per_hour",
    "solvent_l_per_kg_raw",
    "solvent_price_per_l",
    "solvent_recovery_fraction",
    "water_m3_per_kg_raw",
    "water_price_per_m3",
    "electricity_kwh_per_kg_raw",
    "electricity_price_per_kwh",
    "steam_kg_per_kg_raw",
    "steam_price_per_kg",
    "testing_cost_total",
    "packaging_cost_per_kg_output",
    "environmental_cost_per_kg_raw",
]


FRACTION_FIELDS = {
    "raw_marker_content_fraction",
    "crude_extract_yield",
    "concentration_drying_yield",
    "total_extract_yield",
    "marker_recovery",
    "target_marker_content_fraction",
    "solvent_recovery_fraction",
}

OPTIONAL_COST_DEFAULTS = {
    "equipment_depreciation_total": 0.0,
    "maintenance_cleaning_cost_total": 0.0,
    "qa_qc_labor_cost_total": 0.0,
    "batch_failure_rate": 0.0,
    "storage_transport_cost_total": 0.0,
    "efficacy_safety_regulatory_testing_cost_total": 0.0,
}
DECISION_GRADE_SOURCE_CATEGORIES = {"measured", "pilot", "supplier_quote", "local_tariff", "contract_price"}


def _numeric_parameters(raw: dict[str, Any]) -> dict[str, float]:
    params = {key: as_float(raw.get(key), name=key) for key in REQUIRED}
    params.update({key: float(raw.get(key, default) or 0) for key, default in OPTIONAL_COST_DEFAULTS.items()})
    for field in FRACTION_FIELDS:
        value = params[field]
        if value is None or not 0 < value <= 1:
            raise QMarkerError(f"{field} 必须在 0 到 1 之间")
    for field, value in params.items():
        if field not in FRACTION_FIELDS and (value is None or value < 0):
            raise QMarkerError(f"{field} 不能为负数")
    if params["batch_raw_capacity_kg"] <= 0 or params["target_output_kg"] <= 0:
        raise QMarkerError("目标产量和单批产能必须大于 0")
    if not 0 <= params["batch_failure_rate"] < 1:
        raise QMarkerError("batch_failure_rate must be between 0 and 1")
    return {key: float(value) for key, value in params.items()}


def calculate_scenario(params: dict[str, float], name: str, factors: dict[str, float]) -> dict[str, Any]:
    p = dict(params)
    p["raw_material_price_per_kg"] *= factors.get("raw_material_price", 1.0)
    p["total_extract_yield"] *= factors.get("total_extract_yield", 1.0)
    p["marker_recovery"] *= factors.get("marker_recovery", 1.0)
    p["solvent_price_per_l"] *= factors.get("solvent_price", 1.0)
    p["water_price_per_m3"] *= factors.get("energy_price", 1.0)
    p["electricity_price_per_kwh"] *= factors.get("energy_price", 1.0)
    p["steam_price_per_kg"] *= factors.get("energy_price", 1.0)
    p["labor_rate_per_hour"] *= factors.get("labor_rate", 1.0)
    if not 0 < p["total_extract_yield"] <= 1 or not 0 < p["marker_recovery"] <= 1:
        raise QMarkerError(f"{name} 情景的收率或回收率超出 0-1")
    pre_standardization_yield = p["crude_extract_yield"] * p["concentration_drying_yield"]
    if p["total_extract_yield"] > pre_standardization_yield + 1e-12:
        raise QMarkerError(
            f"{name} 情景总收率 {p['total_extract_yield']:.2%} 高于粗提取率与浓缩干燥收率乘积 "
            f"{pre_standardization_yield:.2%}，违反分步收率关系。"
        )
    standardization_step_yield = p["total_extract_yield"] / pre_standardization_yield
    attainable = p["raw_marker_content_fraction"] * p["marker_recovery"] / p["total_extract_yield"]
    if p["target_marker_content_fraction"] > attainable + 1e-12:
        raise QMarkerError(
            f"{name} 情景目标规格不可实现：目标标志物 {p['target_marker_content_fraction']:.4%}，"
            f"按原料含量/回收率/总收率最多 {attainable:.4%}。"
        )
    gross_output_kg = p["target_output_kg"] / (1 - p["batch_failure_rate"])
    raw_kg = gross_output_kg / p["total_extract_yield"]
    crude_extract_kg = raw_kg * p["crude_extract_yield"]
    after_concentration_drying_kg = crude_extract_kg * p["concentration_drying_yield"]
    marker_in_raw_kg = raw_kg * p["raw_marker_content_fraction"]
    marker_recovered_kg = marker_in_raw_kg * p["marker_recovery"]
    marker_required_kg = gross_output_kg * p["target_marker_content_fraction"]
    batches = math.ceil(raw_kg / p["batch_raw_capacity_kg"])
    labor_hours = batches * p["batch_time_hours"] * p["personnel_count"]
    solvent_gross_l = raw_kg * p["solvent_l_per_kg_raw"]
    solvent_net_l = solvent_gross_l * (1 - p["solvent_recovery_fraction"])
    water_m3 = raw_kg * p["water_m3_per_kg_raw"]
    electricity_kwh = raw_kg * p["electricity_kwh_per_kg_raw"]
    steam_kg = raw_kg * p["steam_kg_per_kg_raw"]
    costs = {
        "raw_material": raw_kg * p["raw_material_price_per_kg"],
        "solvent": solvent_net_l * p["solvent_price_per_l"],
        "water": water_m3 * p["water_price_per_m3"],
        "electricity": electricity_kwh * p["electricity_price_per_kwh"],
        "steam": steam_kg * p["steam_price_per_kg"],
        "labor": labor_hours * p["labor_rate_per_hour"],
        "testing": p["testing_cost_total"],
        "packaging": p["target_output_kg"] * p["packaging_cost_per_kg_output"],
        "environmental": raw_kg * p["environmental_cost_per_kg_raw"],
        "equipment_depreciation": p["equipment_depreciation_total"],
        "maintenance_and_cleaning": p["maintenance_cleaning_cost_total"],
        "qa_qc_labor": p["qa_qc_labor_cost_total"],
        "storage_and_transport": p["storage_transport_cost_total"],
        "efficacy_safety_regulatory_testing": p["efficacy_safety_regulatory_testing_cost_total"],
    }
    total_cost = sum(costs.values())
    return {
        "scenario": name,
        "parameters": p,
        "raw_material_required_kg": raw_kg,
        "gross_output_before_batch_failure_kg": gross_output_kg,
        "expected_batch_failure_rate": p["batch_failure_rate"],
        "crude_extract_kg": crude_extract_kg,
        "after_concentration_drying_kg": after_concentration_drying_kg,
        "standardization_step_yield": standardization_step_yield,
        "total_batches": batches,
        "labor_hours": labor_hours,
        "solvent_gross_l": solvent_gross_l,
        "solvent_net_consumption_l": solvent_net_l,
        "water_m3": water_m3,
        "electricity_kwh": electricity_kwh,
        "steam_kg": steam_kg,
        "marker_required_kg": marker_required_kg,
        "marker_recovered_kg": marker_recovered_kg,
        "attainable_marker_fraction": attainable,
        "mass_balance": {
            "raw_input_kg": raw_kg,
            "product_output_kg": gross_output_kg,
            "saleable_output_kg": p["target_output_kg"],
            "failed_or_rejected_output_kg": gross_output_kg - p["target_output_kg"],
            "process_loss_kg": raw_kg - gross_output_kg,
            "extract_yield_check_kg": raw_kg * p["total_extract_yield"],
            "marker_surplus_kg": marker_recovered_kg - marker_required_kg,
            "passes": abs(raw_kg * p["total_extract_yield"] - gross_output_kg) < 1e-6 and marker_recovered_kg + 1e-9 >= marker_required_kg,
        },
        "cost_breakdown": costs,
        "total_cost": total_cost,
        "cost_per_kg": total_cost / p["target_output_kg"],
    }


def _sensitivity(params: dict[str, float], baseline: dict[str, Any]) -> list[dict[str, Any]]:
    fields = ["raw_material_price_per_kg", "total_extract_yield", "marker_recovery", "solvent_l_per_kg_raw", "labor_rate_per_hour", "electricity_price_per_kwh", "batch_failure_rate"]
    results = []
    for field in fields:
        adjusted = dict(params)
        adjusted[field] *= 1.10
        try:
            scenario = calculate_scenario(adjusted, f"sensitivity_{field}", {})
            impact = scenario["cost_per_kg"] - baseline["cost_per_kg"]
        except QMarkerError:
            impact = float("inf")
        results.append({"parameter": field, "plus_10_percent_cost_per_kg_impact": impact})
    return sorted(results, key=lambda row: abs(row["plus_10_percent_cost_per_kg_impact"]), reverse=True)


def _parameter_ledger(raw: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = raw.get("parameter_metadata") or {}
    ledger = []
    for key in [*REQUIRED, *OPTIONAL_COST_DEFAULTS]:
        meta = metadata.get(key) or {}
        ledger.append({
            "parameter": key,
            "value": raw.get(key, OPTIONAL_COST_DEFAULTS.get(key)),
            "source_category": meta.get("source_category") or "assumption",
            "source_title": meta.get("source_title"),
            "source_url": meta.get("source_url"),
            "parameter_date": meta.get("date"),
            "currency": meta.get("currency") or raw.get("currency"),
            "region": meta.get("region") or raw.get("region"),
        })
    return ledger


def _estimate_grade(raw: dict[str, Any], config: dict[str, Any], ledger: list[dict[str, Any]]) -> tuple[str, list[str]]:
    critical = set(config.get("critical_parameters") or [])
    by_parameter = {row["parameter"]: row for row in ledger}
    decision_sources = [
        name for name in critical
        if by_parameter.get(name, {}).get("source_category") in DECISION_GRADE_SOURCE_CATEGORIES
        and by_parameter.get(name, {}).get("parameter_date")
    ]
    price_fields = {"raw_material_price_per_kg", "labor_rate_per_hour", "solvent_price_per_l", "water_price_per_m3", "electricity_price_per_kwh", "steam_price_per_kg"}
    price_traceable = all(
        by_parameter.get(name, {}).get("currency")
        and by_parameter.get(name, {}).get("region")
        and by_parameter.get(name, {}).get("parameter_date")
        and by_parameter.get(name, {}).get("source_category") in DECISION_GRADE_SOURCE_CATEGORIES
        for name in price_fields
    )
    if raw.get("validated_at_scale") is True and critical and len(decision_sources) / len(critical) >= 0.8 and price_traceable:
        return "decision_grade", []
    gaps = []
    if raw.get("validated_at_scale") is not True:
        gaps.append("not_validated_at_pilot_or_production_scale")
    if critical and len(decision_sources) / len(critical) < 0.8:
        gaps.append("critical_parameters_mainly_assumptions_or_untraceable")
    if not price_traceable:
        gaps.append("price_currency_or_region_incomplete")
    return "pre_feasibility_estimate", gaps


def run_economics(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    raw = context["inputs"].get("cost_parameters") or {}
    if isinstance(raw, list):
        raw = raw[0] if raw else {}
    config = load_yaml(resolve_config(project_path, "cost_defaults.yaml"))
    raw = dict(raw)
    raw.setdefault("target_output_kg", config.get("default_target_output_kg", 1000))
    ledger = _parameter_ledger(raw)
    for parameter in ledger:
        parameter["project_id"] = context["manifest"].get("project_id")
    missing = [key for key in REQUIRED if raw.get(key) in (None, "")]
    if missing:
        result = {
            "project_id": context["manifest"].get("project_id"),
            "estimate_status": "information_insufficient",
            "target_output_kg": float(raw["target_output_kg"]),
            "missing_parameters": missing,
            "scenarios": [],
            "key_cost_parameters": [],
            "parameter_ledger": ledger,
            "decision_grade_gaps": ["critical_parameters_missing"],
            "limitations": [
                "缺少关键工艺、收率或价格参数，未计算虚假精确的原料量、批次或成本。",
                "文献或专利收率只能单独作为敏感性边界，不能自动替代项目工艺参数。",
            ],
        }
        dump_json(project_path / "outputs" / "economics.json", result)
        write_text(
            project_path / "outputs" / "economics_information_gap.md",
            "# 经济模型信息缺口\n\n"
            f"- 状态：`information_insufficient`\n"
            f"- 目标产量：{result['target_output_kg']:g} kg\n"
            f"- 缺失参数：{', '.join(missing)}\n\n"
            "> 未输出总成本或每 kg 成本，避免把未验证假设包装成精确结果。",
        )
        return result
    params = _numeric_parameters(raw)
    scenarios = [calculate_scenario(params, name, factors) for name, factors in config["scenario_factors"].items()]
    baseline = next(item for item in scenarios if item["scenario"] == "baseline")
    equipment = raw.get("equipment") or [
        {"equipment": "extraction_system", "minimum_batch_raw_capacity_kg": params["batch_raw_capacity_kg"]},
        {"equipment": "concentration_and_drying_system", "target_output_kg": params["target_output_kg"]},
    ]
    estimate_status, grade_gaps = _estimate_grade(raw, config, ledger)
    result = {
        "project_id": context["manifest"].get("project_id"),
        "estimate_status": estimate_status,
        "currency": raw.get("currency") or "CNY",
        "basis": raw.get("basis") or "user_supplied_or_project_fixture_inputs",
        "equipment_requirements": equipment,
        "scenarios": scenarios,
        "key_cost_parameters": _sensitivity(params, baseline)[:5],
        "parameter_ledger": ledger,
        "decision_grade_gaps": grade_gaps,
        "limitations": [
            "未包含融资、税费、厂房折旧和验证批失败损失，除非用户将其计入输入。",
            "设备清单和能耗为初步负荷，不替代工艺包或工程设计。",
            "所有价格均需核对币种、含税口径、时间和可追溯来源。",
        ],
    }
    dump_json(project_path / "outputs" / "economics.json", result)
    return result
