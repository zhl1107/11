from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .input_parser import load_project
from .utils import QMarkerError, dump_json, write_text


REQUIRED_CAPABILITIES = {
    "web_search",
    "open_result_pages",
    "academic_sources",
    "databases",
    "government_sites",
    "company_sites",
    "patent_pages",
    "record_source_metadata",
}


def is_synthetic_fixture(project: str | Path) -> bool:
    manifest = load_project(project)["manifest"]
    return bool(
        manifest.get("demo_notice")
        or str(manifest.get("research_mode") or "").lower() == "synthetic_fixture"
    )


def web_access_status(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    synthetic = is_synthetic_fixture(project_path)
    declared = context["inputs"].get("web_access_status")
    if isinstance(declared, list):
        declared = declared[0] if declared else {}
    declared = declared if isinstance(declared, dict) else {}
    capabilities = {str(item) for item in declared.get("capabilities", [])}
    verification_sources = declared.get("verification_sources") or []
    source_metadata_complete = bool(verification_sources) and all(
        isinstance(item, dict)
        and bool(item.get("url"))
        and bool(item.get("title"))
        and bool(item.get("accessed"))
        and bool(item.get("page_type"))
        and "published_at" in item
        for item in verification_sources
    )
    verified = (
        declared.get("verification_status") == "web_access_verified"
        and declared.get("access_mode") == "live_search_available"
        and declared.get("live_search_available") is True
        and REQUIRED_CAPABILITIES <= capabilities
        and bool(declared.get("verified_at"))
        and source_metadata_complete
    )
    if synthetic:
        status = "synthetic_fixture_offline"
        research_status = "synthetic_fixture_not_live_research"
    elif verified:
        status = "live_search_available"
        research_status = "research_in_progress"
    else:
        status = str(declared.get("access_mode") or "web_access_unavailable")
        if status not in {"web_access_unavailable", "cached_search_only", "live_search_available"}:
            status = "web_access_unavailable"
        research_status = "blocked_no_live_web_access"
    result = {
        "web_access_status": status,
        "web_access_verified": verified,
        "live_search_available": verified,
        "synthetic_fixture": synthetic,
        "research_status": research_status,
        "verified_at": declared.get("verified_at"),
        "research_cutoff_date": declared.get("research_cutoff_date")
        or declared.get("verified_at")
        or context["manifest"].get("research_cutoff_date"),
        "capabilities_confirmed": sorted(capabilities),
        "missing_capabilities": sorted(REQUIRED_CAPABILITIES - capabilities),
        "verification_sources": verification_sources,
        "verification_source_metadata_complete": source_metadata_complete,
    }
    dump_json(project_path / "outputs" / "web_access_status.json", result)
    return result


def write_blocked_status(project: str | Path, status: dict[str, Any]) -> None:
    project_path = Path(project).resolve()
    payload = {
        **status,
        "research_status": "blocked_no_live_web_access",
        "incomplete_stages": [
            "candidate_discovery",
            "24_function_evidence_research",
            "safety_research",
            "current_regulatory_review",
            "commercial_and_patent_research",
            "price_and_cost_source_research",
        ],
        "local_only_results": "Existing project files may be inspected, but they are not verified live research.",
        "required_action": "Enable live network access in Codex, open and verify sources, then write inputs/web_access_status.json.",
        "prohibition": "Do not use model memory to fill missing literature, regulatory, market, patent, company, or price evidence.",
    }
    dump_json(project_path / "outputs" / "research_status.json", payload)
    lines = [
        "# Research status", "",
        "- research_status: `blocked_no_live_web_access`",
        f"- web_access_status: `{status['web_access_status']}`",
        f"- checked_at: `{date.today().isoformat()}`", "",
        "## Incomplete stages", "",
        *[f"- {item}" for item in payload["incomplete_stages"]], "",
        "Existing outputs are local-file results only. Enable live web access in Codex and verify substantive sources before continuing.",
        "Model memory and cached snippets must not be used as verified evidence.",
    ]
    write_text(project_path / "outputs" / "research_status.md", "\n".join(lines))


def write_in_progress_status(project: str | Path, status: dict[str, Any]) -> None:
    project_path = Path(project).resolve()
    payload = {
        **status,
        "research_status": "research_in_progress",
        "incomplete_stages": [
            "24_function_evidence_research",
            "safety_research",
            "current_regulatory_review",
            "commercial_and_patent_research",
            "price_and_cost_source_research",
        ],
        "status_note": (
            "Live-Web capability is verified. This status authorizes research to continue; "
            "it does not mean that candidate, function, regulatory, commercial, or price research is complete."
        ),
    }
    dump_json(project_path / "outputs" / "research_status.json", payload)
    lines = [
        "# Research status",
        "",
        "- research_status: `research_in_progress`",
        "- web_access_status: `live_search_available`",
        f"- verified_at: `{status.get('verified_at')}`",
        f"- research_cutoff_date: `{status.get('research_cutoff_date')}`",
        "",
        "## Stages still requiring evidence completion",
        "",
        *[f"- {item}" for item in payload["incomplete_stages"]],
        "",
        "Live-Web access has been verified, but evidence completion must still be determined from search logs, evidence ledgers, and report validation.",
    ]
    write_text(project_path / "outputs" / "research_status.md", "\n".join(lines))


def require_live_web_access(project: str | Path) -> dict[str, Any]:
    status = web_access_status(project)
    if status["synthetic_fixture"]:
        return status
    if not status["live_search_available"]:
        write_blocked_status(project, status)
        raise QMarkerError(
            "research_status: blocked_no_live_web_access. Enable live web access in Codex, "
            "verify searches and opened sources, then record inputs/web_access_status.json."
        )
    write_in_progress_status(project, status)
    return status


def create_web_access_template(project: str | Path) -> Path:
    project_path = Path(project).resolve()
    path = project_path / "inputs" / "web_access_status.json"
    if not path.exists():
        dump_json(
            path,
            {
                "verification_status": "web_access_unavailable",
                "access_mode": "web_access_unavailable",
                "live_search_available": False,
                "verified_at": None,
                "research_cutoff_date": None,
                "capabilities": sorted(REQUIRED_CAPABILITIES),
                "verification_sources": [
                    {
                        "url": None,
                        "title": None,
                        "published_at": None,
                        "accessed": None,
                        "page_type": None,
                    }
                ],
                "note": "Codex must replace this after actually testing live search and opening substantive pages.",
            },
        )
    manifest_path = project_path / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    manifest.setdefault("input_files", {})["web_access_status"] = "inputs/web_access_status.json"
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path
