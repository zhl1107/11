from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .evidence_attribution import canonical_compound_key
from .input_parser import load_project, record_list
from .utils import QMarkerError, dump_json, load_yaml, resolve_config, write_csv, write_text


DOMAINS = {
    "identity_and_quality",
    "content_and_process",
    "efficacy",
    "safety",
    "regulatory",
    "commercial",
    "patent",
}
DIRECTNESS_FACTOR = {"direct": 1.0, "partially_direct": 0.72, "indirect": 0.42}
ACCESS_FACTOR = {"full_text": 1.0, "official_full_text": 1.0, "abstract_only": 0.78, "landing_page_only": 0.55}
DATA_ACCESS_LEVELS = {
    "full_text_extracted",
    "abstract_numeric_data",
    "abstract_qualitative_only",
    "patent_full_text_extracted",
    "official_record_extracted",
}
BIAS_FACTOR = {"low": 1.0, "some_concerns": 0.82, "high": 0.55, "not_applicable": 0.9}

REQUIRED_STUDY_FIELDS = [
    "project_id",
    "study_id",
    "citation",
    "year",
    "url",
    "domain",
    "compound_name",
    "plant_species",
    "plant_part",
    "matrix",
    "evidence_level",
    "study_design",
    "population_model",
    "sample_size",
    "dose_exposure",
    "duration",
    "comparator",
    "endpoint",
    "result",
    "statistical_result",
    "supports",
    "directness",
    "risk_of_bias",
    "full_text_status",
    "limitation",
    "applicability",
    "accessed",
]
STUDY_FIELDS = [
    *REQUIRED_STUDY_FIELDS,
    "search_run_id",
    "result_id",
    "source_record_id",
    "source_type",
    "finding_direction",
    "independent_group",
    "safety_outcome",
    "function_id",
    "official_function_name",
    "function_evidence_role",
    "evidence_object_type",
    "evidence_object_name",
    "function_endpoint",
    "product_route",
    "regulatory_route_support_state",
    "search_status",
    "title_zh",
    "authors_or_applicant",
    "journal_or_patent_number",
    "patent_legal_status",
    "group_design",
    "replicate_count",
    "data_access_level",
    "numeric_result",
    "effect_size",
    "p_value",
    "confidence_interval",
    "data_source_note",
    "result_zh",
    "supported_conclusion_zh",
    "limitation_zh",
    "applicability_zh",
    "evidence_level_zh",
    "population_model_zh",
    "group_design_zh",
    "dose_exposure_zh",
    "duration_zh",
    "comparator_zh",
    "endpoint_zh",
]
APPRAISAL_FIELDS = ["quality_score", "appraisal_status", "appraisal_warnings"]
SEARCH_FIELDS = [
    "project_id",
    "search_id",
    "search_run_id",
    "web_run_id",
    "verification_nonce",
    "query",
    "database_or_search_engine",
    "searched_at",
    "scope",
    "compound_name",
    "function_id",
    "official_function_name",
    "screened_function_ids",
    "signal_function_ids",
    "no_signal_function_ids",
    "follow_up_queries",
    "results_screened",
    "included_sources",
    "excluded_sources",
    "search_status",
    "notes",
    "source_url",
    "database",
    "date_searched",
    "included",
    "exclusions",
    "status",
]
SEARCH_RESULT_PATTERNS = (
    "google.com/search",
    "scholar.google.",
    "bing.com/search",
    "search.yahoo.com",
    "pubmed.ncbi.nlm.nih.gov/?term=",
)
PRIMARY_LEVELS = {
    "randomized_controlled_trial",
    "controlled_human_trial",
    "observational_human",
    "analytical_primary",
    "process_primary",
    "animal",
    "cell",
}
HUMAN_LEVELS = {"randomized_controlled_trial", "controlled_human_trial", "observational_human"}


def _is_present(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def parse_source_records(value: Any) -> list[dict[str, Any]]:
    if value in (None, ""):
        return []
    parsed = value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict)]


def _parse_search_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(text), datetime.min.time())
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def validate_search_row(
    row: dict[str, Any],
    *,
    synthetic_fixture: bool,
    live_verified_at: Any = None,
) -> list[str]:
    errors: list[str] = []
    try:
        screened = int(row.get("results_screened"))
        if screened < 0:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("results_screened_not_nonnegative_integer")
    searched_at = _parse_search_datetime(
        row.get("searched_at") or row.get("date_searched")
    )
    if searched_at is None:
        errors.append("searched_at_invalid")
    elif searched_at > datetime.now(timezone.utc):
        errors.append("searched_at_in_future")
    # Historical searches are checked against their bound immutable attestation,
    # never against whichever live-Web proof happens to be newest.

    included = parse_source_records(
        row.get("included_sources") or row.get("included")
    )
    status = str(row.get("search_status") or row.get("status") or "").lower()
    requires_included = status not in {
        "searched_no_eligible_match",
        "complete_no_eligible_match",
    }
    if requires_included and not included:
        errors.append("included_sources_not_structured")
    for index, source in enumerate(included, start=1):
        url = str(source.get("url") or "")
        if not url.startswith(("https://", "http://")):
            errors.append(f"included_source_{index}:url_missing")
        if any(pattern in url.lower() for pattern in SEARCH_RESULT_PATTERNS):
            errors.append(f"included_source_{index}:search_result_page")
        for field in ("title", "accessed", "source_type"):
            if not source.get(field):
                errors.append(f"included_source_{index}:{field}_missing")
        if source.get("opened") is not True:
            errors.append(f"included_source_{index}:not_opened")
    if not synthetic_fixture and not included and status not in {
        "searched_no_eligible_match",
        "complete_no_eligible_match",
    }:
        errors.append("real_search_has_no_opened_source")
    return errors


def _appraise(row: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    warnings: list[str] = []
    missing = [field for field in REQUIRED_STUDY_FIELDS if not _is_present(row.get(field))]
    if missing:
        warnings.append("missing:" + ",".join(missing))
    domain = str(row.get("domain") or "")
    if domain not in DOMAINS:
        warnings.append(f"invalid_domain:{domain or 'missing'}")
    directness = str(row.get("directness") or "")
    if directness not in DIRECTNESS_FACTOR:
        warnings.append(f"invalid_directness:{directness or 'missing'}")
    access = str(row.get("full_text_status") or "")
    if access not in ACCESS_FACTOR:
        warnings.append(f"invalid_full_text_status:{access or 'missing'}")
    bias = str(row.get("risk_of_bias") or "")
    if bias not in BIAS_FACTOR:
        warnings.append(f"invalid_risk_of_bias:{bias or 'missing'}")
    url = str(row.get("url") or "")
    if url and not (url.startswith("https://") or url.startswith("http://") or url.startswith("doi:")):
        warnings.append("url_not_direct")
    lowered_url = url.lower()
    if any(pattern in lowered_url for pattern in SEARCH_RESULT_PATTERNS):
        warnings.append("search_result_url_not_evidence")
    level = str(row.get("evidence_level") or "unspecified")
    level_weight = float(config.get("evidence_level_weight", {}).get(level, config.get("evidence_level_weight", {}).get("unspecified", 0.05)))
    completeness = (len(REQUIRED_STUDY_FIELDS) - len(missing)) / len(REQUIRED_STUDY_FIELDS)
    score = level_weight
    score *= DIRECTNESS_FACTOR.get(directness, 0.25)
    score *= ACCESS_FACTOR.get(access, 0.35)
    score *= BIAS_FACTOR.get(bias, 0.5)
    score *= completeness
    score = round(score, 3)
    thresholds = config.get("quality_thresholds", {})
    if missing or any(item.startswith("invalid_") for item in warnings):
        status = "insufficient"
    elif score >= float(thresholds.get("ready", 0.7)):
        status = "ready"
    elif score >= float(thresholds.get("usable_with_caution", 0.45)):
        status = "usable_with_caution"
    else:
        status = "low_support_only"
    return {**row, "quality_score": score, "appraisal_status": status, "appraisal_warnings": warnings}


def _load_declared_rows(context: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return record_list(context["inputs"].get(key))


def _coverage_for(rows: list[dict[str, Any]], required_domains: list[str]) -> dict[str, Any]:
    usable = [row for row in rows if row["appraisal_status"] != "insufficient"]
    counts = Counter(str(row["domain"]) for row in usable)
    covered = [domain for domain in required_domains if counts.get(domain, 0)]
    directions = Counter(str(row.get("finding_direction") or "not_classified") for row in usable)
    return {
        "included_records": len(rows),
        "usable_records": len(usable),
        "primary_records": sum(1 for row in usable if row.get("evidence_level") in PRIMARY_LEVELS),
        "direct_records": sum(1 for row in usable if row.get("directness") == "direct"),
        "direct_human_records": sum(
            1 for row in usable if row.get("directness") == "direct" and row.get("evidence_level") in HUMAN_LEVELS
        ),
        "domain_counts": {domain: counts.get(domain, 0) for domain in required_domains},
        "covered_domains": covered,
        "missing_domains": [domain for domain in required_domains if domain not in covered],
        "coverage": round(len(covered) / len(required_domains), 3) if required_domains else 0.0,
        "mean_quality": round(sum(float(row["quality_score"]) for row in usable) / len(usable), 3) if usable else 0.0,
        "finding_directions": dict(directions),
    }


def audit_research(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    configured = "study_evidence" in context["inputs"] or "search_log" in context["inputs"]
    config = load_yaml(resolve_config(project_path, "research_depth.yaml"))
    required_domains = [str(item) for item in config.get("required_domains", sorted(DOMAINS))]
    from .web_access import is_synthetic_fixture, web_access_status

    synthetic = is_synthetic_fixture(project_path)
    project_id = context["manifest"].get("project_id")
    raw_studies = _load_declared_rows(context, "study_evidence")
    if synthetic:
        for row in raw_studies:
            if not row.get("project_id"):
                row["project_id"] = project_id
    studies = [_appraise(dict(row), config) for row in raw_studies]
    search_rows = _load_declared_rows(context, "search_log")
    web = web_access_status(project_path)
    for row in search_rows:
        if synthetic:
            if not row.get("project_id"):
                row["project_id"] = project_id
        row["database_or_search_engine"] = row.get("database_or_search_engine") or row.get("database")
        row["searched_at"] = row.get("searched_at") or row.get("date_searched")
        row["included_sources"] = row.get("included_sources") or row.get("included")
        row["excluded_sources"] = row.get("excluded_sources") or row.get("exclusions")
        row["search_status"] = row.get("search_status") or row.get("status")
    search_errors = []
    for index, row in enumerate(search_rows, start=1):
        missing_search = [
            field
            for field in (
                "search_id",
                "query",
                "database_or_search_engine",
                "searched_at",
                "scope",
                "results_screened",
                "included_sources",
                "excluded_sources",
                "search_status",
            )
            if not _is_present(row.get(field))
        ]
        if missing_search:
            search_errors.append(f"search_{index}:missing:" + ",".join(missing_search))
        search_errors.extend(
            f"search_{index}:{error}"
            for error in validate_search_row(
                row,
                synthetic_fixture=synthetic,
                live_verified_at=web.get("verified_at"),
            )
        )
    from .research_ledger import audit_search_ledger

    ledger_audit = audit_search_ledger(project_path)
    search_errors.extend(ledger_audit["errors"])

    duplicate_ids = sorted(study_id for study_id, count in Counter(str(row.get("study_id") or "") for row in studies).items() if study_id and count > 1)
    errors = []
    if duplicate_ids:
        errors.append("duplicate_study_ids:" + ",".join(duplicate_ids))
    errors.extend(
        f"{row.get('study_id') or 'unknown'}:{warning}"
        for row in studies
        for warning in row["appraisal_warnings"]
        if warning.startswith("invalid_") or warning.startswith("missing:") or warning == "search_result_url_not_evidence"
    )
    errors.extend(search_errors)

    project_coverage = _coverage_for(studies, required_domains)
    compound_names = sorted(
        {str(row.get("compound_name")) for row in studies if str(row.get("compound_name") or "") not in {"", "whole_extract", "project_level"}},
        key=str.casefold,
    )
    compounds: dict[str, Any] = {}
    shared = [row for row in studies if str(row.get("compound_name") or "") in {"whole_extract", "project_level"}]
    for compound in compound_names:
        exact = [
            row
            for row in studies
            if canonical_compound_key(row.get("compound_name"))
            == canonical_compound_key(compound)
        ]
        compounds[compound] = _coverage_for([*exact, *shared], required_domains)
        compounds[compound]["compound_specific_records"] = len(exact)

    minima = config.get("minimum_included_records", {})
    gates = {
        "minimum_project_records_met": project_coverage["usable_records"] >= int(minima.get("project", 0)),
        "minimum_primary_records_met": project_coverage["primary_records"] >= int(config.get("minimum_primary_records", {}).get("project", 0)),
        "all_required_domains_covered": not project_coverage["missing_domains"],
        "search_log_present": bool(search_rows),
    }
    status = "not_configured" if not configured else "pass" if not errors and all(gates.values()) else "needs_work"
    result = {
        "status": status,
        "configured": configured,
        "protocol_version": config.get("version", 1),
        "project": project_coverage,
        "compounds": compounds,
        "gates": gates,
        "errors": errors,
        "searches_logged": len(search_rows),
        "search_ledger": ledger_audit,
    }
    outputs = project_path / "outputs"
    write_csv(outputs / "study_evidence.csv", studies, [*STUDY_FIELDS, *APPRAISAL_FIELDS])
    write_csv(outputs / "search_log.csv", search_rows, SEARCH_FIELDS)
    dump_json(outputs / "evidence_coverage.json", result)
    lines = [
        "# 深度调研证据审计",
        "",
        f"- 状态：`{status}`",
        f"- 检索式记录：{len(search_rows)}",
        f"- 研究/文件记录：{project_coverage['included_records']}（可用 {project_coverage['usable_records']}）",
        f"- 一级/原始研究记录：{project_coverage['primary_records']}",
        f"- 证据域覆盖率：{project_coverage['coverage']:.1%}",
        f"- 平均审计质量分：{project_coverage['mean_quality']:.3f}",
        "",
        "## 证据域",
        "",
    ]
    lines.extend(f"- {domain}：{project_coverage['domain_counts'][domain]}" for domain in required_domains)
    lines.extend(["", "## 质量门槛", ""])
    lines.extend(f"- {key}：{'通过' if value else '未通过'}" for key, value in gates.items())
    if errors:
        lines.extend(["", "## 结构错误", "", *[f"- {item}" for item in errors]])
    lines.extend(["", "> 该自动评分用于完整性与可追溯性分诊，不等同于 GRADE、Cochrane RoB 或正式毒理/法规评估。"])
    write_text(outputs / "evidence_coverage.md", "\n".join(lines))
    return result


def load_appraised_evidence(project: str | Path) -> list[dict[str, Any]]:
    project_path = Path(project).resolve()
    path = project_path / "outputs" / "study_evidence.csv"
    if not path.exists():
        audit_research(project_path)
    import csv

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        try:
            row["quality_score"] = float(row.get("quality_score") or 0)
        except ValueError:
            row["quality_score"] = 0.0
    return rows


def require_valid_research(project: str | Path) -> dict[str, Any]:
    result = audit_research(project)
    if result["configured"] and result["errors"]:
        raise QMarkerError("深度调研证据表存在结构错误；先运行 qmarker evidence 并修复 evidence_coverage.md。")
    return result
