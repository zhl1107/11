from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .report_validation import VALIDATION_VERSION
from .scoring import load_ranking
from .utils import QMarkerError, dump_json, load_json


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def queue_path(project: str | Path) -> Path:
    return Path(project).resolve() / "outputs" / "task_queue.json"


def initialize_queue(project: str | Path, *, force: bool = False) -> dict[str, Any]:
    path = queue_path(project)
    from .project_management import ensure_project_identity

    project_id = ensure_project_identity(project)["project_id"]
    ranking = load_ranking(project)
    previous = load_json(path) if path.exists() and not force else {"tasks": []}
    previous_by_name = {task["compound_name"]: task for task in previous.get("tasks", [])}
    tasks = []
    for row in ranking:
        old = previous_by_name.get(row["canonical_name"], {})
        status = old.get("status", "pending")
        validation = old.get("validation") or {}
        if status == "completed" and (
            validation.get("status") != "pass"
            or int(validation.get("validation_version", 0)) < VALIDATION_VERSION
        ):
            status = "needs_review"
        tasks.append(
            {
                "project_id": project_id,
                "rank": row["rank"],
                "compound_name": row["canonical_name"],
                "status": status,
                "attempts": int(old.get("attempts", 0)),
                "last_error": old.get("last_error"),
                "updated_at": old.get("updated_at"),
                "validation": old.get("validation"),
            }
        )
    queue = {
        "version": 2,
        "project_id": project_id,
        "created_at": previous.get("created_at") or _now(),
        "updated_at": _now(),
        "tasks": tasks,
    }
    dump_json(path, queue)
    return queue


def load_queue(project: str | Path) -> dict[str, Any]:
    path = queue_path(project)
    return load_json(path) if path.exists() else initialize_queue(project)


def run_queue(
    project: str | Path,
    worker: Callable[[str], Any],
    *,
    top_n: int | None = None,
    skip_failed: bool = False,
    compound: str | None = None,
    validator: Callable[[str | Path, str, str | Path | None], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if validator is None:
        from .report_validation import validate_compound_package

        validator = validate_compound_package
    queue = initialize_queue(project)
    tasks = queue["tasks"]
    if compound:
        selected = [task for task in tasks if task["compound_name"].casefold() == compound.casefold()]
        if not selected:
            raise QMarkerError(f"队列中未找到成分: {compound}")
        selected[0]["status"] = "pending"
        selected[0]["last_error"] = None
    else:
        eligible = [
            task for task in tasks
            if task["status"] == "pending" or (task["status"] in {"failed", "needs_review"} and not skip_failed)
        ]
        selected = eligible[:top_n] if top_n is not None else eligible

    for task in selected:
        task["status"] = "running"
        task["attempts"] += 1
        task["updated_at"] = _now()
        queue["updated_at"] = _now()
        dump_json(queue_path(project), queue)
        try:
            package = worker(task["compound_name"])
        except Exception as exc:
            task["status"] = "failed"
            task["last_error"] = f"{type(exc).__name__}: {exc}"
            task["updated_at"] = _now()
            dump_json(queue_path(project), queue)
            if not skip_failed:
                break
        else:
            validation = validator(project, task["compound_name"], package)
            validation.setdefault("validation_version", VALIDATION_VERSION)
            task["validation"] = validation
            if validation.get("status") == "pass":
                task["status"] = "completed"
                task["last_error"] = None
            else:
                task["status"] = "needs_review"
                task["last_error"] = "report_validation_failed: " + "; ".join(validation.get("details") or [])
            task["updated_at"] = _now()
            dump_json(queue_path(project), queue)
            if task["status"] == "needs_review" and not skip_failed:
                break
    queue["updated_at"] = _now()
    dump_json(queue_path(project), queue)
    return queue


def skip_task(project: str | Path, compound: str) -> dict[str, Any]:
    queue = load_queue(project)
    for task in queue["tasks"]:
        if task["compound_name"].casefold() == compound.casefold():
            task["status"] = "skipped"
            task["updated_at"] = _now()
            dump_json(queue_path(project), queue)
            return queue
    raise QMarkerError(f"队列中未找到成分: {compound}")
