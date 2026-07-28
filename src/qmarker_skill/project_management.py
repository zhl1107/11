from __future__ import annotations

import os
import secrets
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from . import __version__
from .input_parser import load_file, record_list
from .utils import (
    DEFAULT_CONFIG_DIR,
    QMarkerError,
    canonical_hash,
    dump_json,
    load_json,
    load_yaml,
    read_jsonl,
    sha256_file,
    utc_now_iso,
    write_jsonl,
)


PROJECT_STAGES = (
    "created",
    "inspected",
    "web_verified",
    "candidate_discovery",
    "candidate_review",
    "extract_function_screening",
    "candidate_deep_research",
    "route_evaluation",
    "standardization",
    "economics",
    "report_validation",
    "completed",
    "needs_review",
    "frozen",
    "archived",
)
CORE_INPUT_KEYS = {
    "discovery_candidates",
    "study_evidence",
    "commercial_evidence",
    "content_evidence",
    "cost_parameters",
}
LEDGER_FILES = (
    "inputs/search_runs.jsonl",
    "inputs/search_results.jsonl",
    "inputs/source_records.jsonl",
    "inputs/web_access_attestations.jsonl",
)


def _registry_path() -> Path:
    override = os.environ.get("QMARKER_PROJECT_REGISTRY")
    return (
        Path(override).expanduser().resolve()
        if override
        else Path.home() / ".qmarker" / "projects.json"
    )


def _project_id() -> str:
    return f"PRJ-{date.today():%Y%m%d}-{secrets.token_hex(4).upper()}"


def _write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def ensure_project_identity(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    manifest_path = project_path / "project.yaml"
    if not manifest_path.exists():
        raise QMarkerError(f"Project manifest not found: {manifest_path}")
    manifest = load_yaml(manifest_path)
    changed = False
    now = utc_now_iso()
    defaults = {
        "project_id": _project_id(),
        "project_name": manifest.get("project_name") or project_path.name,
        "created_at": now,
        "updated_at": now,
        "project_status": "created",
        "current_stage": "created",
        "research_mode": manifest.get("research_mode") or "live_research_mode",
        "research_cutoff_date": manifest.get("research_cutoff_date"),
    }
    for key, value in defaults.items():
        if manifest.get(key) in (None, ""):
            manifest[key] = value
            changed = True
    if changed:
        manifest["updated_at"] = now
        _write_manifest(manifest_path, manifest)
    register_project(project_path, manifest=manifest)
    return manifest


def create_project(
    project: str | Path,
    *,
    project_name: str,
    plant_name: str = "",
    plant_part: str = "",
    extraction_method: str = "",
    research_mode: str = "live_research_mode",
) -> dict[str, Any]:
    project_path = Path(project).resolve()
    if project_path.exists() and any(project_path.iterdir()):
        raise QMarkerError(f"Project directory is not empty: {project_path}")
    project_path.mkdir(parents=True, exist_ok=True)
    (project_path / "inputs").mkdir()
    (project_path / "outputs").mkdir()
    manifest = {
        "project_id": _project_id(),
        "project_name": project_name,
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "project_status": "created",
        "current_stage": "created",
        "research_mode": research_mode,
        "research_cutoff_date": None,
        "plant": {
            "name": plant_name,
            "part": plant_part,
            "extraction_method": extraction_method,
        },
        "input_files": {
            "search_runs": "inputs/search_runs.jsonl",
            "search_results": "inputs/search_results.jsonl",
            "source_records": "inputs/source_records.jsonl",
            "web_access_attestations": "inputs/web_access_attestations.jsonl",
        },
    }
    _write_manifest(project_path / "project.yaml", manifest)
    for relative in LEDGER_FILES:
        (project_path / relative).touch()
    register_project(project_path, manifest=manifest)
    return {"project_id": manifest["project_id"], "project_path": str(project_path)}


def _load_registry() -> list[dict[str, Any]]:
    path = _registry_path()
    if not path.exists():
        return []
    value = load_json(path)
    return value if isinstance(value, list) else value.get("projects", [])


def _save_registry(rows: list[dict[str, Any]]) -> None:
    path = _registry_path()
    temporary = path.with_suffix(path.suffix + ".tmp")
    dump_json(temporary, {"registry_version": 1, "projects": rows})
    temporary.replace(path)


def _count_records(path: Path) -> int:
    if not path.exists():
        return 0
    if path.suffix == ".jsonl":
        return len(read_jsonl(path))
    return len(record_list(load_file(path)))


def derive_project_status(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    manifest = load_yaml(project_path / "project.yaml")
    queue_path = project_path / "outputs" / "task_queue.json"
    queue = load_json(queue_path) if queue_path.exists() else {"tasks": []}
    tasks = queue.get("tasks", [])
    validation_path = project_path / "outputs" / "project_validation.json"
    validation = load_json(validation_path) if validation_path.exists() else {}
    if manifest.get("project_status") == "archived":
        stage = "archived"
    elif validation.get("valid") is False:
        stage = "needs_review"
    elif (project_path / "inputs" / "frozen_evidence_manifest.json").exists():
        stage = "frozen"
    elif any(task.get("status") in {"needs_review", "failed"} for task in tasks):
        stage = "needs_review"
    elif (project_path / "outputs" / "final_project_report.docx").exists():
        stage = "completed"
    elif (project_path / "outputs" / "final_project_report.md").exists():
        stage = "report_validation"
    elif (project_path / "outputs" / "cost_model.xlsx").exists() or (
        project_path / "outputs" / "economics.json"
    ).exists():
        stage = "economics"
    elif (project_path / "outputs" / "standardized_extract_specification.xlsx").exists():
        stage = "standardization"
    elif (project_path / "outputs" / "product_route_report.md").exists():
        stage = "route_evaluation"
    elif (project_path / "outputs" / "task_queue.json").exists():
        if tasks and all(task.get("status") in {"completed", "skipped"} for task in tasks):
            stage = "route_evaluation"
        else:
            stage = "candidate_deep_research"
    elif (project_path / "outputs" / "candidate_ranking.json").exists():
        stage = "candidate_review"
    elif (project_path / "outputs" / "extract_health_function_matrix.json").exists():
        stage = "extract_function_screening"
    elif (project_path / "outputs" / "candidate_pool.csv").exists():
        stage = "candidate_discovery"
    elif (project_path / "outputs" / "web_access_status.json").exists():
        web = load_json(project_path / "outputs" / "web_access_status.json")
        stage = "web_verified" if web.get("web_access_verified") else "inspected"
    elif (project_path / "outputs" / "data_quality_report.md").exists():
        stage = "inspected"
    else:
        stage = "created"
    candidate_count = _count_records(project_path / "outputs" / "candidate_pool.csv")
    evidence_count = sum(
        _count_records(project_path / relative)
        for relative in (
            "inputs/study_evidence.csv",
            "inputs/content_evidence.csv",
            "inputs/commercial_evidence.csv",
        )
    )
    open_review_count = sum(
        task.get("status") in {"needs_review", "failed"} for task in tasks
    )
    completed = sum(task.get("status") in {"completed", "skipped"} for task in tasks)
    progress = round(100 * completed / len(tasks), 1) if tasks else (100.0 if stage == "completed" else 0.0)
    return {
        "project_id": manifest.get("project_id"),
        "project_name": manifest.get("project_name") or project_path.name,
        "project_path": str(project_path),
        "plant_name": (manifest.get("plant") or {}).get("name"),
        "project_status": stage,
        "current_stage": stage,
        "progress": progress,
        "last_run_at": _latest_run_time(project_path),
        "candidate_count": candidate_count,
        "evidence_count": evidence_count,
        "open_review_count": open_review_count,
    }


def _latest_run_time(project: Path) -> str | None:
    finished = [
        str(value)
        for path in (project / "outputs" / "runs").glob("*/run_manifest.json")
        if (value := load_json(path).get("finished_at"))
    ]
    return max(finished) if finished else None


def register_project(project: str | Path, *, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    project_path = Path(project).resolve()
    if manifest is None:
        manifest = load_yaml(project_path / "project.yaml")
    if not manifest.get("project_id"):
        return {}
    status = derive_project_status(project_path)
    if (
        manifest.get("project_status") != status["project_status"]
        or manifest.get("current_stage") != status["current_stage"]
    ):
        manifest["project_status"] = status["project_status"]
        manifest["current_stage"] = status["current_stage"]
        manifest["updated_at"] = utc_now_iso()
        _write_manifest(project_path / "project.yaml", manifest)
    rows = _load_registry()
    duplicate = next(
        (
            row
            for row in rows
            if row.get("project_id") == manifest["project_id"]
            and Path(str(row.get("project_path") or "")).resolve() != project_path
            and Path(str(row.get("project_path") or "")).exists()
        ),
        None,
    )
    if duplicate:
        raise QMarkerError(
            f"Duplicate project_id {manifest['project_id']} is already registered at "
            f"{duplicate.get('project_path')}"
        )
    by_id = {row.get("project_id"): row for row in rows}
    by_id[manifest["project_id"]] = status
    _save_registry(sorted(by_id.values(), key=lambda row: str(row.get("created_at") or row.get("project_id"))))
    return status


def list_projects() -> list[dict[str, Any]]:
    refreshed: list[dict[str, Any]] = []
    for row in _load_registry():
        path = Path(str(row.get("project_path") or ""))
        if path.exists() and (path / "project.yaml").exists():
            try:
                refreshed.append(derive_project_status(path))
            except Exception:
                refreshed.append({**row, "project_status": "needs_review"})
        else:
            refreshed.append({**row, "project_status": "missing"})
    _save_registry(refreshed)
    return refreshed


def update_manifest_status(project: str | Path, status: str) -> dict[str, Any]:
    if status not in PROJECT_STAGES:
        raise QMarkerError(f"Invalid project status: {status}")
    project_path = Path(project).resolve()
    manifest = ensure_project_identity(project_path)
    manifest["project_status"] = status
    manifest["current_stage"] = status
    manifest["updated_at"] = utc_now_iso()
    _write_manifest(project_path / "project.yaml", manifest)
    register_project(project_path, manifest=manifest)
    return manifest


def validate_project(project: str | Path, *, migrate: bool = True) -> dict[str, Any]:
    project_path = Path(project).resolve()
    manifest = ensure_project_identity(project_path)
    migration = None
    if migrate:
        from .migration import migrate_legacy_project

        migration = migrate_legacy_project(project_path)
    errors: list[str] = []
    project_id = manifest["project_id"]
    for relative in LEDGER_FILES:
        for index, row in enumerate(read_jsonl(project_path / relative), start=1):
            if row.get("project_id") != project_id:
                errors.append(f"{relative}:{index}:project_id_mismatch")
    for key, relative in (manifest.get("input_files") or {}).items():
        if key not in CORE_INPUT_KEYS:
            continue
        path = project_path / str(relative)
        if not path.exists():
            continue
        loaded = load_file(path)
        rows = (
            [loaded]
            if key == "cost_parameters" and isinstance(loaded, dict)
            else record_list(loaded)
        )
        for index, row in enumerate(rows, start=1):
            if row.get("project_id") != project_id:
                errors.append(f"{relative}:{index}:project_id_mismatch")
    frozen_path = project_path / "inputs" / "frozen_evidence_manifest.json"
    frozen = validate_frozen_manifest(project_path) if frozen_path.exists() else None
    if frozen and not frozen["valid"]:
        errors.extend(frozen["errors"])
    validation_payload = {
        "valid": not errors,
        "project_id": project_id,
        "errors": errors,
        "validated_at": utc_now_iso(),
    }
    dump_json(project_path / "outputs" / "project_validation.json", validation_payload)
    if errors:
        update_manifest_status(project_path, "needs_review")
    status = derive_project_status(project_path)
    return {
        "valid": not errors,
        "project_id": project_id,
        "status": status,
        "errors": errors,
        "migration": migration,
    }


def clone_project(source: str | Path, target: str | Path, *, project_name: str | None = None) -> dict[str, Any]:
    source_path = Path(source).resolve()
    target_path = Path(target).resolve()
    if target_path.exists():
        raise QMarkerError(f"Clone target already exists: {target_path}")
    shutil.copytree(
        source_path,
        target_path,
        ignore=shutil.ignore_patterns(
            "outputs",
            "inputs",
            ".qmarker_runtime",
            "frozen_evidence_manifest.json",
        ),
    )
    (target_path / "inputs").mkdir(exist_ok=True)
    manifest = load_yaml(target_path / "project.yaml")
    manifest.update(
        {
            "project_id": _project_id(),
            "project_name": project_name or f"{manifest.get('project_name', source_path.name)} clone",
            "created_at": utc_now_iso(),
            "updated_at": utc_now_iso(),
            "project_status": "created",
            "current_stage": "created",
            "research_cutoff_date": None,
        }
    )
    manifest.pop("frozen_evidence", None)
    manifest["input_files"] = {
        "search_runs": "inputs/search_runs.jsonl",
        "search_results": "inputs/search_results.jsonl",
        "source_records": "inputs/source_records.jsonl",
        "web_access_attestations": "inputs/web_access_attestations.jsonl",
    }
    _write_manifest(target_path / "project.yaml", manifest)
    (target_path / "outputs").mkdir(exist_ok=True)
    for relative in LEDGER_FILES:
        path = target_path / relative
        path.touch()
    register_project(target_path, manifest=manifest)
    return {"project_id": manifest["project_id"], "project_path": str(target_path)}


def _hash_files(project: Path, paths: list[Path]) -> dict[str, str]:
    return {
        path.relative_to(project).as_posix(): sha256_file(path)
        for path in sorted(paths)
        if path.exists() and path.is_file()
    }


def freeze_project(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    manifest = ensure_project_identity(project_path)
    evidence_paths = [
        path
        for path in (project_path / "inputs").glob("*")
        if path.is_file()
        and path.name
        not in {
            "frozen_evidence_manifest.json",
            "web_access_status.json",
            "web_access_attestations.jsonl",
        }
        and path.name not in {"search_runs.jsonl", "search_results.jsonl", "source_records.jsonl"}
    ]
    if not evidence_paths:
        raise QMarkerError("Cannot freeze a project with no evidence/input files")
    config_hashes: dict[str, str] = {}
    for default in DEFAULT_CONFIG_DIR.glob("*"):
        if not default.is_file():
            continue
        override = project_path / "config" / default.name
        chosen = override if override.exists() else default
        key = (
            override.relative_to(project_path).as_posix()
            if override.exists()
            else f"@package/config/{default.name}"
        )
        config_hashes[key] = sha256_file(chosen)
    ledger_paths = [project_path / relative for relative in LEDGER_FILES]
    cutoff = manifest.get("research_cutoff_date") or date.today().isoformat()
    payload = {
        "project_id": manifest["project_id"],
        "freeze_id": f"FRZ-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}",
        "frozen_at": utc_now_iso(),
        "original_research_cutoff_date": cutoff,
        "evidence_file_hashes": _hash_files(project_path, evidence_paths),
        "config_file_hashes": config_hashes,
        "search_ledger_hashes": _hash_files(project_path, ledger_paths),
        "code_version": __version__,
    }
    payload["manifest_hash"] = canonical_hash(payload)
    dump_json(project_path / "inputs" / "frozen_evidence_manifest.json", payload)
    manifest["research_mode"] = "frozen_evidence_recompute_mode"
    manifest["project_status"] = "frozen"
    manifest["current_stage"] = "frozen"
    manifest["updated_at"] = utc_now_iso()
    manifest["original_research_cutoff_date"] = cutoff
    manifest["frozen_evidence"] = {
        "evidence_frozen": True,
        "freeze_id": payload["freeze_id"],
        "original_research_cutoff_date": cutoff,
    }
    _write_manifest(project_path / "project.yaml", manifest)
    register_project(project_path, manifest=manifest)
    return payload


def validate_frozen_manifest(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    path = project_path / "inputs" / "frozen_evidence_manifest.json"
    if not path.exists():
        return {"valid": False, "errors": ["frozen_manifest_missing"]}
    frozen = load_json(path)
    errors: list[str] = []
    manifest = load_yaml(project_path / "project.yaml")
    if frozen.get("project_id") != manifest.get("project_id"):
        errors.append("frozen_manifest_project_id_mismatch")
    for section in ("evidence_file_hashes", "config_file_hashes", "search_ledger_hashes"):
        for relative, expected in (frozen.get(section) or {}).items():
            target = (
                DEFAULT_CONFIG_DIR / relative.removeprefix("@package/config/")
                if relative.startswith("@package/config/")
                else project_path / relative
            )
            if not target.exists():
                errors.append(f"frozen_file_missing:{relative}")
            elif sha256_file(target) != expected:
                errors.append(f"frozen_file_modified:{relative}")
    expected_manifest_hash = frozen.get("manifest_hash")
    comparable = {key: value for key, value in frozen.items() if key != "manifest_hash"}
    if expected_manifest_hash != canonical_hash(comparable):
        errors.append("frozen_manifest_integrity_failed")
    return {"valid": not errors, "errors": errors, "freeze_id": frozen.get("freeze_id")}


def archive_project(project: str | Path) -> dict[str, Any]:
    manifest = update_manifest_status(project, "archived")
    return {"project_id": manifest["project_id"], "project_status": "archived"}


def create_source_reuse_record(
    target_project: str | Path,
    source_project: str | Path,
    source_record_id: str,
    *,
    plant_review: str,
    plant_part_review: str,
    extraction_review: str,
    evidence_object_review: str,
    function_review: str,
    directness_review: str,
    cutoff_review: str,
) -> dict[str, Any]:
    target_path = Path(target_project).resolve()
    source_path = Path(source_project).resolve()
    target = ensure_project_identity(target_path)
    source = ensure_project_identity(source_path)
    if target["project_id"] == source["project_id"]:
        raise QMarkerError("Cross-project reuse requires two different project IDs")
    source_row = next(
        (
            row
            for row in read_jsonl(source_path / "inputs" / "source_records.jsonl")
            if row.get("source_record_id") == source_record_id
        ),
        None,
    )
    if not source_row:
        raise QMarkerError(f"Source record not found: {source_record_id}")
    reviews = {
        "plant_review": plant_review,
        "plant_part_review": plant_part_review,
        "extraction_review": extraction_review,
        "evidence_object_review": evidence_object_review,
        "function_review": function_review,
        "directness_review": directness_review,
        "cutoff_review": cutoff_review,
    }
    if any(not str(value).strip() for value in reviews.values()):
        raise QMarkerError("Every cross-project reuse review field is required")
    record = {
        "project_id": target["project_id"],
        "reuse_id": f"REUSE-{secrets.token_hex(8).upper()}",
        "source_project_id": source["project_id"],
        "source_record_id": source_record_id,
        "source_url": source_row.get("url"),
        "source_title": source_row.get("title"),
        "reviewed_at": utc_now_iso(),
        **reviews,
        "reuse_status": "reviewed_indirect_only",
        "is_direct_evidence": False,
        "note": (
            "Reuse review does not import evidence or establish directness; create a new "
            "target-project source/evidence record only after target-specific verification."
        ),
    }
    path = target_path / "inputs" / "source_reuse_records.jsonl"
    write_jsonl(path, [*read_jsonl(path), record])
    return record


def resume_project(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    queue_path = project_path / "outputs" / "task_queue.json"
    recovered_tasks: list[str] = []
    if queue_path.exists():
        queue = load_json(queue_path)
        for task in queue.get("tasks", []):
            if task.get("status") == "running":
                task["status"] = "needs_review"
                task["last_error"] = "interrupted_run_recovered"
                task["updated_at"] = utc_now_iso()
                recovered_tasks.append(str(task.get("compound_name")))
        if recovered_tasks:
            queue["updated_at"] = utc_now_iso()
            dump_json(queue_path, queue)
    status = derive_project_status(project_path)
    mode = load_yaml(project_path / "project.yaml").get("research_mode")
    next_commands = {
        "created": "qmarker inspect",
        "inspected": "qmarker web-check",
        "web_verified": "qmarker discovery-plan",
        "candidate_discovery": "qmarker score",
        "candidate_review": "qmarker research",
        "candidate_deep_research": "qmarker research",
        "needs_review": "qmarker research",
        "route_evaluation": "qmarker route",
        "standardization": "qmarker economics",
        "economics": "qmarker report",
        "report_validation": "qmarker report",
        "frozen": "qmarker report",
        "completed": None,
        "archived": None,
    }
    if (
        status["current_stage"] == "inspected"
        and mode in {"synthetic_fixture", "synthetic_fixture_mode"}
    ):
        next_commands["inspected"] = "qmarker discovery-plan"
    return {
        **status,
        "recovered_interrupted_tasks": recovered_tasks,
        "resume_command": next_commands.get(status["current_stage"]),
    }
