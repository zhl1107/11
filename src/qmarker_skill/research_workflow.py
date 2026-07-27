from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .candidate_discovery import discover_candidates
from .compound_normalization import SOURCE_TYPES, name_key
from .deep_research import SEARCH_FIELDS, STUDY_FIELDS
from .input_parser import load_aliases, load_file, load_project, map_columns, record_list
from .health_functions import load_research_scope
from .scoring import load_ranking
from .task_queue import load_queue
from .utils import QMarkerError, as_bool, dump_json, slugify, write_csv, write_text
from .web_access import require_live_web_access


DISCOVERY_FIELDS = [
    "record_id", "compound_name", "canonical_name", "alias", "inchikey", "cas", "pubchem_cid", "formula",
    "molecular_weight", "chemical_class", "reference_standard_available", "reference_standard_supplier",
    "reference_standard_grade", "reference_standard_source", "source_type", "source_title", "source_id", "doi",
    "source_url", "target_plant", "plant_part", "extraction_method", "is_direct_evidence",
    "is_related_species", "identity_confidence", "needs_review", "research_status", "accessed",
]

COMMERCIAL_FIELDS = [
    "commercial_id", "compound_name", "topic", "summary", "observation_type", "company_or_product",
    "geography", "grade", "quantity_basis", "price", "currency", "unit", "source_title", "source_url",
    "source_id", "as_of", "accessed", "limitation",
]

RESEARCH_DOMAINS = [
    "identity_and_quality", "content_and_process", "efficacy", "safety", "regulatory", "commercial", "patent",
]


def _save_manifest_input(project: Path, key: str, relative: str) -> None:
    path = project / "project.yaml"
    manifest = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    manifest.setdefault("input_files", {})[key] = relative
    path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _plant_terms(context: dict[str, Any]) -> list[str]:
    plant = context["manifest"].get("plant") or {}
    values = [plant.get("name"), *(plant.get("synonyms") or [])]
    return [str(value).strip() for value in values if str(value or "").strip()]


def create_discovery_plan(project: str | Path) -> dict[str, Any]:
    from .web_access import web_access_status
    web = web_access_status(project)
    context = load_project(project)
    project_path: Path = context["path"]
    plant = context["manifest"].get("plant") or {}
    names = _plant_terms(context)
    species = " OR ".join(f'"{name}"' for name in names) or "plant_name_missing"
    part = str(plant.get("part") or "plant_part_missing")
    process = str(plant.get("extraction_method") or "extraction_method_missing")
    scopes = [
        ("taxonomy", f"{species} synonym accepted botanical name"),
        ("chemistry", f"({species}) {part} phytochemical constituents {process}"),
        ("quality_markers", f"({species}) {part} quality marker Q-marker pharmacopoeia standard"),
        ("official_standard", f"({species}) {part} official pharmacopoeia monograph marker"),
        ("activity", f"({species}) {part} active constituents mechanism"),
        ("database", f"({species}) chemical constituents database"),
        ("related_species", f"related species of ({species}) {part} constituents only if direct evidence is sparse"),
    ]
    tasks = [
        {
            "task_id": f"D-{index:02d}", "scope": scope, "query": query, "status": "pending",
            "instructions": "Search, open the substantive source, verify the target species/part/matrix, then write one row per candidate-source relation.",
        }
        for index, (scope, query) in enumerate(scopes, start=1)
    ]
    output = project_path / "outputs" / "research_tasks"
    output.mkdir(parents=True, exist_ok=True)
    result = {
        "workflow": "codex_online_discovery",
        "network_execution": "required_by_codex_not_python",
        "web_access": web,
        "plant": plant,
        "tasks": tasks,
        "writeback_file": "inputs/discovery_candidates.csv",
        "required_fields": DISCOVERY_FIELDS,
        "rules": [
            "Do not use search-result snippets as evidence.",
            "Unknown experimental peaks remain unknown and needs_review; never assign a compound name automatically.",
            "Related-species records are indirect, needs_review, and cannot establish target-plant presence.",
            "Record a direct URL or DOI and preserve negative or unresolved searches.",
        ],
    }
    dump_json(output / "discovery_plan.json", result)
    template = project_path / "inputs" / "discovery_candidates.csv"
    if not template.exists():
        write_csv(template, [], DISCOVERY_FIELDS)
    lines = [
        "# Candidate discovery plan", "", f"- Plant: {plant.get('name') or 'information_missing'}",
        f"- Part: {part}", f"- Extraction: {process}",
        "- Execution boundary: Codex performs online research; Python only validates and imports the writeback.", "",
        "## Tasks", "",
    ]
    lines.extend(f"- `{task['task_id']}` {task['scope']}: `{task['query']}`" for task in tasks)
    lines.extend(["", "## Writeback", "", "Write one auditable source relation per row to `inputs/discovery_candidates.csv`, then run `qmarker import-discovery --project <path>`. "])
    write_text(output / "discovery_plan.md", "\n".join(lines))
    return result


def _normalize_discovery_row(row: dict[str, Any], index: int) -> dict[str, Any]:
    name = str(row.get("compound_name") or row.get("name") or "").strip()
    canonical = str(row.get("canonical_name") or name).strip()
    if not name:
        raise QMarkerError(f"Discovery row {index} is missing compound_name")
    unknown = any(token in name.casefold() for token in ("unknown", "unidentified", "未知"))
    if unknown and canonical and name_key(canonical) != name_key(name):
        raise QMarkerError(f"Discovery row {index} attempts to automatically name an unknown peak")
    source_type = str(row.get("source_type") or "literature_reported").strip()
    if source_type not in SOURCE_TYPES:
        raise QMarkerError(f"Discovery row {index} has invalid source_type: {source_type}")
    source_title = str(row.get("source_title") or "").strip()
    source_locator = row.get("doi") or row.get("source_url") or row.get("source_id")
    if not source_title or not source_locator:
        raise QMarkerError(f"Discovery row {index} requires source_title and DOI/URL/source_id")
    locator_text = str(source_locator).lower()
    if any(pattern in locator_text for pattern in ("google.com/search", "scholar.google.", "bing.com/search", "search.yahoo.com")):
        raise QMarkerError(f"Discovery row {index} uses a search-result page instead of a substantive source")
    related = as_bool(row.get("is_related_species")) or source_type == "related_species_inferred"
    confidence = str(row.get("identity_confidence") or "not_assessed").strip().lower()
    needs_review = as_bool(row.get("needs_review")) or unknown or related or confidence in {"low", "unresolved", "not_assessed"}
    direct = as_bool(row.get("is_direct_evidence")) and not related
    return {
        **{field: row.get(field) for field in DISCOVERY_FIELDS},
        "record_id": row.get("record_id") or f"DISC-{index:04d}",
        "compound_name": name,
        "canonical_name": canonical,
        "source_type": source_type,
        "source_title": source_title,
        "is_direct_evidence": direct,
        "is_related_species": related,
        "identity_confidence": confidence,
        "needs_review": needs_review,
        "research_status": row.get("research_status") or "source_opened",
        "accessed": row.get("accessed") or date.today().isoformat(),
    }


def import_discovery_results(project: str | Path, source: str | Path | None = None) -> dict[str, Any]:
    project_path = Path(project).resolve()
    source_path = Path(source).resolve() if source else project_path / "inputs" / "discovery_candidates.csv"
    if not source_path.exists():
        raise QMarkerError(f"Discovery writeback file does not exist: {source_path}")
    aliases = load_aliases(project_path)
    rows = map_columns(record_list(load_file(source_path)), aliases)
    normalized = [_normalize_discovery_row(row, index) for index, row in enumerate(rows, start=1)]
    destination = project_path / "inputs" / "discovery_candidates.csv"
    existing: list[dict[str, Any]] = []
    if destination.exists() and source_path != destination:
        existing = record_list(load_file(destination))
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in [*existing, *normalized]:
        key = (name_key(row.get("compound_name")), str(row.get("source_type") or ""), str(row.get("doi") or row.get("source_url") or row.get("source_id") or ""))
        merged[key] = row
    write_csv(destination, list(merged.values()), DISCOVERY_FIELDS)
    _save_manifest_input(project_path, "discovery_candidates", "inputs/discovery_candidates.csv")
    candidates = discover_candidates(project_path)
    return {"imported_source_records": len(normalized), "candidate_count": len(candidates), "output": str(destination)}


def create_compound_research_plan(project: str | Path, compound_name: str) -> dict[str, Any]:
    from .web_access import web_access_status
    web = web_access_status(project)
    context = load_project(project)
    project_path: Path = context["path"]
    plant = context["manifest"].get("plant") or {}
    base = f'"{compound_name}"'
    queries = {
        "identity_and_quality": f"{base} identity CAS PubChem analytical standard {plant.get('name') or ''}",
        "content_and_process": f"{base} content {plant.get('name') or ''} {plant.get('part') or ''} {plant.get('extraction_method') or ''}",
        "safety": f"{base} toxicity genotoxicity adverse event irritation sensitization exposure dose",
        "regulatory": f"{base} {plant.get('name') or ''} China official ingredient catalogue regulation claim",
        "commercial": f"{base} product supplier competitor price grade quantity market application",
        "patent": f"{base} extract process patent claims family legal status",
    }
    tasks = [
        {"domain": domain, "query": query, "status": "pending", "writeback": "inputs/study_evidence.csv" if domain not in {"commercial"} else "inputs/commercial_evidence.csv"}
        for domain, query in queries.items()
    ]
    scope = load_research_scope(project_path)
    for function in scope["functions"]:
        tasks.append(
            {
                "domain": "efficacy",
                "function_id": function["function_id"],
                "official_function_name": function["official_function_name"],
                "query": (
                    f'{base} "{function["official_function_name"]}" '
                    "mechanism cell animal human clinical negative null result"
                ),
                "status": "pending",
                "writeback": "inputs/study_evidence.csv",
            }
        )
    directory = project_path / "outputs" / "research_tasks" / slugify(compound_name)
    directory.mkdir(parents=True, exist_ok=True)
    plan = {
        "compound_name": compound_name,
        "web_access": web,
        "research_scope": {
            "mode": scope["mode"],
            "scope_version": scope["scope_version"],
            "allow_other_health_functions": scope["allow_other_health_functions"],
            "function_count": len(scope["functions"]),
        },
        "workflow": ["search", "open_source", "extract_study_record", "log_search", "audit", "generate_report", "validate_package"],
        "tasks": tasks,
        "study_fields": STUDY_FIELDS,
        "commercial_fields": COMMERCIAL_FIELDS,
        "search_fields": SEARCH_FIELDS,
        "prohibitions": [
            "search snippets are not evidence",
            "unsourced statements remain information_missing",
            "docking and network pharmacology are low support only",
            "out-of-scope health activities cannot affect scoring, ranking, markers, or health-food routing",
        ],
    }
    dump_json(directory / "research_plan.json", plan)
    return plan


def next_research_task(project: str | Path) -> dict[str, Any]:
    ranking = load_ranking(project)
    queue = load_queue(project)
    by_name = {task["compound_name"]: task for task in queue.get("tasks", [])}
    row = next((item for item in ranking if by_name.get(item["canonical_name"], {}).get("status") not in {"completed", "skipped"}), None)
    if row is None:
        return {"status": "complete", "message": "No pending compound research tasks."}
    plan = create_compound_research_plan(project, row["canonical_name"])
    return {"status": "pending", "rank": row["rank"], "compound_name": row["canonical_name"], "plan": plan}


def _append_records(destination: Path, rows: list[dict[str, Any]], fields: list[str], identity_fields: tuple[str, ...]) -> int:
    existing: list[dict[str, Any]] = []
    if destination.exists():
        with destination.open("r", encoding="utf-8-sig", newline="") as handle:
            existing = list(csv.DictReader(handle))
    merged: dict[tuple[str, ...], dict[str, Any]] = {}
    for row in [*existing, *rows]:
        key = tuple(str(row.get(field) or "").strip().casefold() for field in identity_fields)
        merged[key] = {field: row.get(field) for field in fields}
    write_csv(destination, list(merged.values()), fields)
    return len(rows)


def import_research_results(project: str | Path, source: str | Path, kind: str) -> dict[str, Any]:
    project_path = Path(project).resolve()
    source_path = Path(source).resolve()
    rows = record_list(load_file(source_path))
    if kind == "search_log":
        for row in rows:
            row["database_or_search_engine"] = row.get("database_or_search_engine") or row.get("database")
            row["searched_at"] = row.get("searched_at") or row.get("date_searched")
            row["included_sources"] = row.get("included_sources") or row.get("included")
            row["excluded_sources"] = row.get("excluded_sources") or row.get("exclusions")
            row["search_status"] = row.get("search_status") or row.get("status")
    definitions = {
        "study_evidence": (STUDY_FIELDS, ("study_id",), "inputs/study_evidence.csv"),
        "commercial_evidence": (COMMERCIAL_FIELDS, ("commercial_id", "source_url"), "inputs/commercial_evidence.csv"),
        "search_log": (SEARCH_FIELDS, ("search_id",), "inputs/search_log.csv"),
    }
    if kind not in definitions:
        raise QMarkerError(f"Unknown research import kind: {kind}")
    fields, identity_fields, relative = definitions[kind]
    destination = project_path / relative
    imported = _append_records(destination, rows, fields, identity_fields)
    _save_manifest_input(project_path, kind, relative)
    return {"kind": kind, "imported_records": imported, "output": str(destination)}
