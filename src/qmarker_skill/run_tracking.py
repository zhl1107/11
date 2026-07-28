from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .utils import DEFAULT_CONFIG_DIR, dump_json, load_json, sha256_file, utc_now_iso


def create_run_id() -> str:
    return (
        f"RUN-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-"
        f"{secrets.token_hex(3).upper()}"
    )


def _tracked_files(project: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in project.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(project).as_posix()
        if relative.startswith("outputs/runs/") or relative.startswith(".qmarker_runtime/"):
            continue
        hashes[relative] = sha256_file(path)
    return hashes


def _hash_group(project: Path, directory: str) -> dict[str, str]:
    if directory == "config":
        hashes: dict[str, str] = {}
        for default in DEFAULT_CONFIG_DIR.glob("*"):
            if not default.is_file():
                continue
            override = project / "config" / default.name
            chosen = override if override.exists() else default
            key = (
                override.relative_to(project).as_posix()
                if override.exists()
                else f"@package/config/{default.name}"
            )
            hashes[key] = sha256_file(chosen)
        return hashes
    root = project / directory
    if not root.exists():
        return {}
    return {
        path.relative_to(project).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _current_web_run_id(project: Path) -> str | None:
    path = project / "inputs" / "web_access_status.json"
    if not path.exists():
        return None
    value = load_json(path)
    return value.get("web_run_id") if isinstance(value, dict) else None


class RunTracker:
    def __init__(self, project: str | Path, command: str):
        self.project = Path(project).resolve()
        self.command = command
        self.run_id = create_run_id()
        self.started_at = utc_now_iso()
        self.before = _tracked_files(self.project)
        self.directory = self.project / "outputs" / "runs" / self.run_id
        self.directory.mkdir(parents=True, exist_ok=True)
        self._write("running")

    def _manifest(
        self,
        status: str,
        *,
        error: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        after = _tracked_files(self.project)
        created = sorted(set(after) - set(self.before))
        modified = sorted(
            path for path in set(after) & set(self.before) if after[path] != self.before[path]
        )
        imported_ids: list[str] = []
        if result:
            for key in (
                "search_run_ids",
                "result_ids",
                "source_record_ids",
                "imported_record_ids",
            ):
                value = result.get(key)
                if isinstance(value, list):
                    imported_ids.extend(str(item) for item in value)
        try:
            from .project_management import ensure_project_identity

            project_id = ensure_project_identity(self.project).get("project_id")
        except Exception:
            project_id = None
        return {
            "project_id": project_id,
            "run_id": self.run_id,
            "command": self.command,
            "started_at": self.started_at,
            "finished_at": utc_now_iso() if status != "running" else None,
            "status": status,
            "code_version": __version__,
            "config_hashes": _hash_group(self.project, "config"),
            "input_hashes": _hash_group(self.project, "inputs"),
            "web_run_id": _current_web_run_id(self.project),
            "created_files": created,
            "modified_files": modified,
            "imported_record_ids": sorted(set(imported_ids)),
            "error": error,
        }

    def _write(
        self,
        status: str,
        *,
        error: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = self._manifest(status, error=error, result=result)
        dump_json(self.directory / "run_manifest.json", payload)
        return payload

    def complete(self, result: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._write("completed", result=result)

    def fail(self, error: Exception | str) -> dict[str, Any]:
        return self._write("failed", error=str(error))
