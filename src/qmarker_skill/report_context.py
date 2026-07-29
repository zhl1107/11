from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .input_parser import load_project
from .utils import load_json


FINAL_REPORT_STATUSES = {
    "completed",
    "validated",
    "report_validated",
    "validated_frozen",
    "frozen_evidence_validated",
}

_MISSING_VALUES = {
    "",
    "none",
    "null",
    "unknown",
    "information_missing",
    "not_available",
    "not_provided",
    "未提供",
    "未知",
}
_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


def _text(value: Any) -> str:
    return str(value or "").strip()


def _meaningful(value: Any) -> bool:
    return _text(value).casefold() not in _MISSING_VALUES


def project_plant_name(project: str | Path) -> str:
    manifest = load_project(project)["manifest"]
    plant = manifest.get("plant") or {}
    return _text(plant.get("name") or plant.get("accepted_botanical_name"))


def project_display_name(project: str | Path) -> str:
    manifest = load_project(project)["manifest"]
    project_name = _text(manifest.get("project_name"))
    if project_name:
        return project_name
    plant = manifest.get("plant") or {}
    plant_name = _text(plant.get("name") or plant.get("accepted_botanical_name"))
    return f"{plant_name}候选成分研究" if plant_name else "植物候选成分研究"


def project_download_filename(project: str | Path) -> str:
    manifest = load_project(project)["manifest"]
    plant = manifest.get("plant") or {}
    raw_name = _text(manifest.get("project_name"))
    if not raw_name:
        plant_name = _text(
            plant.get("name") or plant.get("accepted_botanical_name")
        )
        raw_name = f"{plant_name}候选成分研究" if plant_name else ""
    safe_name = _INVALID_FILENAME_CHARS.sub("", raw_name).strip().rstrip(".")
    return f"{safe_name}_研究技术数据.json" if safe_name else "QMarker_研究技术数据.json"


def _explicit_cutoff(context: dict[str, Any]) -> str:
    manifest = context["manifest"]
    cutoff = _text(
        manifest.get("research_cutoff_date")
        or manifest.get("original_research_cutoff_date")
        or (manifest.get("frozen_evidence") or {}).get(
            "original_research_cutoff_date"
        )
    )
    if cutoff:
        return cutoff
    declared = context["inputs"].get("web_access_status")
    if isinstance(declared, list):
        declared = declared[0] if declared else {}
    if isinstance(declared, dict):
        return _text(declared.get("research_cutoff_date"))
    return ""


def _validation_status(validation_result: dict[str, Any] | None) -> str:
    if not validation_result:
        return ""
    return _text(
        validation_result.get("validation_status")
        or validation_result.get("status")
    ).casefold()


def build_report_status(
    project: str | Path,
    validation_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = load_project(project)
    manifest = context["manifest"]
    project_status = _text(manifest.get("project_status")).casefold()
    current_stage = _text(manifest.get("current_stage")).casefold()
    declared_statuses = [
        status for status in (project_status, current_stage) if status
    ]
    completion_status = next(
        (
            status
            for status in declared_statuses
            if status in FINAL_REPORT_STATUSES
        ),
        "",
    )
    has_nonfinal_status = any(
        status not in FINAL_REPORT_STATUSES for status in declared_statuses
    )
    cutoff = _explicit_cutoff(context)
    validation_status = _validation_status(validation_result)
    validation_passed = not validation_status or validation_status == "pass"
    synthetic_fixture = _text(manifest.get("research_mode")).casefold() in {
        "synthetic_fixture",
        "synthetic_fixture_mode",
    }
    is_final = bool(
        completion_status
        and not has_nonfinal_status
        and cutoff
        and validation_passed
        and not synthetic_fixture
    )

    effective_status = (
        current_stage
        or project_status
        or "unknown"
    )
    reason_by_status = {
        "candidate_deep_research": "项目仍处于候选深度调研阶段",
        "report_validation": "项目仍处于报告验证阶段",
        "research_in_progress": "项目研究仍在进行",
        "needs_review": "项目仍需复核",
        "archived": "项目已归档，但未确认研究完成",
        "unknown": "项目尚未写入明确的完成状态",
    }
    if not cutoff:
        reason = "检索截止日期尚未写入"
    elif synthetic_fixture:
        reason = "合成测试项目不作为正式研究报告"
    elif validation_status and not validation_passed:
        reason = "正式报告验证尚未通过"
    elif not completion_status or has_nonfinal_status:
        reason = reason_by_status.get(
            effective_status, "项目尚未进入明确完成状态"
        )
    else:
        reason = "项目状态已完成，且正式报告验证通过"
    return {
        "is_final": is_final,
        "status_title_zh": (
            "可追溯研究报告" if is_final else "阶段性系统调研报告"
        ),
        "reason_zh": reason,
        "project_status": project_status or "unknown",
        "current_stage": current_stage or "unknown",
        "research_cutoff_date": cutoff or None,
        "validation_status": validation_status or None,
    }


def report_status_title(
    project: str | Path,
    validation_result: dict[str, Any] | None = None,
) -> str:
    return build_report_status(project, validation_result)["status_title_zh"]


def _nested_values(value: Any, keys: set[str]) -> list[Any]:
    found: list[Any] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).casefold() in keys:
                found.append(item)
            found.extend(_nested_values(item, keys))
    elif isinstance(value, list):
        for item in value:
            found.extend(_nested_values(item, keys))
    return found


def _positive_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return _meaningful(value)


def _has_three_quantitative_batches(project_path: Path) -> bool:
    from .content_evidence import load_content_evidence

    batch_ids = {
        _text(row.get("batch_id") or row.get("sample_id") or row.get("lot_id"))
        for row in load_content_evidence(project_path)
        if row.get("quantitative_mass_content")
        and _text(
            row.get("batch_id") or row.get("sample_id") or row.get("lot_id")
        )
    }
    return len(batch_ids) >= 3


def _has_process_and_recovery(
    context: dict[str, Any], summary: dict[str, Any]
) -> tuple[bool, bool]:
    plant = context["manifest"].get("plant") or {}
    process_values = [
        plant.get("extraction_method"),
        *_nested_values(
            context["inputs"].get("standardized_extract") or {},
            {"extraction_method", "extraction_process", "process"},
        ),
        *_nested_values(
            summary.get("specification") or {},
            {"extraction_method", "extraction_process", "process"},
        ),
    ]
    recovery_values = [
        *_nested_values(
            context["inputs"].get("cost_parameters") or {},
            {
                "marker_recovery",
                "process_recovery",
                "recovery_rate",
                "extraction_recovery",
            },
        ),
        *_nested_values(
            summary.get("economics") or {},
            {
                "marker_recovery",
                "process_recovery",
                "recovery_rate",
                "extraction_recovery",
            },
        ),
        *_nested_values(
            summary.get("specification") or {},
            {
                "marker_recovery",
                "process_recovery",
                "recovery_rate",
                "extraction_recovery",
            },
        ),
    ]
    return (
        any(_meaningful(value) for value in process_values),
        any(_positive_value(value) for value in recovery_values),
    )


def _has_standardized_extract_safety(
    project_path: Path, summary: dict[str, Any]
) -> bool:
    explicit = _nested_values(
        summary,
        {
            "standardized_extract_safety_established",
            "standardized_extract_safety_validated",
        },
    )
    if any(value is True or _text(value).casefold() in {"pass", "validated"} for value in explicit):
        return True
    from .deep_research import load_appraised_evidence

    return any(
        str(row.get("domain") or "").casefold() == "safety"
        and str(row.get("evidence_object_type") or "").casefold()
        == "standardized_extract"
        and str(row.get("appraisal_status") or "").casefold()
        not in {"", "insufficient", "excluded"}
        for row in load_appraised_evidence(project_path)
    )


def _regulatory_review_complete(summary: dict[str, Any]) -> bool:
    route = summary.get("route") or {}
    explicit = _nested_values(
        route,
        {
            "regulatory_review_completed",
            "current_regulatory_review_completed",
            "regulatory_validation_status",
        },
    )
    if any(
        value is True
        or _text(value).casefold() in {"pass", "completed", "validated", "true"}
        for value in explicit
    ):
        return True
    selected_route = _text(route.get("selected_route")).casefold()
    route_section = route.get(selected_route) or {}
    checks = route_section.get("checks") or {}
    regulatory_checks = [
        value for key, value in checks.items() if "regulatory" in str(key).casefold()
    ]
    return bool(regulatory_checks) and all(
        value is True or _text(value).casefold() == "true"
        for value in regulatory_checks
    )


def _cost_model_complete(project_path: Path, summary: dict[str, Any]) -> bool:
    economics = summary.get("economics") or {}
    if not economics:
        economics_path = project_path / "outputs" / "economics.json"
        economics = load_json(economics_path) if economics_path.exists() else {}
    status = _text(economics.get("estimate_status")).casefold()
    return bool(
        status in {"decision_grade", "pre_feasibility_estimate"}
        and not (economics.get("missing_parameters") or [])
    )


def build_project_common_gaps(
    project: str | Path,
    summary: dict[str, Any] | None = None,
) -> list[str]:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    summary = summary or {}
    plant_name = project_plant_name(project_path)
    gaps: list[str] = []
    if not _has_three_quantitative_batches(project_path):
        target = f"目标{plant_name}样品" if plant_name else "目标样品"
        gaps.append(f"缺少{target}的多批次绝对含量数据")
    has_process, has_recovery = _has_process_and_recovery(context, summary)
    if not has_process and not has_recovery:
        gaps.append("提取工艺尚未确定，缺少工艺回收率")
    elif not has_process:
        gaps.append("提取工艺尚未确定")
    elif not has_recovery:
        gaps.append("缺少工艺回收率")
    if not _has_standardized_extract_safety(project_path, summary):
        gaps.append("缺少标准化提取物的系统安全数据")
    if not _regulatory_review_complete(summary):
        gaps.append("当前法规状态仍需按目标产品路线核查")
    if not _cost_model_complete(project_path, summary):
        gaps.append("缺少规模化生产与完整成本参数")
    return gaps
