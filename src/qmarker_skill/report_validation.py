from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .health_functions import (
    complete_negative_search,
    function_for_row,
    is_direct_function_evidence,
    load_research_scope,
)
from .input_parser import load_project, record_list
from .report_context import build_report_status
from .utils import dump_json, load_yaml


REQUIRED_FILES = {
    "identity.json", "content_evidence.csv", "study_evidence.csv", "commercial_evidence.csv", "technical_report.md", "commercial_report.md",
    "risk_register.csv", "judgement.md", "judgement.json", "health_function_matrix.csv", "health_function_matrix.json",
}
VALIDATION_VERSION = 6
RISK_FIELDS = {"category", "level", "rationale", "mitigation"}


def validate_final_report_metadata(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    from .web_access import web_access_status

    web = web_access_status(project_path)
    preliminary_status = build_report_status(project_path)
    warnings: list[str] = []
    if not preliminary_status.get("research_cutoff_date"):
        warnings.append("research_cutoff_date_missing")
    validation_status = "warning" if warnings else "pass"
    report_status = build_report_status(
        project_path,
        validation_result={"validation_status": validation_status},
    )
    result = {
        "status": validation_status,
        "validation_status": validation_status,
        "warnings": warnings,
        "research_status": str(web.get("research_status") or "information_missing"),
        "research_cutoff_date": report_status.get("research_cutoff_date"),
        "complete_report_title_allowed": report_status["is_final"],
        "report_status": report_status,
    }
    dump_json(project_path / "outputs" / "report_metadata_validation.json", result)
    return result


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError:
        return [str(value)]
    return parsed if isinstance(parsed, list) else []


def _float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _validate_function_matrix(
    project_path: Path,
    compound_name: str,
    matrix: list[dict[str, Any]],
    studies: list[dict[str, Any]],
    searches: list[dict[str, Any]],
    identity: dict[str, Any],
) -> tuple[bool, list[str]]:
    scope = load_research_scope(project_path)
    expected = {
        row["function_id"]: row["official_function_name"] for row in scope["functions"]
    }
    errors: list[str] = []
    from .research_ledger import audit_search_ledger
    from .web_access import is_synthetic_fixture

    require_ledger = not is_synthetic_fixture(project_path)
    ledger_audit = audit_search_ledger(project_path)
    search_runs = record_list(load_project(project_path)["inputs"].get("search_runs"))
    valid_search_run_ids = (
        {
            str(item.get("search_run_id"))
            for item in search_runs
            if item.get("search_status") != "legacy_summary_only"
        }
        if ledger_audit["status"] == "pass"
        else set()
    )
    if len(matrix) != 24 or len({row.get("function_id") for row in matrix}) != 24:
        errors.append("function_matrix_must_have_exactly_24_unique_rows")
        return False, errors
    if any(
        row.get("function_id") not in expected
        or row.get("official_function_name") != expected.get(row.get("function_id"))
        for row in matrix
    ):
        errors.append("function_matrix_contains_wrong_or_out_of_scope_function")

    compound_keys = {
        name_key(compound_name),
        *[name_key(alias) for alias in identity.get("aliases", [])],
    }
    for row in matrix:
        function_id = str(row.get("function_id") or "")
        state = str(
            row.get("health_function_support_state")
            or row.get("match_state")
            or ""
        )
        score = _float(row.get("function_score"))
        row_studies = [
            study
            for study in studies
            if (function_for_row(study, scope) or {}).get("function_id")
            == function_id
        ]
        direct = [
            study
            for study in row_studies
            if is_direct_function_evidence(
                study, object_type="compound", compound_keys=compound_keys
            )
        ]
        declared_direct = int(_float(row.get("direct_evidence_count")))
        key_sources = {str(item) for item in _json_list(row.get("key_sources"))}
        actual_sources = {
            str(
                study.get("url")
                or study.get("source_url")
                or study.get("doi")
                or study.get("source_id")
                or study.get("study_id")
            )
            for study in direct
            if (
                study.get("url")
                or study.get("source_url")
                or study.get("doi")
                or study.get("source_id")
                or study.get("study_id")
            )
        }
        if declared_direct != len(direct):
            errors.append(f"{function_id}:direct_evidence_count_mismatch")
        if state == "true":
            if not direct or declared_direct <= 0 or not key_sources or score <= 0:
                errors.append(f"{function_id}:invalid_true_state")
            if key_sources and not key_sources <= actual_sources:
                errors.append(f"{function_id}:key_source_not_in_direct_evidence")
        elif state == "false":
            negative = [
                search
                for search in searches
                if (function_for_row(search, scope) or {}).get("function_id")
                == function_id
                and compound_name.casefold()
                in f"{search.get('compound_name', '')} {search.get('query', '')} {search.get('scope', '')}".casefold()
                and complete_negative_search(
                    search,
                    require_ledger=require_ledger,
                    valid_search_run_ids=valid_search_run_ids,
                )
            ]
            if not negative or score != 0:
                errors.append(f"{function_id}:false_without_complete_negative_search")
        elif state == "unknown":
            if score != 0:
                errors.append(f"{function_id}:unknown_must_score_zero")
        else:
            errors.append(f"{function_id}:invalid_state")
    return not errors, errors


def validate_compound_package(project: str | Path, compound_name: str, directory: str | Path | None = None) -> dict[str, Any]:
    project_path = Path(project).resolve()
    if directory is None:
        matches = list((project_path / "outputs" / "compounds").glob(f"*_{compound_name.lower().replace(' ', '_')}"))
        directory_path = matches[0] if matches else project_path / "outputs" / "compounds" / "missing"
    else:
        directory_path = Path(directory)
    checks: dict[str, bool] = {}
    details: list[str] = []
    present = {path.name for path in directory_path.iterdir()} if directory_path.exists() else set()
    checks["required_files"] = REQUIRED_FILES <= present
    if not checks["required_files"]:
        details.append("missing_files:" + ",".join(sorted(REQUIRED_FILES - present)))

    identity: dict[str, Any] = {}
    if (directory_path / "identity.json").exists():
        identity = json.loads((directory_path / "identity.json").read_text(encoding="utf-8"))
    checks["identity_status_explicit"] = (
        bool(identity)
        and "needs_review" in identity
        and "has_related_species_evidence" in identity
        and "related_species_only_candidate" in identity
    )

    content = _read_csv(directory_path / "content_evidence.csv") if (directory_path / "content_evidence.csv").exists() else []
    technical = (directory_path / "technical_report.md").read_text(encoding="utf-8") if (directory_path / "technical_report.md").exists() else ""
    commercial_text = (directory_path / "commercial_report.md").read_text(encoding="utf-8") if (directory_path / "commercial_report.md").exists() else ""
    commercial_rows = _read_csv(directory_path / "commercial_evidence.csv") if (directory_path / "commercial_evidence.csv").exists() else []
    checks["content_addressed"] = bool(content) or "information_missing:content_evidence" in technical
    relative_safe = True
    for row in content:
        unit = str(row.get("content_unit") or "").lower()
        if "peak" in unit or "relative" in unit:
            relative_safe = relative_safe and not row.get("mass_fraction") and str(row.get("quantitative_mass_content") or "").lower() not in {"true", "1", "yes"}
    checks["relative_signal_excluded"] = relative_safe

    studies = _read_csv(directory_path / "study_evidence.csv") if (directory_path / "study_evidence.csv").exists() else []
    project_inputs = load_project(project_path)["inputs"]
    function_evidence_rows = [
        *studies,
        *record_list(project_inputs.get("activity_evidence")),
    ]
    traceable_studies = [row for row in studies if row.get("url")]
    checks["technical_sources_or_gap"] = bool(traceable_studies) or "information_missing:technical_research" in technical
    checks["commercial_sources_or_gap"] = (
        all(row.get("source_url") or row.get("source_id") for row in commercial_rows)
        if commercial_rows
        else "information_missing:commercial_research" in commercial_text
    )
    from .research_ledger import assert_evidence_provenance
    from .utils import QMarkerError
    from .web_access import is_synthetic_fixture

    provenance_rows = [
        row
        for row in [*studies, *commercial_rows]
        if row.get("url") or row.get("source_url") or row.get("source_id")
    ]
    try:
        assert_evidence_provenance(
            project_path,
            provenance_rows,
            allow_legacy=is_synthetic_fixture(project_path),
        )
    except QMarkerError:
        checks["evidence_provenance_traceable"] = False
    else:
        checks["evidence_provenance_traceable"] = True
    audit_path = project_path / "outputs" / "evidence_coverage.json"
    checks["evidence_audit_executed"] = audit_path.exists()
    audit = json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.exists() else {}
    search_path = project_path / "outputs" / "search_log.csv"
    search_rows = _read_csv(search_path) if search_path.exists() else []
    manifest = load_yaml(project_path / "project.yaml")
    compound_search = [
        row for row in search_rows
        if compound_name.casefold() in f"{row.get('query', '')} {row.get('scope', '')}".casefold()
    ]
    checks["search_log_executed"] = bool(audit.get("gates", {}).get("search_log_present")) and bool(manifest.get("demo_notice") or compound_search)
    function_matrix = (
        _read_csv(directory_path / "health_function_matrix.csv")
        if (directory_path / "health_function_matrix.csv").exists()
        else []
    )
    matrix_valid, matrix_errors = _validate_function_matrix(
        project_path,
        compound_name,
        function_matrix,
        function_evidence_rows,
        search_rows,
        identity,
    )
    checks["fixed_24_function_matrix_complete"] = matrix_valid
    details.extend(matrix_errors)

    risks = _read_csv(directory_path / "risk_register.csv") if (directory_path / "risk_register.csv").exists() else []
    checks["risk_register_complete"] = bool(risks) and all(RISK_FIELDS <= set(row) and all(row.get(field) for field in RISK_FIELDS) for row in risks)
    judgement = {}
    if (directory_path / "judgement.json").exists():
        judgement = json.loads((directory_path / "judgement.json").read_text(encoding="utf-8"))
    checks["judgement_complete"] = all(judgement.get(field) not in (None, "", []) for field in ("score_based_recommendation", "red_team_recommendation", "final_decision", "override_reason"))

    related_direct = any(source.get("is_related_species") and source.get("is_direct_evidence") for source in identity.get("source_records", []))
    checks["related_species_not_direct"] = not related_direct
    checks["critical_claims_traceable"] = checks["technical_sources_or_gap"] and checks["commercial_sources_or_gap"]
    for key, passed in checks.items():
        if not passed:
            details.append(f"failed:{key}")
    result = {"validation_version": VALIDATION_VERSION, "status": "pass" if all(checks.values()) else "needs_review", "compound_name": compound_name, "checks": checks, "details": details}
    if directory_path.exists():
        dump_json(directory_path / "validation.json", result)
    return result
