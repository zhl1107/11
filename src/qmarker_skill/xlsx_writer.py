from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .utils import QMarkerError, json_default


NAVY = "17365D"
BLUE = "D9EAF7"
LIGHT = "F4F7FA"
GREEN = "E2F0D9"
YELLOW = "FFF2CC"
RED = "FCE4D6"
WHITE = "FFFFFF"
THIN = Side(style="thin", color="D9E1F2")


def _cell_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple, set)):
        return json.dumps(value if not isinstance(value, set) else sorted(value), ensure_ascii=False, default=json_default)
    return value


def _title(ws: Any, text: str, width: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, width))
    cell = ws.cell(1, 1, text)
    cell.fill = PatternFill("solid", fgColor=NAVY)
    cell.font = Font(color=WHITE, bold=True, size=15)
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28
    ws.sheet_view.showGridLines = False


def _write_table(ws: Any, rows: list[dict[str, Any]], fields: list[str], title: str) -> None:
    _title(ws, title, len(fields))
    for col, field in enumerate(fields, start=1):
        cell = ws.cell(3, col, field)
        cell.fill = PatternFill("solid", fgColor=BLUE)
        cell.font = Font(bold=True, color=NAVY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=THIN)
    for row_index, row in enumerate(rows, start=4):
        for col, field in enumerate(fields, start=1):
            cell = ws.cell(row_index, col, _cell_value(row.get(field)))
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.fill = PatternFill("solid", fgColor=WHITE if row_index % 2 == 0 else LIGHT)
            cell.border = Border(bottom=THIN)
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{get_column_letter(len(fields))}{max(3, len(rows) + 3)}"
    for index, field in enumerate(fields, start=1):
        values = [len(str(field)), *[len(str(_cell_value(row.get(field)) or "")) for row in rows[:100]]]
        width = min(42, max(10, max(values, default=10) + 2))
        ws.column_dimensions[get_column_letter(index)].width = width


def _key_values(ws: Any, values: Iterable[tuple[str, Any]], title: str) -> None:
    rows = [{"item": key, "value": value} for key, value in values]
    _write_table(ws, rows, ["item", "value"], title)


def _add_bar_chart(ws: Any, *, min_row: int, max_row: int, category_col: int, data_col: int, title: str, anchor: str) -> None:
    if max_row < min_row:
        return
    chart = BarChart()
    chart.type = "bar"
    chart.style = 10
    chart.title = title
    chart.height = 7
    chart.width = 13
    data = Reference(ws, min_col=data_col, min_row=min_row - 1, max_row=max_row)
    categories = Reference(ws, min_col=category_col, min_row=min_row, max_row=max_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.legend = None
    ws.add_chart(chart, anchor)


def _build_ranking(payload: dict[str, Any]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Research Potential"
    ranking = payload.get("ranking") or []
    fields = [
        "rank", "canonical_name", "research_potential_score",
        "research_potential_level", "top_research_directions",
        "highest_evidence_level", "evidence_consistency",
        "research_recommendation",
    ]
    _write_table(ws, ranking, fields, "Research-potential ranking")
    _add_bar_chart(
        ws,
        min_row=4,
        max_row=min(13, len(ranking) + 3),
        category_col=2,
        data_col=3,
        title="Research-potential score",
        anchor="J3",
    )
    qmarker_rows = sorted(
        ranking,
        key=lambda row: -float(row.get("qmarker_suitability_score") or 0),
    )
    for index, row in enumerate(qmarker_rows, 1):
        row.setdefault("qmarker_rank", index)
    _write_table(
        wb.create_sheet("Q-Marker Suitability"),
        qmarker_rows,
        [
            "qmarker_rank",
            "canonical_name",
            "qmarker_suitability_score",
            "qmarker_suitability_basis",
        ],
        "Q-Marker suitability ranking",
    )
    product_rows = sorted(
        ranking,
        key=lambda row: -float(
            row.get("product_development_readiness_score") or 0
        ),
    )
    for index, row in enumerate(product_rows, 1):
        row.setdefault("product_development_rank", index)
    _write_table(
        wb.create_sheet("Product Readiness"),
        product_rows,
        [
            "product_development_rank",
            "canonical_name",
            "product_development_readiness_score",
            "product_development_recommendation",
            "product_development_basis",
        ],
        "Product-development readiness ranking",
    )
    _key_values(wb.create_sheet("Weights"), (payload.get("weights") or {}).items(), "Scoring weights")
    _key_values(wb.create_sheet("Project"), (payload.get("project") or {}).items(), "Project metadata")
    return wb


def _build_specification(payload: dict[str, Any]) -> Workbook:
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    _key_values(summary, [
        ("product_name", payload.get("product_name")), ("status", payload.get("status")),
        ("target_extract_yield", payload.get("target_extract_yield")), ("selection_logic", payload.get("selection_logic")),
    ], "Standardized extract specification")
    markers = payload.get("markers") or []
    marker_fields = [
        "compound_name", "role", "recommended_min_fraction", "recommended_max_fraction", "analytical_method",
        "target_route", "target_function_or_claim", "route_specific_efficacy_score", "route_specific_safety_score",
        "efficacy_marker_suitability", "quality_control_marker_suitability", "analytical_marker_suitability",
        "identity_marker_suitability", "safety_marker_requirement", "batch_stability", "selection_basis", "limitations",
    ]
    _write_table(wb.create_sheet("Markers"), markers, marker_fields, "Selected marker combination")
    assessments = payload.get("marker_assessments") or []
    assessment_fields = [
        "compound_name", "overall_rank", "present_in_target", "best_mass_fraction", "analytical_methods",
        "chemical_identifier_available", "reference_standard_available", "reference_standard_supplier",
        "reference_standard_grade", "reference_standard_source", "batch_stability", "target_route",
        "target_function_or_claim", "route_specific_efficacy_score", "route_specific_safety_score",
        "efficacy_marker_suitability", "quality_control_marker_suitability", "analytical_marker_suitability",
        "identity_marker_suitability", "safety_marker_requirement", "limitations",
    ]
    _write_table(wb.create_sheet("Assessments"), assessments, assessment_fields, "Marker suitability assessments")
    _write_table(wb.create_sheet("Quality Controls"), [{"control": item} for item in payload.get("basic_quality_controls") or []], ["control"], "Basic quality controls")
    return wb


def _scenario_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scenario in payload.get("scenarios") or []:
        rows.append({
            "scenario": scenario.get("scenario"), "raw_material_required_kg": scenario.get("raw_material_required_kg"),
            "gross_output_before_batch_failure_kg": scenario.get("gross_output_before_batch_failure_kg"),
            "saleable_output_kg": scenario.get("mass_balance", {}).get("saleable_output_kg"),
            "total_batches": scenario.get("total_batches"), "labor_hours": scenario.get("labor_hours"),
            "marker_required_kg": scenario.get("marker_required_kg"), "marker_recovered_kg": scenario.get("marker_recovered_kg"),
            "mass_balance_passes": scenario.get("mass_balance", {}).get("passes"), "total_cost": scenario.get("total_cost"),
            "cost_per_kg": scenario.get("cost_per_kg"),
        })
    return rows


def _build_mass_balance(payload: dict[str, Any]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Mass Balance"
    rows = _scenario_rows(payload)
    fields = ["scenario", "raw_material_required_kg", "gross_output_before_batch_failure_kg", "saleable_output_kg", "total_batches", "labor_hours", "marker_required_kg", "marker_recovered_kg", "mass_balance_passes"]
    _write_table(ws, rows, fields, "Mass balance and production load")
    equipment = payload.get("equipment_requirements") or []
    equipment_fields = sorted({key for row in equipment for key in row}) or ["equipment"]
    _write_table(wb.create_sheet("Equipment"), equipment, equipment_fields, "Principal equipment requirements")
    _write_table(wb.create_sheet("Parameters"), payload.get("parameter_ledger") or [], ["parameter", "value", "source_category", "source_title", "source_url", "parameter_date", "currency", "region"], "Parameter provenance")
    return wb


def _build_cost_model(payload: dict[str, Any]) -> Workbook:
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    scenario_rows = _scenario_rows(payload)
    _write_table(summary, scenario_rows, ["scenario", "total_cost", "cost_per_kg", "raw_material_required_kg", "total_batches", "mass_balance_passes"], "Preliminary production economics")
    _add_bar_chart(summary, min_row=4, max_row=len(scenario_rows) + 3, category_col=1, data_col=3, title="Cost per kg by scenario", anchor="H3")
    costs = []
    for scenario in payload.get("scenarios") or []:
        for category, amount in (scenario.get("cost_breakdown") or {}).items():
            costs.append({"scenario": scenario.get("scenario"), "cost_category": category, "amount": amount})
    _write_table(wb.create_sheet("Cost Breakdown"), costs, ["scenario", "cost_category", "amount"], "Cost breakdown")
    _write_table(wb.create_sheet("Sensitivity"), payload.get("key_cost_parameters") or [], ["parameter", "plus_10_percent_cost_per_kg_impact"], "Sensitivity analysis")
    _write_table(wb.create_sheet("Parameters"), payload.get("parameter_ledger") or [], ["parameter", "value", "source_category", "source_title", "source_url", "parameter_date", "currency", "region"], "Parameter provenance")
    checks = [
        {"check": "estimate_status", "actual": payload.get("estimate_status"), "expected": "decision_grade or explicitly qualified", "status": "OK" if payload.get("estimate_status") in {"decision_grade", "pre_feasibility_estimate", "information_insufficient"} else "FAIL"},
        {"check": "all_mass_balances", "actual": all(row.get("mass_balance_passes") for row in scenario_rows), "expected": True, "status": "OK" if scenario_rows and all(row.get("mass_balance_passes") for row in scenario_rows) else "FAIL"},
        {"check": "decision_grade_gaps", "actual": payload.get("decision_grade_gaps"), "expected": "empty only for decision_grade", "status": "OK" if payload.get("estimate_status") != "decision_grade" or not payload.get("decision_grade_gaps") else "FAIL"},
    ]
    checks_ws = wb.create_sheet("Checks")
    _write_table(checks_ws, checks, ["check", "actual", "expected", "status"], "Model checks")
    for row in range(4, len(checks) + 4):
        fill = GREEN if checks_ws.cell(row, 4).value == "OK" else RED
        checks_ws.cell(row, 4).fill = PatternFill("solid", fgColor=fill)
    return wb


def build_workbook(kind: str, payload: dict[str, Any], output: Path) -> None:
    builders = {
        "ranking": _build_ranking,
        "specification": _build_specification,
        "mass_balance": _build_mass_balance,
        "cost_model": _build_cost_model,
    }
    if kind not in builders:
        raise QMarkerError(f"Unknown workbook kind: {kind}")
    output.parent.mkdir(parents=True, exist_ok=True)
    workbook = builders[kind](payload)
    workbook.save(output)
    workbook.close()
    try:
        verified = load_workbook(output, read_only=True, data_only=False)
        if not verified.sheetnames:
            raise QMarkerError(f"Workbook has no worksheets: {output}")
        verified.close()
    except Exception as exc:
        raise QMarkerError(f"Generated workbook failed openpyxl verification: {output}: {exc}") from exc
