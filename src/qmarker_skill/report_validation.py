from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .utils import dump_json, load_yaml


REQUIRED_FILES = {
    "identity.json", "content_evidence.csv", "study_evidence.csv", "commercial_evidence.csv", "technical_report.md", "commercial_report.md",
    "risk_register.csv", "judgement.md", "judgement.json", "health_function_matrix.csv", "health_function_matrix.json",
}
VALIDATION_VERSION = 4
RISK_FIELDS = {"category", "level", "rationale", "mitigation"}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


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
    traceable_studies = [row for row in studies if row.get("url")]
    checks["technical_sources_or_gap"] = bool(traceable_studies) or "information_missing:technical_research" in technical
    checks["commercial_sources_or_gap"] = (
        all(row.get("source_url") or row.get("source_id") for row in commercial_rows)
        if commercial_rows
        else "information_missing:commercial_research" in commercial_text
    )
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
    function_matrix = _read_csv(directory_path / "health_function_matrix.csv") if (directory_path / "health_function_matrix.csv").exists() else []
    checks["fixed_24_function_matrix_complete"] = (
        len(function_matrix) == 24
        and len({row.get("function_id") for row in function_matrix}) == 24
        and all(row.get("match_state") in {"true", "false", "unknown"} for row in function_matrix)
    )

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
