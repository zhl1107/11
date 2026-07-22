from __future__ import annotations

from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .input_parser import load_aliases, load_project, map_columns, record_list


LOW_LEVEL_EVIDENCE = {"network_pharmacology", "molecular_docking", "database_prediction"}


def load_activity_evidence(project: str | Path) -> list[dict[str, Any]]:
    context = load_project(project)
    project_path: Path = context["path"]
    aliases = load_aliases(project_path)
    rows = map_columns(record_list(context["inputs"].get("activity_evidence")), aliases)
    normalized = []
    for row in rows:
        name = str(row.get("compound_name") or "").strip()
        if not name:
            continue
        evidence_type = str(row.get("evidence_type") or row.get("study_type") or "unspecified")
        source = row.get("source_id") or row.get("source_url")
        normalized.append(
            {
                **row,
                "compound_name": name,
                "compound_key": name_key(name),
                "evidence_type": evidence_type,
                "support_level": "low" if evidence_type in LOW_LEVEL_EVIDENCE else "direct_or_preclinical",
                "source_verified_in_project": bool(source),
            }
        )
    return normalized


def activity_for_candidate(candidate: dict[str, Any], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
    return [row for row in evidence if row["compound_key"] in keys]

