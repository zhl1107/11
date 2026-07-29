from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key
from .evidence_attribution import canonical_compound_key
from .content_evidence import load_content_evidence
from .deep_research import audit_research, load_appraised_evidence
from .input_parser import load_project, record_list
from .health_functions import function_for_row, load_function_matrices, load_research_scope
from .risk_and_judgement import build_judgement, build_risk_register
from .report_context import (
    build_project_common_gaps,
    build_report_status,
    project_display_name,
    project_download_filename,
)
from .scoring import SCORE_FIELDS, load_ranking
from .utils import json_default, load_yaml, resolve_config, slugify, write_text
from .web_access import web_access_status


def _commercial_records(rows: list[dict[str, Any]], compound_name: str) -> list[dict[str, Any]]:
    return [row for row in rows if name_key(row.get("compound_name")) == name_key(compound_name)]


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _compound_report_directory(project: Path, compound_name: str, rank: int) -> Path:
    expected = project / "outputs" / "compounds" / f"{rank:03d}_{slugify(compound_name)}"
    if expected.exists():
        return expected
    for identity_path in (project / "outputs" / "compounds").glob("*/identity.json"):
        identity = _read_json(identity_path)
        if name_key(identity.get("canonical_name")) == name_key(compound_name):
            return identity_path.parent
    return expected


ECONOMICS_PARAMETER_LABELS = {
    "target_output_kg": "目标标准化提取物产量",
    "raw_marker_content_fraction": "原料中目标标志物含量",
    "raw_material_price_per_kg": "原料采购单价",
    "crude_extract_yield": "粗提取率",
    "concentration_drying_yield": "浓缩与干燥收率",
    "total_extract_yield": "标准化提取物总收率",
    "marker_recovery": "目标标志物回收率",
    "target_marker_content_fraction": "成品中目标标志物规格",
    "batch_raw_capacity_kg": "单批原料处理能力",
    "batch_time_hours": "单批生产时间",
    "personnel_count": "生产人员数量",
    "labor_rate_per_hour": "人工小时成本",
    "solvent_l_per_kg_raw": "单位原料溶剂用量",
    "solvent_price_per_l": "溶剂采购单价",
    "solvent_recovery_fraction": "溶剂回收率",
    "water_m3_per_kg_raw": "单位原料用水量",
    "water_price_per_m3": "工业用水单价",
    "electricity_kwh_per_kg_raw": "单位原料用电量",
    "electricity_price_per_kwh": "工业用电单价",
    "steam_kg_per_kg_raw": "单位原料蒸汽用量",
    "steam_price_per_kg": "蒸汽单价",
    "testing_cost_total": "整批检测与质量控制费用",
    "packaging_cost_per_kg_output": "单位成品包装费用",
    "environmental_cost_per_kg_raw": "单位原料环保处理费用",
    "equipment_depreciation_total": "设备折旧费用",
    "maintenance_cleaning_total": "维护与清洗费用",
    "qa_qc_labor_total": "质量保证与质量控制人工",
    "batch_failure_fraction": "批次失败或不合格率",
    "storage_transport_total": "仓储与运输费用",
    "efficacy_safety_regulatory_testing_total": "功效、安全与法规测试费用",
}


ECONOMICS_GAP_GROUPS = (
    (
        "原料与成品规格",
        "决定原料需求量、标志物质量守恒和目标规格是否可实现。",
        {
            "raw_marker_content_fraction",
            "raw_material_price_per_kg",
            "target_marker_content_fraction",
        },
    ),
    (
        "提取与回收工艺",
        "决定从原料到成品的真实收率和标志物保留情况。",
        {
            "crude_extract_yield",
            "concentration_drying_yield",
            "total_extract_yield",
            "marker_recovery",
        },
    ),
    (
        "产能与生产节拍",
        "用于计算批次数、设备占用时间和生产周期。",
        {"batch_raw_capacity_kg", "batch_time_hours"},
    ),
    (
        "人员与人工",
        "用于估算生产、质量保证和质量控制工时。",
        {"personnel_count", "labor_rate_per_hour", "qa_qc_labor_total"},
    ),
    (
        "溶剂与回收",
        "用于估算溶剂净消耗、采购成本和回收收益。",
        {"solvent_l_per_kg_raw", "solvent_price_per_l", "solvent_recovery_fraction"},
    ),
    (
        "水、电与蒸汽",
        "用于估算主要公用工程消耗和当地能源成本。",
        {
            "water_m3_per_kg_raw",
            "water_price_per_m3",
            "electricity_kwh_per_kg_raw",
            "electricity_price_per_kwh",
            "steam_kg_per_kg_raw",
            "steam_price_per_kg",
        },
    ),
    (
        "检测、包装与环保",
        "用于覆盖放行检测、包装和废水废渣处理等必要费用。",
        {
            "testing_cost_total",
            "packaging_cost_per_kg_output",
            "environmental_cost_per_kg_raw",
            "efficacy_safety_regulatory_testing_total",
        },
    ),
)


def _public_economics(economics: dict[str, Any]) -> dict[str, Any]:
    result = dict(economics or {})
    missing = {str(item) for item in result.pop("missing_parameters", [])}
    result["missing_information_groups"] = [
        {
            "title": title,
            "why_it_matters": explanation,
            "items": [
                ECONOMICS_PARAMETER_LABELS[item]
                for item in sorted(parameters & missing)
                if item in ECONOMICS_PARAMETER_LABELS
            ],
        }
        for title, explanation, parameters in ECONOMICS_GAP_GROUPS
        if parameters & missing
    ]
    ledger = []
    for row in result.get("parameter_ledger", []):
        public_row = dict(row)
        parameter = str(public_row.pop("parameter", ""))
        public_row["parameter_label"] = ECONOMICS_PARAMETER_LABELS.get(
            parameter, parameter.replace("_", " ")
        )
        ledger.append(public_row)
    result["parameter_ledger"] = ledger
    scenarios = []
    for row in result.get("scenarios", []):
        public_row = dict(row)
        public_row.pop("parameters", None)
        scenarios.append(public_row)
    result["scenarios"] = scenarios
    key_cost_parameters = []
    for row in result.get("key_cost_parameters", []):
        public_row = dict(row)
        parameter = str(public_row.pop("parameter", ""))
        public_row["parameter_label"] = ECONOMICS_PARAMETER_LABELS.get(
            parameter, parameter.replace("_", " ")
        )
        key_cost_parameters.append(public_row)
    result["key_cost_parameters"] = key_cost_parameters
    return result


def _health_function_summary(
    compounds: list[dict[str, Any]],
    scope: dict[str, Any],
    studies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    definitions = scope.get("functions") or []
    result: list[dict[str, Any]] = []
    for index, definition in enumerate(definitions, start=1):
        function_id = str(definition.get("function_id") or f"HF{index:02d}")
        official_name = str(definition.get("official_function_name") or "")
        candidate_results = []
        for compound in compounds:
            row = next(
                (
                    item
                    for item in compound.get("health_function_matrix", [])
                    if str(item.get("function_id")) == function_id
                ),
                {},
            )
            candidate_results.append(
                {
                    "compound_name": compound["name"],
                    "rank": compound.get("score", {}).get("rank"),
                    "research_potential_level": row.get(
                        "research_potential_level", "not_yet_researched"
                    ),
                    "research_potential_score": row.get(
                        "research_potential_score", 0
                    ),
                    "evidence_stage": row.get("evidence_stage", "not_available"),
                    "evidence_consistency": row.get(
                        "evidence_consistency", "insufficient_evidence"
                    ),
                    "compound_direct_support": row.get(
                        "compound_direct_support", False
                    ),
                    "compound_specific_secondary_support": row.get(
                        "compound_specific_secondary_support", False
                    ),
                    "extract_level_support": row.get(
                        "extract_level_support", False
                    ),
                    "class_level_support": row.get(
                        "class_level_support", False
                    ),
                    "mechanism_support": row.get("mechanism_support", False),
                    "direct_compound_studies": row.get(
                        "direct_compound_studies", 0
                    ),
                    "extract_background_studies": row.get(
                        "extract_background_studies", 0
                    ),
                    "class_background_studies": row.get(
                        "class_background_studies", 0
                    ),
                    "mechanism_only_studies": row.get(
                        "mechanism_only_studies", 0
                    ),
                    "misattributed_records_removed": row.get(
                        "misattributed_records_removed", 0
                    ),
                    "positive_evidence_count": row.get(
                        "positive_evidence_count", 0
                    ),
                    "null_evidence_count": row.get("null_evidence_count", 0),
                    "negative_evidence_count": row.get(
                        "negative_evidence_count", 0
                    ),
                    "contradictory_evidence_count": row.get(
                        "contradictory_evidence_count", 0
                    ),
                    "highest_evidence_level": row.get(
                        "highest_evidence_level", "information_missing"
                    ),
                    "research_rationale": row.get("research_rationale") or "",
                    "key_findings": row.get("key_findings") or [],
                    "key_sources": row.get("key_sources") or [],
                    "main_uncertainties": row.get("main_uncertainties") or [],
                    "recommended_next_experiment": row.get(
                        "recommended_next_experiment"
                    )
                    or "",
                    "recommended_experiment_design": row.get(
                        "recommended_experiment_design"
                    )
                    or {},
                }
            )
        states = [
            row["research_potential_level"] for row in candidate_results
        ]
        project_evidence = [
            row
            for row in studies
            if str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
            and (function_for_row(row, scope) or {}).get("function_id") == function_id
        ]
        result.append(
            {
                "number": index,
                "function_id": function_id,
                "official_function_name": official_name,
                "high_or_promising_candidates": sum(
                    state in {"high_priority", "promising"} for state in states
                ),
                "early_signal_candidates": sum(
                    state == "early_signal" for state in states
                ),
                "not_yet_searched": sum(
                    state == "not_yet_researched" for state in states
                ),
                "candidate_results": candidate_results,
                "extract_level_evidence": project_evidence,
            }
        )
    return result


def _source_catalog(payload: dict[str, Any]) -> list[dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}

    def add(url: Any, title: Any, source_type: str) -> None:
        url_text = str(url or "").strip()
        if url_text.lower().startswith("doi:"):
            url_text = "https://doi.org/" + url_text[4:].lstrip("/")
        if not url_text.startswith(("https://", "http://")):
            return
        catalog.setdefault(
            url_text,
            {"url": url_text, "title": str(title or url_text), "source_type": source_type},
        )

    for row in payload.get("studies", []):
        add(row.get("url"), row.get("citation") or row.get("study_id"), str(row.get("evidence_level") or "study"))
    for compound in payload.get("compounds", []):
        for url in compound.get("identity", {}).get("source_refs", []):
            add(url, f"{compound['name']} identity source", "candidate_source")
        for group, source_type in (("content", "content_evidence"), ("activities", "activity_evidence"), ("commercial", "commercial_evidence")):
            for row in compound.get(group, []):
                add(row.get("source_id") or row.get("source_url"), row.get("citation") or row.get("summary") or row.get("finding"), source_type)
        for row in compound.get("health_function_matrix", []):
            for url in row.get("key_sources", []):
                add(url, f"{compound['name']} · {row.get('official_function_name')}", "health_function_evidence")
    return list(catalog.values())


def build_report_payload(project: str | Path, summary: dict[str, Any]) -> dict[str, Any]:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    config = load_yaml(resolve_config(project_path, "reporting.yaml"))
    max_candidates = int((config.get("html") or {}).get("max_candidates", 100))
    ranking = load_ranking(project_path)[:max_candidates]
    candidates = load_candidates(project_path)
    candidate_map = {name_key(row.get("canonical_name")): row for row in candidates}
    all_content = load_content_evidence(project_path)
    all_activities = load_activity_evidence(project_path)
    all_commercial = record_list(context["inputs"].get("commercial_evidence"))
    all_studies = load_appraised_evidence(project_path)
    scope = load_research_scope(project_path)
    all_studies = [
        row
        for row in all_studies
        if row.get("domain") != "efficacy" or function_for_row(row, scope) is not None
    ]
    function_matrices = load_function_matrices(project_path)
    from .evidence_reporting import generate_evidence_complete_artifacts

    evidence_complete = generate_evidence_complete_artifacts(project_path)
    report_status = summary.get("report_status") or build_report_status(project_path)
    search_log = record_list(context["inputs"].get("search_log"))
    compounds: list[dict[str, Any]] = []
    for score in ranking:
        name = str(score.get("canonical_name"))
        candidate = candidate_map.get(name_key(name), {"canonical_name": name, "aliases": []})
        keys = {name_key(name), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        content = [row for row in all_content if row.get("compound_key") in keys]
        activities = [
            row
            for row in activity_for_candidate(candidate, all_activities)
            if str(row.get("topic") or "").lower() == "safety"
            or function_for_row(row, scope) is not None
        ]
        commercial = _commercial_records(all_commercial, name)
        studies = [
            row
            for row in all_studies
            if canonical_compound_key(row.get("compound_name"))
            == canonical_compound_key(name)
            or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
        ]
        compound_dir = _compound_report_directory(
            project_path, name, int(score.get("rank") or 0)
        )
        compounds.append(
            {
                "name": name,
                "identity": candidate,
                "score": score,
                "content": content,
                "activities": activities,
                "commercial": commercial,
                "studies": studies,
                "health_function_matrix": function_matrices.get(name, []),
                "risks": build_risk_register(candidate, score, content, activities, commercial),
                "judgement": build_judgement(
                    candidate, score, content, activities, commercial, studies
                ),
                "validation": _read_json(compound_dir / "validation.json"),
                "claims": [
                    claim
                    for claim in evidence_complete["claims"]
                    if name_key(claim.get("compound_name")) == name_key(name)
                ],
            }
        )
    payload = {
        "schema_version": 2,
        "generated_from": "source-bearing project inputs",
        "reporting": config,
        "project": context["manifest"],
        "report_identity": {
            "display_name": project_display_name(project_path),
            "download_filename": project_download_filename(project_path),
        },
        "report_status": report_status,
        "project_common_gaps": build_project_common_gaps(project_path, summary),
        "ranking": ranking,
        "research_potential_ranking": ranking,
        "qmarker_suitability_ranking": sorted(
            ranking,
            key=lambda row: -float(row.get("qmarker_suitability_score") or 0),
        ),
        "product_development_readiness_ranking": sorted(
            ranking,
            key=lambda row: -float(
                row.get("product_development_readiness_score") or 0
            ),
        ),
        "compounds": compounds,
        "studies": all_studies,
        "health_function_matrices": function_matrices,
        "evidence_audit": audit_research(project_path),
        "route": summary.get("route") or {},
        "specification": summary.get("specification") or {},
        "economics": _public_economics(summary.get("economics") or {}),
        "project_judgement": summary.get("project_judgement")
        or _read_json(project_path / "outputs" / "final_judgement.json"),
        "search_log": search_log,
        "web_access": web_access_status(project_path),
        "claims": evidence_complete["claims"],
        "key_experimental_data": evidence_complete["key_experimental_data"],
        "commercial_research": evidence_complete["commercial_research"],
        "research_relevance_scan": evidence_complete["research_relevance_scan"],
        "evidence_attribution_audit": evidence_complete[
            "evidence_attribution_audit"
        ],
    }
    payload["health_functions"] = _health_function_summary(compounds, scope, all_studies)
    payload["sources"] = _source_catalog(payload)
    return payload


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='14' fill='%230f766e'/%3E%3Cpath d='M9 17c7-8 14-7 14-7-1 9-7 13-14 7Z' fill='white'/%3E%3C/svg%3E">
<title>__TITLE__ · QMarker Research</title>
<style>
:root{--bg:#f4f7fb;--panel:#fff;--text:#172033;--muted:#64748b;--line:#dce4ef;--brand:#0f766e;--brand2:#2563eb;--warn:#c2410c;--bad:#b91c1c;--good:#15803d;--shadow:0 10px 28px rgba(31,45,61,.08)}
[data-theme="dark"]{--bg:#0b1220;--panel:#111c2e;--text:#e5edf8;--muted:#9aabc2;--line:#25344b;--brand:#2dd4bf;--brand2:#60a5fa;--warn:#fb923c;--bad:#f87171;--good:#4ade80;--shadow:none}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.55 Inter,ui-sans-serif,system-ui,"Microsoft YaHei",sans-serif}button,input,select{font:inherit}.app{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}.sidebar{position:sticky;top:0;height:100vh;padding:24px 18px;background:#0c2631;color:#e8fbf8;overflow:auto}.brand{font-size:18px;font-weight:800;letter-spacing:.02em}.brand small{display:block;margin-top:5px;color:#99c8c2;font-size:11px;font-weight:500}.nav{display:grid;gap:5px;margin-top:26px}.nav button{display:flex;gap:10px;align-items:center;width:100%;padding:10px 12px;border:0;border-radius:10px;color:#c9e4e0;background:transparent;text-align:left;cursor:pointer}.nav button:hover,.nav button.active{color:#fff;background:rgba(255,255,255,.11)}.nav svg{width:17px;height:17px}.sidebar-note{margin-top:24px;padding:12px;border:1px solid rgba(255,255,255,.13);border-radius:12px;color:#a9cbc7;font-size:11px}.main{min-width:0}.topbar{position:sticky;top:0;z-index:20;display:flex;justify-content:flex-end;gap:8px;padding:12px 28px;background:color-mix(in srgb,var(--bg) 90%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}.btn{border:1px solid var(--line);border-radius:9px;padding:8px 11px;background:var(--panel);color:var(--text);cursor:pointer}.btn:hover{border-color:var(--brand)}main{max-width:1440px;margin:auto;padding:10px 30px 70px}.hero{padding:34px 0 18px}.eyebrow{color:var(--brand);font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.12em}.hero h1{max-width:920px;margin:8px 0 10px;font-size:clamp(28px,4vw,48px);line-height:1.08}.hero p{max-width:920px;margin:0;color:var(--muted);font-size:15px}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:20px 0}.metric,.panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow)}.metric{display:flex;gap:12px;align-items:center;padding:18px}.metric-icon{display:grid;place-items:center;width:42px;height:42px;border-radius:12px;background:color-mix(in srgb,var(--brand) 13%,transparent);color:var(--brand)}.metric-icon svg{width:22px}.metric strong{display:block;font-size:22px}.metric span{color:var(--muted);font-size:11px}.section{scroll-margin-top:75px;margin-top:22px}.section-head{display:flex;justify-content:space-between;gap:14px;align-items:end;margin:0 2px 11px}.section h2{margin:0;font-size:21px}.section-head p{margin:0;color:var(--muted);font-size:12px}.grid-2{display:grid;grid-template-columns:1.15fr .85fr;gap:15px}.panel{padding:18px;min-width:0}.panel h3{margin:0 0 12px;font-size:15px}.chart{min-height:280px;overflow:auto}.chart svg{width:100%;height:auto;min-width:520px}.controls{display:flex;flex-wrap:wrap;gap:9px;margin-bottom:12px}.controls input,.controls select{min-height:38px;border:1px solid var(--line);border-radius:9px;padding:7px 10px;background:var(--panel);color:var(--text)}.controls input{min-width:230px;flex:1}.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:12px}table{width:100%;border-collapse:collapse}th,td{padding:10px 11px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{position:sticky;top:0;background:var(--panel);color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.05em}tbody tr{cursor:pointer}tbody tr:hover{background:color-mix(in srgb,var(--brand) 7%,transparent)}.score{font-weight:800;color:var(--brand)}.pill{display:inline-block;padding:3px 8px;border-radius:999px;background:color-mix(in srgb,var(--brand2) 11%,transparent);color:var(--brand2);font-size:11px}.pill.good{color:var(--good);background:color-mix(in srgb,var(--good) 12%,transparent)}.pill.bad{color:var(--bad);background:color-mix(in srgb,var(--bad) 12%,transparent)}.detail-title{display:flex;justify-content:space-between;gap:12px;align-items:start}.detail-title h3{font-size:20px}.tabs{display:flex;flex-wrap:wrap;gap:5px;margin:14px 0;border-bottom:1px solid var(--line)}.tabs button{border:0;border-bottom:2px solid transparent;padding:8px 10px;background:none;color:var(--muted);cursor:pointer}.tabs button.active{border-color:var(--brand);color:var(--brand);font-weight:700}.tab-panel{display:none}.tab-panel.active{display:block}.kv{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}.kv div,.gate{padding:10px;border:1px solid var(--line);border-radius:10px}.kv small{display:block;color:var(--muted)}.bar-row{display:grid;grid-template-columns:minmax(125px,1.1fr) 3fr 52px;align-items:center;gap:9px;margin:8px 0}.bar-track{height:11px;background:var(--line);border-radius:99px;overflow:hidden}.bar-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,var(--brand),var(--brand2))}.study{margin:9px 0;border:1px solid var(--line);border-radius:12px;background:var(--panel)}.study summary{padding:12px;cursor:pointer;font-weight:700}.study-body{padding:0 12px 13px;color:var(--text)}.study-body p{margin:7px 0}.citation{font-size:12px;color:var(--brand2);text-decoration:none}.citation:hover{text-decoration:underline}.muted{color:var(--muted)}.callout{padding:12px 14px;border-left:4px solid var(--warn);border-radius:8px;background:color-mix(in srgb,var(--warn) 8%,transparent)}.gate-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.gate{display:flex;justify-content:space-between;gap:10px}.status-dot{width:10px;height:10px;border-radius:50%;background:var(--bad);margin-top:5px}.status-dot.pass{background:var(--good)}.source-list{display:grid;gap:8px}.source-row{padding:10px;border-bottom:1px solid var(--line)}.source-row a{color:var(--brand2);word-break:break-all}.empty{padding:30px;text-align:center;color:var(--muted)}.footer{margin-top:38px;padding:20px 0;border-top:1px solid var(--line);color:var(--muted);font-size:11px}.report-document{max-height:68vh;overflow:auto;padding:18px;border:1px solid var(--line);border-radius:12px;background:color-mix(in srgb,var(--bg) 58%,var(--panel));white-space:pre-wrap;word-break:break-word;font:13px/1.75 ui-monospace,SFMono-Regular,Consolas,"Microsoft YaHei",monospace}.score-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin:12px 0}.score-item{padding:11px;border:1px solid var(--line);border-radius:10px}.score-item header{display:flex;justify-content:space-between;gap:8px}.score-item .bar-track{margin-top:7px}.detail-card{padding:13px;margin:9px 0;border:1px solid var(--line);border-radius:12px}.detail-card h4{margin:0 0 7px}.detail-card p{margin:6px 0}.report-table{font-size:12px}.report-table th{position:static}.report-table tbody tr{cursor:default}.state-true{color:var(--good);font-weight:700}.state-false{color:var(--bad);font-weight:700}.state-unknown{color:var(--warn);font-weight:700}.decision-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.decision-card{padding:15px;border:1px solid var(--line);border-radius:12px}.decision-card small{display:block;color:var(--muted)}.decision-card strong{display:block;margin-top:5px;font-size:17px}.subtabs{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:10px}.subtabs button{padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel);color:var(--text);cursor:pointer}.subtabs button.active{border-color:var(--brand);color:var(--brand);font-weight:700}.claim-source{margin-top:7px;padding-top:7px;border-top:1px dashed var(--line)}
@media(max-width:980px){.app{grid-template-columns:1fr}.sidebar{position:static;height:auto}.nav{grid-template-columns:repeat(3,1fr)}.sidebar-note{display:none}.metrics{grid-template-columns:repeat(2,1fr)}.grid-2{grid-template-columns:1fr}.topbar{top:0}.kv{grid-template-columns:1fr 1fr}}
@media(max-width:600px){main{padding:8px 14px 50px}.metrics{grid-template-columns:1fr}.nav{grid-template-columns:1fr 1fr}.gate-grid,.kv{grid-template-columns:1fr}.section-head{display:block}}
@media print{.sidebar,.topbar,.controls{display:none!important}.app{display:block}main{max-width:none;padding:0}.panel,.metric{box-shadow:none;break-inside:avoid}.section{break-before:auto}.study{break-inside:avoid}}
</style>
</head>
<body>
<div class="app">
<aside class="sidebar"><div class="brand">QMarker Research<small>Auditable interactive report</small></div><nav class="nav" id="nav"></nav><div class="sidebar-note">所有事实性结论必须来自嵌入的项目证据。图表用于比较与导航，不提高证据等级。</div></aside>
<div class="main"><div class="topbar"><button class="btn" id="theme-btn">切换主题</button><button class="btn" id="download-btn">下载数据</button><button class="btn" onclick="window.print()">打印 / PDF</button></div>
<main>
<header class="hero" id="overview"><div class="eyebrow">Plant extract decision support</div><h1 id="report-title"></h1><p id="project-scope"></p></header>
<div class="metrics" id="metrics"></div>
<section class="section" id="decision"><div class="section-head"><div><h2>项目结论与完整报告</h2><p>先看独立审判、联网和证据边界，再按需展开完整项目报告与检索日志。</p></div></div><div class="panel"><div id="project-decision"></div><div class="tabs" id="project-tabs"><button class="active" data-project-tab="judgement">项目审判</button><button data-project-tab="report">完整项目报告</button><button data-project-tab="route-report">路线报告</button><button data-project-tab="search-log">检索日志</button></div><div class="tab-panel active" data-project-panel="judgement" id="project-judgement-detail"></div><div class="tab-panel" data-project-panel="report"><pre class="report-document" id="project-report-document"></pre></div><div class="tab-panel" data-project-panel="route-report"><pre class="report-document" id="route-report-document"></pre></div><div class="tab-panel" data-project-panel="search-log" id="search-log-detail"></div></div></section>
<section class="section" id="ranking"><div class="section-head"><div><h2>候选排序与评分轮廓</h2><p>加权分与证据置信度分开呈现；点击候选可查看详细证据。</p></div></div><div class="grid-2"><div class="panel"><h3>综合排名</h3><div class="chart" id="ranking-chart"></div></div><div class="panel"><h3>六维评分</h3><div class="controls"><select id="radar-select" aria-label="选择候选成分"></select></div><div class="chart" id="radar-chart"></div></div></div></section>
<section class="section" id="candidates"><div class="section-head"><div><h2>候选成分详情</h2><p>支持搜索、建议筛选、联动图表及多页签详细查看。</p></div></div><div class="panel"><div class="controls"><input id="candidate-search" placeholder="搜索名称、别名、CAS 或类别"><select id="recommendation-filter"><option value="">全部建议</option></select></div><div class="table-wrap"><table><thead><tr><th>排名</th><th>候选</th><th>综合分</th><th>置信度</th><th>建议</th><th>证据记录</th></tr></thead><tbody id="candidate-rows"></tbody></table></div></div><div class="panel" id="candidate-detail" style="margin-top:15px"></div></section>
<section class="section" id="evidence"><div class="section-head"><div><h2>证据审阅台</h2><p>筛选研究领域与评价状态；展开记录查看设计、结果、局限和句后来源。</p></div></div><div class="grid-2"><div class="panel"><h3>证据域覆盖</h3><div class="chart" id="evidence-chart"></div></div><div class="panel"><h3>证据成熟度</h3><div id="evidence-summary"></div></div></div><div class="panel" style="margin-top:15px"><div class="controls"><input id="evidence-search" placeholder="搜索研究、结果、结论或成分"><select id="domain-filter"><option value="">全部领域</option></select><select id="status-filter"><option value="">全部评价状态</option></select></div><div id="study-list"></div></div></section>
<section class="section" id="content"><div class="section-head"><div><h2>含量与质量标志物证据</h2><p>仅绝对质量含量进入数值图；相对峰面积保留审计但不参与物料计算。</p></div></div><div class="grid-2"><div class="panel"><h3>可比较质量分数</h3><div class="chart" id="content-chart"></div></div><div class="panel"><h3>标准化提取物建议</h3><div id="specification"></div></div></div></section>
<section class="section" id="route"><div class="section-head"><div><h2>商业化路线门控</h2><p>允许功能配置、证据、安全、标准化和商业意义分别审查；每个门槛附证据来源。</p></div></div><div class="grid-2"><div class="panel"><h3>保健食品路线</h3><div class="gate-grid" id="health-gates"></div></div><div class="panel"><h3>化妆品路线</h3><div class="gate-grid" id="cosmetic-gates"></div></div></div><div class="panel" style="margin-top:15px"><h3>路线判断详情</h3><div id="route-detail"></div></div></section>
<section class="section" id="economics"><div class="section-head"><div><h2>生产与成本情景</h2><p>保守、基准和乐观情景；可展开物料、成本构成、参数来源和敏感性。</p></div></div><div class="grid-2"><div class="panel"><h3>每 kg 成本</h3><div class="chart" id="economics-chart"></div></div><div class="panel"><h3>物料、批次与敏感参数</h3><div id="economics-detail"></div></div></div><div class="panel" style="margin-top:15px"><h3>成本模型明细</h3><div id="economics-full-detail"></div></div></section>
<section class="section" id="sources"><div class="section-head"><div><h2>主要参考来源</h2><p>正文证据卡片已句后标注；此处用于全集核查与跳转。</p></div></div><div class="panel"><div class="controls"><input id="source-search" placeholder="搜索标题、网址或来源类型"></div><div class="source-list" id="source-list"></div></div></section>
<footer class="footer">QMarker Research Skill · 预可行性与决策支持输出，不替代法规、临床、安全、专利自由实施或工程定案。</footer>
</main></div></div>
<script id="report-data" type="application/json">__REPORT_JSON__</script>
<script>
const DATA=JSON.parse(document.getElementById('report-data').textContent);const NS='http://www.w3.org/2000/svg';let selected=DATA.compounds[0]?.name||'';
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];const esc=v=>String(v??'信息不足').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const safeUrl=u=>/^https?:\/\//i.test(String(u||''))?String(u):'';const cite=r=>{const u=safeUrl(r.url||r.source_id||r.source_url),t=esc(r.citation||r.study_id||r.source_id||'来源');return u?` <a class="citation" href="${esc(u)}" target="_blank" rel="noopener">[${t}]</a>`:` <span class="muted">[来源未提供]</span>`};
const icon=n=>({overview:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M4 19V9m6 10V5m6 14v-7m4 7H2"/></svg>',candidates:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="9" cy="8" r="3"/><path d="M3 20c0-4 2-6 6-6s6 2 6 6M17 5h4m-2-2v4"/></svg>',evidence:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h5"/></svg>',content:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M9 3h6v5l4 9a3 3 0 0 1-3 4H8a3 3 0 0 1-3-4l4-9zM7 15h10"/></svg>',route:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M5 20V7m0 0 4 4M5 7l4-4m10 17V7m0 0-4 4m4-4-4-4"/></svg>',economics:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="9"/><path d="M15 8.5c-.7-.7-1.5-1-3-1-2 0-3 .8-3 2s1 2 3 2 3 .8 3 2-1 2-3 2c-1.5 0-2.4-.3-3-1M12 5v14"/></svg>',sources:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1m3 6a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/></svg>'})[n]||'';
const navItems=[['overview','总览'],['decision','项目完整报告'],['ranking','评分可视化'],['candidates','候选详情'],['evidence','证据审阅'],['content','含量与标志物'],['route','商业路线'],['economics','生产成本'],['sources','参考来源']];
$('#nav').innerHTML=navItems.map(([id,label])=>`<button data-target="${id}">${icon(id==='ranking'?'overview':id)}<span>${label}</span></button>`).join('');$$('#nav button').forEach(b=>b.onclick=()=>document.getElementById(b.dataset.target).scrollIntoView());
const observer=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){$$('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.target===e.target.id))}}),{rootMargin:'-25% 0px -65%'});$$('.section,header').forEach(s=>observer.observe(s));
const project=DATA.project||{},plant=project.plant||{};$('#report-title').textContent=project.project_name||`${plant.name||'植物提取物'} QMarker 调研`;$('#project-scope').textContent=`植物：${plant.name||'信息不足'} ｜ 部位：${plant.part||'信息不足'} ｜ 提取：${plant.extraction_method||'信息不足'}。报告只呈现项目中可追溯的证据与明确标记的分析判断。`;
const audit=DATA.evidence_audit?.project||{},econ=DATA.economics||{};const metricData=[['candidates',DATA.ranking.length,'候选成分'],['evidence',audit.usable_records||0,'可用证据记录'],['overview',audit.coverage==null?'—':`${Math.round(audit.coverage*100)}%`,'证据域覆盖'],['economics',econ.estimate_status||'信息不足','经济模型状态']];$('#metrics').innerHTML=metricData.map(([i,v,l])=>`<div class="metric"><div class="metric-icon">${icon(i)}</div><div><strong>${esc(v)}</strong><span>${esc(l)}</span></div></div>`).join('');
function svgBox(w,h,label){const s=document.createElementNS(NS,'svg');s.setAttribute('viewBox',`0 0 ${w} ${h}`);s.setAttribute('role','img');s.setAttribute('aria-label',label);return s}function svgEl(tag,attrs={},text=''){const e=document.createElementNS(NS,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));if(text)e.textContent=text;return e}
function rankingChart(){const rows=DATA.ranking.slice(0,12),s=svgBox(760,Math.max(250,70+rows.length*34),'候选成分排名图');rows.forEach((r,i)=>{const y=28+i*34,v=Number(r.overall_score||0);s.append(svgEl('text',{x:4,y:y+15,'font-size':11,fill:'currentColor'},`${i+1}. ${String(r.canonical_name).slice(0,24)}`));s.append(svgEl('rect',{x:230,y,width:450,height:17,rx:8,fill:'var(--line)'}));const bar=svgEl('rect',{x:230,y,width:45*v,height:17,rx:8,fill:i===0?'var(--brand)':'var(--brand2)','data-name':r.canonical_name});bar.append(svgEl('title',{},`${r.canonical_name}: ${v.toFixed(3)}`));bar.style.cursor='pointer';bar.onclick=()=>selectCandidate(r.canonical_name,true);s.append(bar);s.append(svgEl('text',{x:700,y:y+14,'font-size':11,fill:'currentColor'},v.toFixed(2)))});$('#ranking-chart').replaceChildren(s)}
function radarChart(){const c=DATA.compounds.find(x=>x.name===selected)||DATA.compounds[0];if(!c)return;const fields=['plant_and_extract_evidence','content_and_marker_value','scientific_value','commercial_potential','development_feasibility','safety_and_regulatory_readiness'],labels=['植物证据','标志物价值','科研价值','商业潜力','开发可行性','安全法规'],s=svgBox(520,410,`${c.name}六维评分雷达图`),cx=260,cy=210,R=130,pts=[];[2,4,6,8,10].forEach(level=>{const ps=fields.map((_,i)=>{const a=-Math.PI/2+i*Math.PI*2/6;return`${cx+Math.cos(a)*R*level/10},${cy+Math.sin(a)*R*level/10}`}).join(' ');s.append(svgEl('polygon',{points:ps,fill:'none',stroke:'var(--line)'}))});fields.forEach((f,i)=>{const a=-Math.PI/2+i*Math.PI*2/6,x=cx+Math.cos(a)*R,y=cy+Math.sin(a)*R;s.append(svgEl('line',{x1:cx,y1:cy,x2:x,y2:y,stroke:'var(--line)'}));const lx=cx+Math.cos(a)*(R+42),ly=cy+Math.sin(a)*(R+42);s.append(svgEl('text',{x:lx,y:ly,'text-anchor':Math.abs(Math.cos(a))<.2?'middle':Math.cos(a)>0?'start':'end','font-size':11,fill:'currentColor'},labels[i]));const v=Number(c.score[f]||0);pts.push(`${cx+Math.cos(a)*R*v/10},${cy+Math.sin(a)*R*v/10}`)});s.append(svgEl('polygon',{points:pts.join(' '),fill:'var(--brand)','fill-opacity':.24,stroke:'var(--brand)','stroke-width':3}));$('#radar-chart').replaceChildren(s)}
function evidenceChart(){const counts=audit.domain_counts||{},items=Object.entries(counts),max=Math.max(1,...items.map(x=>Number(x[1]))),s=svgBox(700,Math.max(250,55+items.length*34),'证据域覆盖图');items.forEach(([k,v],i)=>{const y=18+i*34;s.append(svgEl('text',{x:5,y:y+15,'font-size':11,fill:'currentColor'},k));s.append(svgEl('rect',{x:190,y,width:430,height:17,rx:8,fill:'var(--line)'}));const b=svgEl('rect',{x:190,y,width:430*Number(v)/max,height:17,rx:8,fill:'var(--brand2)'});b.append(svgEl('title',{},`${k}: ${v}`));s.append(b);s.append(svgEl('text',{x:640,y:y+14,'font-size':11,fill:'currentColor'},String(v)))});$('#evidence-chart').replaceChildren(s)}
function economicsChart(){const rows=econ.scenarios||[];if(!rows.length){$('#economics-chart').innerHTML='<div class="empty">关键数据不足，未生成虚假精确成本图。</div>';return}const max=Math.max(...rows.map(r=>Number(r.cost_per_kg||0)),1),s=svgBox(680,330,'三种成本情景图');rows.forEach((r,i)=>{const x=90+i*190,h=220*Number(r.cost_per_kg||0)/max;s.append(svgEl('rect',{x,y:260-h,width:105,height:h,rx:9,fill:['var(--warn)','var(--brand2)','var(--good)'][i%3]}));s.append(svgEl('text',{x:x+52,y:286,'text-anchor':'middle','font-size':12,fill:'currentColor'},r.scenario));s.append(svgEl('text',{x:x+52,y:248-h,'text-anchor':'middle','font-size':11,fill:'currentColor'},Number(r.cost_per_kg).toFixed(2)))});$('#economics-chart').replaceChildren(s)}
function contentChart(){const rows=DATA.compounds.flatMap(c=>c.content.map(r=>({...r,_name:c.name}))).filter(r=>r.quantitative_mass_content&&r.mass_fraction!==''&&r.mass_fraction!=null).sort((a,b)=>Number(b.mass_fraction)-Number(a.mass_fraction)).slice(0,15);if(!rows.length){$('#content-chart').innerHTML='<div class="empty">没有可比较的绝对质量含量记录。</div>';return}const max=Math.max(...rows.map(r=>Number(r.mass_fraction)),1e-9),s=svgBox(760,60+rows.length*31,'绝对质量含量证据图');rows.forEach((r,i)=>{const y=16+i*31,v=Number(r.mass_fraction);s.append(svgEl('text',{x:3,y:y+13,'font-size':10,fill:'currentColor'},`${r._name} · ${r.matrix||'matrix missing'}`.slice(0,38)));s.append(svgEl('rect',{x:285,y,width:390,height:15,rx:7,fill:'var(--line)'}));const b=svgEl('rect',{x:285,y,width:390*v/max,height:15,rx:7,fill:'var(--brand)'});b.append(svgEl('title',{},`${r._name}: ${(v*100).toFixed(4)}% · ${r.source_id||'来源未提供'}`));s.append(b);s.append(svgEl('text',{x:690,y:y+12,'font-size':10,fill:'currentColor'},`${(v*100).toFixed(4)}%`))});$('#content-chart').replaceChildren(s)}
const radarSelect=$('#radar-select');radarSelect.innerHTML=DATA.compounds.map(c=>`<option>${esc(c.name)}</option>`).join('');radarSelect.onchange=()=>selectCandidate(radarSelect.value,false);
const recommendations=[...new Set(DATA.ranking.map(r=>r.recommendation).filter(Boolean))];$('#recommendation-filter').innerHTML+recommendations.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('');
function renderCandidates(){const q=$('#candidate-search').value.toLowerCase(),f=$('#recommendation-filter').value;const rows=DATA.compounds.filter(c=>{const hay=[c.name,c.identity.cas,c.identity.chemical_class,...(c.identity.aliases||[])].join(' ').toLowerCase();return(!q||hay.includes(q))&&(!f||c.score.recommendation===f)});$('#candidate-rows').innerHTML=rows.map(c=>`<tr data-name="${esc(c.name)}"><td>${esc(c.score.rank)}</td><td><strong>${esc(c.name)}</strong><br><span class="muted">${esc(c.identity.chemical_class||'类别不足')}</span></td><td class="score">${Number(c.score.overall_score||0).toFixed(3)}</td><td>${Math.round(Number(c.score.evidence_confidence||0)*100)}%</td><td><span class="pill">${esc(c.score.recommendation)}</span></td><td>${c.studies.length}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">没有匹配候选</td></tr>';$$('#candidate-rows tr[data-name]').forEach(r=>r.onclick=()=>selectCandidate(r.dataset.name,true))}
$('#candidate-search').oninput=renderCandidates;$('#recommendation-filter').onchange=renderCandidates;
function studyCard(r){return`<details class="study"><summary>${esc(r.study_id)} · ${esc(r.domain)} · <span class="pill ${r.appraisal_status==='ready'?'good':r.appraisal_status==='low_support_only'?'bad':''}">${esc(r.appraisal_status)}</span></summary><div class="study-body"><p><b>设计：</b>${esc(r.study_design)}；对象/模型：${esc(r.population_model)}；样本量：${esc(r.sample_size)}。${cite(r)}</p><p><b>暴露与终点：</b>${esc(r.dose_exposure)}；${esc(r.endpoint)}。${cite(r)}</p><p><b>结果：</b>${esc(r.result)} ${cite(r)}</p><p><b>可支持的窄结论：</b>${esc(r.supports)} ${cite(r)}</p><p><b>审阅：</b>直接性 ${esc(r.directness)}；偏倚风险 ${esc(r.risk_of_bias)}；质量分 ${Number(r.quality_score||0).toFixed(3)}。</p><p class="callout"><b>局限：</b>${esc(r.limitation)}；适用边界：${esc(r.applicability)}</p></div></details>`}
function renderDetail(){const c=DATA.compounds.find(x=>x.name===selected);if(!c){$('#candidate-detail').innerHTML='<div class="empty">请选择候选</div>';return}const j=c.judgement||{};$('#candidate-detail').innerHTML=`<div class="detail-title"><div><h3>${esc(c.name)}</h3><div><span class="pill">Top ${esc(c.score.rank)}</span> <span class="pill">${esc(c.score.recommendation)}</span></div></div><div class="score">${Number(c.score.overall_score||0).toFixed(3)} / 10</div></div><div class="tabs"><button class="active" data-tab="summary">概览</button><button data-tab="studies">研究证据 (${c.studies.length})</button><button data-tab="content">含量 (${c.content.length})</button><button data-tab="risk">风险与审判</button></div><div class="tab-panel active" data-panel="summary"><div class="kv"><div><small>CAS</small>${esc(c.identity.cas)}</div><div><small>PubChem</small>${esc(c.identity.pubchem_cid)}</div><div><small>化学类别</small>${esc(c.identity.chemical_class)}</div><div><small>证据置信度</small>${Math.round(Number(c.score.evidence_confidence||0)*100)}%</div><div><small>身份状态</small>${c.identity.needs_review?'needs_review':'provisional_identity'}</div><div><small>来源类型</small>${esc((c.identity.source_types||[]).join(', '))}</div></div><h4>缺失信息</h4><p>${esc((c.score.missing_information||[]).join('；')||'未记录')}</p><h4>审判性摘要</h4><p><b>最有力支持：</b>${esc(j.strongest_support)}</p><p><b>最脆弱假设：</b>${esc(j.weakest_assumption)}</p></div><div class="tab-panel" data-panel="studies">${c.studies.map(studyCard).join('')||'<div class="empty">没有研究级记录</div>'}</div><div class="tab-panel" data-panel="content">${c.content.map(r=>`<div class="source-row"><b>${esc(r.matrix)}</b> · ${esc(r.content_value)} ${esc(r.content_unit)} · 质量计算：${r.quantitative_mass_content?'是':'否'}<br><span class="muted">方法 ${esc(r.analytical_method)}；证据 ${esc(r.evidence_level)}</span>${cite(r)}</div>`).join('')||'<div class="empty">没有含量证据</div>'}</div><div class="tab-panel" data-panel="risk"><h4>风险登记</h4>${c.risks.map(r=>`<div class="source-row"><b>${esc(r.category)}</b> <span class="pill ${r.level==='high'?'bad':''}">${esc(r.level)}</span><br>${esc(r.rationale)}<br><span class="muted">缓解：${esc(r.mitigation)}</span></div>`).join('')}<h4>最终判断</h4><p><b>优先实验：</b>${esc(j.priority_experiment)}</p><p><b>可能过度解释：</b>${esc(j.possible_overinterpretation)}</p><p><b>暂停/终止：</b>${esc(j.pause_or_stop_conditions)}</p><p><b>建议：</b><span class="pill">${esc(j.final_recommendation)}</span></p></div>`;$$('#candidate-detail .tabs button').forEach(b=>b.onclick=()=>{$$('#candidate-detail .tabs button').forEach(x=>x.classList.toggle('active',x===b));$$('#candidate-detail .tab-panel').forEach(p=>p.classList.toggle('active',p.dataset.panel===b.dataset.tab))})}
const asArray=v=>Array.isArray(v)?v:(v==null||v===''?[]:[v]);const sourceRef=r=>{const u=safeUrl(r.url||r.source_url||r.doi),id=r.citation||r.source_title||r.source_id||r.study_id||r.doi||'来源未提供';return u?`<a class="citation" href="${esc(u)}" target="_blank" rel="noopener">[${esc(id)}]</a>`:`<span class="muted">[${esc(id)}]</span>`};
studyCard=function(r){return`<details class="study"><summary>${esc(r.study_id)} · ${esc(r.domain)} · ${esc(r.citation)} <span class="pill ${r.appraisal_status==='ready'?'good':r.appraisal_status==='low_support_only'?'bad':''}">${esc(r.appraisal_status)}</span></summary><div class="study-body"><div class="kv"><div><small>证据层级</small>${esc(r.evidence_level)}</div><div><small>研究设计</small>${esc(r.study_design)}</div><div><small>全文状态</small>${esc(r.full_text_status)}</div><div><small>对象/模型</small>${esc(r.population_model)}</div><div><small>样本量</small>${esc(r.sample_size)}</div><div><small>访问日期</small>${esc(r.accessed)}</div></div><p><b>材料：</b>${esc(r.plant_species)}；部位 ${esc(r.plant_part)}；基质 ${esc(r.matrix)}。</p><p><b>暴露方案：</b>${esc(r.dose_exposure)}；持续时间 ${esc(r.duration)}；对照 ${esc(r.comparator)}。</p><p><b>终点：</b>${esc(r.endpoint)}。${sourceRef(r)}</p><p><b>具体结果：</b>${esc(r.result)}；统计信息 ${esc(r.statistical_result)}。${sourceRef(r)}</p><p><b>可支持的窄结论：</b>${esc(r.supports)}。${sourceRef(r)}</p><p><b>审阅：</b>直接性 ${esc(r.directness)}；偏倚风险 ${esc(r.risk_of_bias)}；发现方向 ${esc(r.finding_direction)}；质量分 ${Number(r.quality_score||0).toFixed(3)}。</p><p class="callout"><b>局限：</b>${esc(r.limitation)}；<b>适用边界：</b>${esc(r.applicability)}</p></div></details>`};
function scoreDetails(c){const labels={plant_and_extract_evidence:'植物与提取物证据',content_and_marker_value:'含量与标志物价值',scientific_value:'科研价值（固定24项）',commercial_potential:'商业潜力（固定24项）',development_feasibility:'开发可行性',safety_and_regulatory_readiness:'安全与法规准备度'};return`<div class="score-grid">${Object.entries(labels).map(([k,l])=>`<div class="score-item"><header><span>${l}</span><b>${Number(c.score[k]||0).toFixed(2)}</b></header><div class="bar-track"><div class="bar-fill" style="width:${Math.max(0,Math.min(100,Number(c.score[k]||0)*10))}%"></div></div></div>`).join('')}</div>`}
function functionMatrix(c){const rows=c.health_function_matrix||[];return`<div class="controls"><select class="function-state-filter"><option value="">全部24项</option><option value="true">已匹配</option><option value="false">已检索无匹配</option><option value="unknown">尚未完成核查</option></select></div><div class="table-wrap"><table class="report-table"><thead><tr><th>ID</th><th>官方功能</th><th>状态</th><th>直接证据</th><th>证据层级</th><th>分数</th><th>机制、来源与局限</th></tr></thead><tbody class="function-matrix-rows">${rows.map(r=>`<tr data-state="${esc(r.match_state)}"><td>${esc(r.function_id)}</td><td><b>${esc(r.official_function_name)}</b></td><td class="state-${esc(r.match_state)}">${esc(r.match_state)}</td><td>${esc(r.direct_evidence_count)}</td><td>${esc(asArray(r.evidence_level).join('、'))}</td><td>${Number(r.function_score||0).toFixed(2)}</td><td><details><summary>查看依据</summary><p><b>辅助机制：</b>${esc(asArray(r.supporting_mechanisms).join('；')||'无')}</p><p><b>局限：</b>${esc(asArray(r.limitations).join('；')||'未记录')}</p><p><b>主要来源：</b>${asArray(r.key_sources).map(u=>safeUrl(u)?`<a class="citation" href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u)).join('<br>')||'信息不足'}</p></details></td></tr>`).join('')}</tbody></table></div>`}
function activityCards(c){return(c.activities||[]).map(r=>`<div class="detail-card"><h4>${esc(r.topic)} · ${esc(r.health_direction||r.target_function_or_claim)}</h4><p><b>证据类型：</b>${esc(r.evidence_type)}；支持等级 ${esc(r.support_level)}</p><p><b>具体信息：</b>${esc(r.summary||r.finding||r.result)}</p><p><b>机制/靶点/通路：</b>${esc([r.mechanism,r.target,r.pathway].filter(Boolean).join('；')||'信息不足')}</p><p class="claim-source"><b>来源：</b>${sourceRef(r)}</p></div>`).join('')||'<div class="empty">没有符合固定24项范围的活性或机制记录</div>'}
function contentCards(c){return(c.content||[]).map(r=>`<div class="detail-card"><h4>${esc(r.matrix||'基质未记录')} · ${esc(r.content_value)} ${esc(r.content_unit)}</h4><p><b>是否进入质量计算：</b>${r.quantitative_mass_content?'是':'否'}；质量分数 ${esc(r.mass_fraction)}</p><p><b>植物部位与提取：</b>${esc(r.plant_part)}；${esc(r.extraction_method)}</p><p><b>检测方法：</b>${esc(r.analytical_method)}；证据层级 ${esc(r.evidence_level)}；优先级 ${esc(r.evidence_priority)}</p><p><b>换算/限制：</b>${esc(r.conversion_note)}</p><p class="claim-source"><b>来源：</b>${sourceRef(r)}</p></div>`).join('')||'<div class="empty">没有含量记录；报告应保留 information_missing</div>'}
function commercialCards(c){return(c.commercial||[]).map(r=>`<div class="detail-card"><h4>${esc(r.topic)} · ${esc(r.company_or_product||r.observation_type)}</h4><p><b>具体发现：</b>${esc(r.summary)}</p><p><b>地区/规格：</b>${esc(r.geography)}；${esc(r.grade)}；数量基础 ${esc(r.quantity_basis)}</p><p><b>可追溯价格：</b>${esc(r.price)} ${esc(r.currency)} / ${esc(r.unit)}；截至 ${esc(r.as_of)}</p><p><b>局限：</b>${esc(r.limitation)}</p><p class="claim-source"><b>来源：</b>${sourceRef(r)}</p></div>`).join('')||'<div class="empty">没有可追溯商业证据；不得据此高估商业潜力</div>'}
function reportDocuments(c){const reports=c.reports||{};return`<div class="subtabs"><button class="active" data-report-kind="technical">技术调研全文</button><button data-report-kind="commercial">商业调研全文</button><button data-report-kind="judgement">审判建议全文</button></div><pre class="report-document candidate-report-document">${esc(reports.technical||'报告文件尚未生成')}</pre>`}
renderDetail=function(){const c=DATA.compounds.find(x=>x.name===selected);if(!c){$('#candidate-detail').innerHTML='<div class="empty">请选择候选</div>';return}const j=c.judgement||{},identitySources=(c.identity.source_records||[]);$('#candidate-detail').innerHTML=`<div class="detail-title"><div><h3>${esc(c.name)}</h3><div><span class="pill">Top ${esc(c.score.rank)}</span> <span class="pill">${esc(c.score.recommendation)}</span> <span class="pill ${c.validation?.status==='pass'?'good':'bad'}">报告验证 ${esc(c.validation?.status||'未执行')}</span></div></div><div class="score">${Number(c.score.overall_score||0).toFixed(3)} / 10</div></div><div class="tabs"><button class="active" data-tab="summary">结论与评分</button><button data-tab="functions">24项功能</button><button data-tab="studies">逐研究证据 (${c.studies.length})</button><button data-tab="activities">活性与机制 (${c.activities.length})</button><button data-tab="content">含量 (${c.content.length})</button><button data-tab="commercial">商业调研 (${c.commercial.length})</button><button data-tab="risk">风险与审判</button><button data-tab="reports">完整报告</button></div><div class="tab-panel active" data-panel="summary"><div class="kv"><div><small>CAS</small>${esc(c.identity.cas)}</div><div><small>PubChem</small>${esc(c.identity.pubchem_cid)}</div><div><small>分子式 / 分子量</small>${esc(c.identity.formula)} / ${esc(c.identity.molecular_weight)}</div><div><small>化学类别</small>${esc(c.identity.chemical_class)}</div><div><small>证据置信度</small>${Math.round(Number(c.score.evidence_confidence||0)*100)}%</div><div><small>身份状态</small>${c.identity.needs_review?'needs_review':'provisional_identity'}</div></div>${scoreDetails(c)}<h4>具体排序依据</h4><p>固定24项匹配：<b>${c.score.health_food_function_match?'是':'否'}</b>；研究优先级 ${Number(c.score.health_food_research_priority||0).toFixed(2)}；匹配功能 ${esc(asArray(c.score.matched_health_functions).join('、')||'无')}。</p><p><b>缺失信息：</b>${esc(asArray(c.score.missing_information).join('；')||'未记录')}</p><h4>身份与植物来源证据</h4>${identitySources.map(r=>`<div class="detail-card"><b>${esc(r.source_type)} · ${esc(r.source_title)}</b><p>目标植物 ${esc(r.target_plant)}；部位 ${esc(r.plant_part)}；提取 ${esc(r.extraction_method)}；直接证据 ${r.is_direct_evidence?'是':'否'}；近缘物种 ${r.is_related_species?'是':'否'}。</p><p>身份置信度 ${esc(r.identity_confidence)}；复核 ${r.needs_review?'需要':'暂不需要'}。${sourceRef(r)}</p></div>`).join('')||'<div class="empty">没有逐来源身份记录</div>'}<h4>审判摘要</h4><p><b>最有力支持：</b>${esc(j.strongest_support)}</p><p><b>最脆弱假设：</b>${esc(j.weakest_assumption)}</p></div><div class="tab-panel" data-panel="functions">${functionMatrix(c)}</div><div class="tab-panel" data-panel="studies">${c.studies.map(studyCard).join('')||'<div class="empty">没有研究级记录</div>'}</div><div class="tab-panel" data-panel="activities">${activityCards(c)}</div><div class="tab-panel" data-panel="content">${contentCards(c)}</div><div class="tab-panel" data-panel="commercial">${commercialCards(c)}</div><div class="tab-panel" data-panel="risk"><h4>风险登记</h4>${c.risks.map(r=>`<div class="detail-card"><h4>${esc(r.category)} <span class="pill ${r.level==='high'?'bad':''}">${esc(r.level)}</span></h4><p><b>风险依据：</b>${esc(r.rationale)}</p><p><b>缓解措施：</b>${esc(r.mitigation)}</p></div>`).join('')}<h4>独立审判</h4><div class="decision-grid"><div class="decision-card"><small>评分建议</small><strong>${esc(j.score_based_recommendation)}</strong></div><div class="decision-card"><small>Red-team建议</small><strong>${esc(j.red_team_recommendation)}</strong></div><div class="decision-card"><small>最终决定</small><strong>${esc(j.final_decision||j.final_recommendation)}</strong></div></div><p><b>推翻原因：</b>${esc(j.override_reason)}</p><p><b>优先实验：</b>${esc(j.priority_experiment)}</p><p><b>可能过度解释：</b>${esc(j.possible_overinterpretation)}</p><p><b>暂停/终止：</b>${esc(j.pause_or_stop_conditions)}</p></div><div class="tab-panel" data-panel="reports">${reportDocuments(c)}</div>`;$$('#candidate-detail .tabs button').forEach(b=>b.onclick=()=>{$$('#candidate-detail .tabs button').forEach(x=>x.classList.toggle('active',x===b));$$('#candidate-detail .tab-panel').forEach(p=>p.classList.toggle('active',p.dataset.panel===b.dataset.tab))});const ff=$('#candidate-detail .function-state-filter');if(ff)ff.onchange=()=>{$$('#candidate-detail .function-matrix-rows tr').forEach(r=>r.style.display=!ff.value||r.dataset.state===ff.value?'':'none')};$$('#candidate-detail [data-report-kind]').forEach(b=>b.onclick=()=>{$$('#candidate-detail [data-report-kind]').forEach(x=>x.classList.toggle('active',x===b));const current=DATA.compounds.find(x=>x.name===selected),text=current?.reports?.[b.dataset.reportKind]||'报告文件尚未生成';$('#candidate-detail .candidate-report-document').textContent=text})};
function selectCandidate(name,scroll){selected=name;radarSelect.value=name;radarChart();renderDetail();if(scroll)$('#candidate-detail').scrollIntoView({behavior:'smooth',block:'start'})}
const domains=[...new Set(DATA.studies.map(r=>r.domain).filter(Boolean))],statuses=[...new Set(DATA.studies.map(r=>r.appraisal_status).filter(Boolean))];$('#domain-filter').innerHTML+=domains.map(x=>`<option>${esc(x)}</option>`).join('');$('#status-filter').innerHTML+=statuses.map(x=>`<option>${esc(x)}</option>`).join('');
function renderStudies(){const q=$('#evidence-search').value.toLowerCase(),d=$('#domain-filter').value,s=$('#status-filter').value;const rows=DATA.studies.filter(r=>{const hay=[r.study_id,r.citation,r.compound_name,r.result,r.supports].join(' ').toLowerCase();return(!q||hay.includes(q))&&(!d||r.domain===d)&&(!s||r.appraisal_status===s)});$('#study-list').innerHTML=rows.map(studyCard).join('')||'<div class="empty">没有匹配证据</div>'}['#evidence-search','#domain-filter','#status-filter'].forEach(id=>$(id).addEventListener(id.includes('search')?'input':'change',renderStudies));
$('#evidence-summary').innerHTML=`<div class="kv"><div><small>纳入记录</small>${esc(audit.included_records||0)}</div><div><small>可用记录</small>${esc(audit.usable_records||0)}</div><div><small>一级/原始记录</small>${esc(audit.primary_records||0)}</div><div><small>直接人体证据</small>${esc(audit.direct_human_records||0)}</div><div><small>平均质量分</small>${Number(audit.mean_quality||0).toFixed(3)}</div><div><small>缺失领域</small>${esc((audit.missing_domains||[]).join(', ')||'无')}</div></div>`;
const pj=DATA.project_judgement||{},web=DATA.web_access||{};$('#project-decision').innerHTML=`<div class="decision-grid"><div class="decision-card"><small>评分建议</small><strong>${esc(pj.score_based_project_recommendation)}</strong></div><div class="decision-card"><small>项目Red-team</small><strong>${esc(pj.red_team_project_recommendation)}</strong></div><div class="decision-card"><small>最终项目决定</small><strong>${esc(pj.final_project_decision)}</strong></div></div><div class="kv" style="margin-top:12px"><div><small>联网状态</small>${esc(web.web_access_status)}</div><div><small>研究状态</small>${esc(web.research_status)}</div><div><small>检索截止日期</small>${esc(web.research_cutoff_date)}</div><div><small>搜索日志</small>${esc((DATA.search_log||[]).length)} 条</div><div><small>路线</small>${esc(DATA.route?.selected_route)}</div><div><small>经济模型</small>${esc(DATA.economics?.estimate_status)}</div></div>`;
$('#project-judgement-detail').innerHTML=`<h3>为什么作出这个决定</h3><p><b>推翻或限制原因：</b>${esc(asArray(pj.override_reasons).join('；')||'未记录')}</p><h4>可改变决策的优先实验</h4>${asArray(pj.decision_changing_experiments).map(x=>`<div class="detail-card">${esc(x)}</div>`).join('')||'<div class="empty">未记录</div>'}<h4>暂停或终止条件</h4>${asArray(pj.pause_or_stop_conditions).map(x=>`<div class="detail-card">${esc(x)}</div>`).join('')||'<div class="empty">未记录</div>'}<h4>逐成分Red-team汇总</h4>${asArray(pj.candidate_red_team_results).map(x=>`<div class="detail-card"><b>${esc(x.compound_name)}</b><p>${esc(x.score_based_recommendation)} → ${esc(x.red_team_recommendation||x.final_decision)}</p><p>原因：${esc(x.override_reason)}</p></div>`).join('')||'<div class="empty">未记录</div>'}`;
$('#project-report-document').textContent=DATA.project_report_markdown||'完整项目报告尚未生成';$('#route-report-document').textContent=DATA.product_route_report_markdown||'路线报告尚未生成';
$('#search-log-detail').innerHTML=(DATA.search_log||[]).length?`<div class="table-wrap"><table class="report-table"><thead><tr><th>时间</th><th>范围/候选</th><th>检索式</th><th>数据库</th><th>筛选</th><th>纳入/排除</th><th>状态</th></tr></thead><tbody>${DATA.search_log.map(r=>`<tr><td>${esc(r.searched_at||r.date_searched)}</td><td>${esc([r.scope,r.compound_name,r.function_id].filter(Boolean).join(' · '))}</td><td>${esc(r.query)}</td><td>${esc(r.database_or_search_engine||r.database)}</td><td>${esc(r.results_screened)}</td><td>纳入：${esc(r.included_sources||r.included)}<br>排除：${esc(r.excluded_sources||r.exclusions)}</td><td>${esc(r.search_status||r.status)}</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">没有检索日志；真实项目不能据此宣称调研完成</div>';
$$('#project-tabs [data-project-tab]').forEach(b=>b.onclick=()=>{$$('#project-tabs [data-project-tab]').forEach(x=>x.classList.toggle('active',x===b));$$('[data-project-panel]').forEach(p=>p.classList.toggle('active',p.dataset.projectPanel===b.dataset.projectTab))});
function renderGates(id,group){const checks=group?.checks||{},sources=group?.evidence_sources||{};$(id).innerHTML=Object.entries(checks).map(([k,v])=>{const state=String(v).toLowerCase(),label=state==='true'?'通过':state==='false'?'不通过':'未核查',refs=asArray(sources[k]);return`<div class="gate" style="display:block"><div style="display:flex;justify-content:space-between;gap:8px"><span><i class="status-dot ${state==='true'?'pass':''}" style="display:inline-block;margin-right:7px"></i>${esc(k)}</span><b>${label}</b></div><div class="claim-source"><small>依据：</small>${refs.map(u=>safeUrl(u)?`<a class="citation" href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u)).join('<br>')||'<span class="muted">信息不足</span>'}</div></div>`}).join('')||'<div class="empty">没有路线证据</div>'}renderGates('#health-gates',DATA.route.health_food);renderGates('#cosmetic-gates',DATA.route.cosmetic);
$('#route-detail').innerHTML=`<div class="decision-grid"><div class="decision-card"><small>最终路线</small><strong>${esc(DATA.route?.selected_route)}</strong></div><div class="decision-card"><small>路线建议</small><strong>${esc(DATA.route?.recommendation)}</strong></div><div class="decision-card"><small>固定研究范围</small><strong>${esc(DATA.route?.project_research_scope?.scope_version)}</strong></div></div><h4>保健食品匹配功能</h4><p>${esc(asArray(DATA.route?.health_food?.matches).join('、')||'无')}</p><h4>化妆品匹配功效</h4><p>${esc(asArray(DATA.route?.cosmetic?.matches).join('、')||'无')}</p><h4>法规目录与固定范围差异</h4><p>${esc(asArray(DATA.route?.regulatory_catalog_differences?.catalog_functions_outside_project_scope).join('、')||'无')}</p><p class="callout">${esc(DATA.route?.regulatory_catalog_differences?.note||'法规快照变化不得自动扩大固定24项研究范围。')}</p>`;
const spec=DATA.specification||{};$('#specification').innerHTML=`<p><b>${esc(spec.product_name||'标准化提取物')}</b></p><div class="kv"><div><small>状态</small>${esc(spec.status)}</div><div><small>目标路线</small>${esc(spec.target_route)}</div><div><small>目标功能/功效</small>${esc(spec.target_function_or_claim)}</div></div>${(spec.markers||[]).map(m=>`<details class="study"><summary><b>${esc(m.role)} · ${esc(m.compound_name)}</b></summary><div class="study-body"><p><b>建议范围：</b>${esc(m.recommended_min_fraction)}–${esc(m.recommended_max_fraction)}；<b>检测：</b>${esc(m.analytical_method)}</p><p><b>选择依据：</b>${esc(m.selection_basis)}</p><div class="kv"><div><small>路线功效</small>${esc(m.route_specific_efficacy_score)}</div><div><small>路线安全</small>${esc(m.route_specific_safety_score)}</div><div><small>功效标志物适用性</small>${esc(m.efficacy_marker_suitability)}</div><div><small>质量控制适用性</small>${esc(m.quality_control_marker_suitability)}</div><div><small>分析适用性</small>${esc(m.analytical_marker_suitability)}</div><div><small>身份适用性</small>${esc(m.identity_marker_suitability)}</div></div><p class="callout"><b>局限：</b>${esc(asArray(m.limitations).join('；')||'未记录')}</p></div></details>`).join('')||'<div class="empty">标志物组合信息不足</div>'}`;
const baseline=(econ.scenarios||[]).find(x=>x.scenario==='baseline')||{};$('#economics-detail').innerHTML=econ.scenarios?.length?`<div class="kv"><div><small>估算状态</small>${esc(econ.estimate_status)}</div><div><small>目标产量</small>${esc(baseline.parameters?.target_output_kg)} kg</div><div><small>原料需求</small>${Number(baseline.raw_material_required_kg||0).toFixed(2)} kg</div><div><small>总批次</small>${esc(baseline.total_batches)}</div><div><small>人员工时</small>${Number(baseline.labor_hours||0).toFixed(1)} h</div><div><small>质量守恒</small>${baseline.mass_balance?.passes?'通过':'未通过'}</div></div><h4>敏感参数</h4>${(econ.key_cost_parameters||[]).map(x=>`<div class="bar-row"><span>${esc(x.parameter)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100,Math.abs(Number(x.plus_10_percent_cost_per_kg_impact||0))*5)}%"></div></div><b>${Number(x.plus_10_percent_cost_per_kg_impact||0).toFixed(2)}</b></div>`).join('')}`:`<div class="callout">信息不足：${esc((econ.missing_parameters||[]).join('、'))}</div>`;
$('#economics-full-detail').innerHTML=(econ.scenarios||[]).length?`<div class="table-wrap"><table class="report-table"><thead><tr><th>情景</th><th>原料kg</th><th>粗提物kg</th><th>干燥后kg</th><th>批次</th><th>工时</th><th>总成本</th><th>每kg</th><th>守恒</th></tr></thead><tbody>${econ.scenarios.map(s=>`<tr><td><b>${esc(s.scenario)}</b></td><td>${Number(s.raw_material_required_kg||0).toFixed(2)}</td><td>${Number(s.crude_extract_kg||0).toFixed(2)}</td><td>${Number(s.after_concentration_drying_kg||0).toFixed(2)}</td><td>${esc(s.total_batches)}</td><td>${Number(s.labor_hours||0).toFixed(1)}</td><td>${Number(s.total_cost||0).toFixed(2)} ${esc(econ.currency)}</td><td>${Number(s.cost_per_kg||0).toFixed(2)}</td><td>${s.mass_balance?.passes?'通过':'未通过'}</td></tr>`).join('')}</tbody></table></div><h4>基准情景成本构成</h4><div class="score-grid">${Object.entries(baseline.cost_breakdown||{}).map(([k,v])=>`<div class="score-item"><header><span>${esc(k)}</span><b>${Number(v||0).toFixed(2)}</b></header></div>`).join('')||'<div class="empty">未记录成本构成</div>'}</div><h4>参数来源台账</h4><div class="table-wrap"><table class="report-table"><thead><tr><th>参数</th><th>数值</th><th>来源类别</th><th>日期</th><th>地区/币种</th><th>说明</th></tr></thead><tbody>${asArray(econ.parameter_ledger).map(p=>`<tr><td>${esc(p.parameter)}</td><td>${esc(p.value)}</td><td>${esc(p.source_category)}</td><td>${esc(p.date)}</td><td>${esc([p.region,p.currency].filter(Boolean).join(' / '))}</td><td>${esc(p.note||p.source)}</td></tr>`).join('')}</tbody></table></div>`:`<div class="callout">关键参数不足，未生成详细单位成本。缺失：${esc(asArray(econ.missing_parameters).join('、'))}</div>`;
function renderSources(){const q=$('#source-search').value.toLowerCase();const rows=DATA.sources.filter(r=>[r.title,r.url,r.source_type].join(' ').toLowerCase().includes(q));$('#source-list').innerHTML=rows.map((r,i)=>`<div class="source-row"><span class="pill">${esc(r.source_type)}</span> <b>${i+1}. ${esc(r.title)}</b><br><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></div>`).join('')||'<div class="empty">没有匹配来源</div>'}$('#source-search').oninput=renderSources;
$('#theme-btn').onclick=()=>{const root=document.documentElement;root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';localStorage.setItem('qmarker-theme',root.dataset.theme)};document.documentElement.dataset.theme=localStorage.getItem('qmarker-theme')||'light';$('#download-btn').onclick=()=>{const blob=new Blob([JSON.stringify(DATA,null,2)],{type:'application/json'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='qmarker_interactive_report_data.json';a.click();URL.revokeObjectURL(a.href)};
rankingChart();radarChart();evidenceChart();contentChart();economicsChart();renderCandidates();renderDetail();renderStudies();renderSources();
</script>
</body></html>'''


def generate_interactive_html(project: str | Path, summary: dict[str, Any]) -> Path:
    project_path = Path(project).resolve()
    config = load_yaml(resolve_config(project_path, "reporting.yaml"))
    html_config = config.get("html") or {}
    output_name = str(html_config.get("output_filename") or "interactive_report.html")
    payload = build_report_payload(project_path, summary)
    project_name = str(
        payload.get("report_identity", {}).get("display_name")
        or "植物候选成分研究"
    )
    encoded = json.dumps(payload, ensure_ascii=False, default=json_default).replace("</", "<\\/")
    template_path = Path(__file__).resolve().parent / "templates" / "interactive_report_v2.html"
    template = _read_text(template_path) or HTML_TEMPLATE
    rendered = template.replace("__TITLE__", escape(project_name)).replace("__REPORT_JSON__", encoded)
    output = project_path / "outputs" / output_name
    write_text(output, rendered)
    return output
