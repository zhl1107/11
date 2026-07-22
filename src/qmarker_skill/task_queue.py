from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .scoring import load_ranking
from .utils import QMarkerError, dump_json, load_json


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def queue_path(project: str | Path) -> Path:
    return Path(project).resolve() / "outputs" / "task_queue.json"


def initialize_queue(project: str | Path, *, force: bool = False) -> dict[str, Any]:
    path = queue_path(project)
    ranking = load_ranking(project)
    previous = load_json(path) if path.exists() and not force else {"tasks": []}
    previous_by_name = {task["compound_name"]: task for task in previous.get("tasks", [])}
    tasks = []
    for row in ranking:
        old = previous_by_name.get(row["canonical_name"], {})
        tasks.append(
            {
                "rank": row["rank"],
                "compound_name": row["canonical_name"],
                "status": old.get("status", "pending"),
                "attempts": int(old.get("attempts", 0)),
                "last_error": old.get("last_error"),
                "updated_at": old.get("updated_at"),
            }
        )
    queue = {"version": 1, "created_at": previous.get("created_at") or _now(), "updated_at": _now(), "tasks": tasks}
    dump_json(path, queue)
    return queue


def load_queue(project: str | Path) -> dict[str, Any]:
    path = queue_path(project)
    return load_json(path) if path.exists() else initialize_queue(project)


def run_queue(
    project: str | Path,
    worker: Callable[[str], None],
    *,
    top_n: int | None = None,
    skip_failed: bool = False,
    compound: str | None = None,
) -> dict[str, Any]:
    queue = initialize_queue(project)
    tasks = queue["tasks"]
    if compound:
        selected = [task for task in tasks if task["compound_name"].casefold() == compound.casefold()]
        if not selected:
            raise QMarkerError(f"队列中未找到成分: {compound}")
        selected[0]["status"] = "pending"
        selected[0]["last_error"] = None
    else:
        eligible = [task for task in tasks if task["status"] == "pending" or (task["status"] == "failed" and not skip_failed)]
        selected = eligible[:top_n] if top_n is not None else eligible

    for task in selected:
        task["status"] = "running"
        task["attempts"] += 1
        task["updated_at"] = _now()
        queue["updated_at"] = _now()
        dump_json(queue_path(project), queue)
        try:
            worker(task["compound_name"])
        except Exception as exc:
            task["status"] = "failed"
            task["last_error"] = f"{type(exc).__name__}: {exc}"
            task["updated_at"] = _now()
            dump_json(queue_path(project), queue)
            if not skip_failed:
                break
        else:
            task["status"] = "completed"
            task["last_error"] = None
            task["updated_at"] = _now()
            dump_json(queue_path(project), queue)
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

