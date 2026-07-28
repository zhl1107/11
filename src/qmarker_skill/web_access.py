from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from .input_parser import load_project, record_list
from .utils import (
    QMarkerError,
    canonical_hash,
    dump_json,
    load_json,
    read_jsonl,
    write_jsonl,
    write_text,
)


LIVE_RESEARCH_MODE = "live_research_mode"
FROZEN_EVIDENCE_RECOMPUTE_MODE = "frozen_evidence_recompute_mode"
SYNTHETIC_FIXTURE_MODE = "synthetic_fixture_mode"
WEB_PROOF_TTL_HOURS = 2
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
REQUIRED_PAGE_TYPES = {"academic", "database", "government", "patent", "company"}
RUNTIME_DIRECTORY = ".qmarker_runtime"
CHALLENGE_FILENAME = "web_access_challenge.json"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def research_mode(project: str | Path) -> str:
    manifest = load_project(project)["manifest"]
    raw = str(manifest.get("research_mode") or "").strip().lower()
    if manifest.get("demo_notice") or raw in {"synthetic_fixture", SYNTHETIC_FIXTURE_MODE}:
        return SYNTHETIC_FIXTURE_MODE
    if raw in {"frozen_evidence_recompute", FROZEN_EVIDENCE_RECOMPUTE_MODE}:
        return FROZEN_EVIDENCE_RECOMPUTE_MODE
    return LIVE_RESEARCH_MODE


def is_synthetic_fixture(project: str | Path) -> bool:
    return research_mode(project) == SYNTHETIC_FIXTURE_MODE


def _challenge_path(project: str | Path) -> Path:
    return Path(project).resolve() / RUNTIME_DIRECTORY / CHALLENGE_FILENAME


def create_web_access_challenge(
    project: str | Path, *, ttl_hours: int = WEB_PROOF_TTL_HOURS
) -> dict[str, Any]:
    project_path = Path(project).resolve()
    if research_mode(project_path) != LIVE_RESEARCH_MODE:
        raise QMarkerError("web-check is only used in live_research_mode.")
    project_id = load_project(project_path)["manifest"].get("project_id")
    now = _now()
    challenge = {
        "project_id": project_id,
        "verification_nonce": secrets.token_urlsafe(24),
        "run_id": str(uuid.uuid4()),
        "web_run_id": f"WEB-{uuid.uuid4()}",
        "created_at": _iso(now),
        "expires_at": _iso(now + timedelta(hours=max(1, int(ttl_hours)))),
        "verification_status": "awaiting_codex_browsing",
        "verified_by_codex_browsing": False,
        "required_page_types": sorted(REQUIRED_PAGE_TYPES),
        "required_capabilities": sorted(REQUIRED_CAPABILITIES),
        "instructions": (
            "Codex must browse in this session, open substantive academic, database, government, "
            "patent, and company pages, then write the same nonce, run_id, and web_run_id "
            "to inputs/web_access_status.json."
        ),
    }
    runtime_path = _challenge_path(project_path)
    dump_json(runtime_path, challenge)
    dump_json(project_path / "outputs" / CHALLENGE_FILENAME, challenge)
    proof_path = project_path / "inputs" / "web_access_status.json"
    dump_json(
        proof_path,
        {
            **challenge,
            "access_mode": "web_access_unavailable",
            "live_search_available": False,
            "verified_at": None,
            "research_cutoff_date": None,
            "capabilities": [],
            "verification_sources": [],
            "note": "Codex must replace this template only after current-session live browsing.",
        },
    )
    manifest_path = project_path / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    manifest.setdefault("input_files", {})["web_access_status"] = "inputs/web_access_status.json"
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return {**challenge, "proof_file": str(proof_path), "runtime_challenge": str(runtime_path)}


def create_web_access_template(project: str | Path) -> Path:
    challenge = create_web_access_challenge(project)
    return Path(challenge["proof_file"])


def _page_type(value: Any) -> str:
    lowered = str(value or "").strip().lower()
    for required in REQUIRED_PAGE_TYPES:
        if lowered == required or lowered.startswith(required + "_") or required in lowered:
            return required
    return lowered


def _frozen_evidence_status(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    manifest = context["manifest"]
    frozen = manifest.get("frozen_evidence") or {}
    cutoff = frozen.get("original_research_cutoff_date") or manifest.get(
        "original_research_cutoff_date"
    )
    declared_frozen = frozen.get("evidence_frozen") is True
    frozen_manifest_path = Path(project).resolve() / "inputs" / "frozen_evidence_manifest.json"
    if declared_frozen and not frozen_manifest_path.exists():
        # One-time compatibility migration for v1.5 projects that explicitly
        # declared a freeze but predate the cryptographic manifest.
        from .project_management import freeze_project

        freeze_project(project)
        context = load_project(project)
        manifest = context["manifest"]
        frozen = manifest.get("frozen_evidence") or {}
        cutoff = frozen.get("original_research_cutoff_date")
    evidence_rows = [
        *record_list(context["inputs"].get("study_evidence")),
        *record_list(context["inputs"].get("content_evidence")),
        *record_list(context["inputs"].get("commercial_evidence")),
    ]
    source_bearing = bool(evidence_rows) and any(
        row.get("url")
        or row.get("source_url")
        or row.get("source_id")
        or row.get("doi")
        for row in evidence_rows
    )
    from .project_management import validate_frozen_manifest

    integrity = validate_frozen_manifest(project)
    valid = bool(declared_frozen and cutoff and source_bearing and integrity["valid"])
    failures = []
    if not declared_frozen or not cutoff or not source_bearing:
        failures.append(
            "frozen evidence requires evidence_frozen=true, original_research_cutoff_date, and source-bearing evidence"
        )
    failures.extend(integrity.get("errors") or [])
    return {
        "project_id": manifest.get("project_id"),
        "research_mode": FROZEN_EVIDENCE_RECOMPUTE_MODE,
        "web_access_status": "frozen_evidence_recompute",
        "web_access_verified": False,
        "live_search_available": False,
        "allow_evidence_mutation": False,
        "allow_deterministic_recompute": valid,
        "research_status": (
            "derived_from_frozen_evidence"
            if valid
            else "blocked_frozen_evidence_modified"
            if any("modified" in item or "integrity" in item for item in failures)
            else "blocked_invalid_frozen_evidence"
        ),
        "derived_from_frozen_evidence": valid,
        "original_research_cutoff_date": cutoff,
        "research_cutoff_date": cutoff,
        "verification_failures": failures,
    }


def web_access_status(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    mode = research_mode(project_path)
    if mode == SYNTHETIC_FIXTURE_MODE:
        result = {
            "project_id": context["manifest"].get("project_id"),
            "research_mode": mode,
            "web_access_status": "synthetic_fixture_offline",
            "web_access_verified": False,
            "live_search_available": False,
            "allow_evidence_mutation": True,
            "allow_deterministic_recompute": True,
            "synthetic_fixture": True,
            "research_status": "synthetic_fixture_not_live_research",
            "derived_from_frozen_evidence": False,
            "original_research_cutoff_date": context["manifest"].get(
                "research_cutoff_date"
            ),
            "research_cutoff_date": context["manifest"].get("research_cutoff_date"),
            "verification_failures": [],
        }
        dump_json(project_path / "outputs" / "web_access_status.json", result)
        return result
    if mode == FROZEN_EVIDENCE_RECOMPUTE_MODE:
        result = _frozen_evidence_status(project_path)
        dump_json(project_path / "outputs" / "web_access_status.json", result)
        return result

    declared = context["inputs"].get("web_access_status")
    if isinstance(declared, list):
        declared = declared[0] if declared else {}
    declared = declared if isinstance(declared, dict) else {}
    runtime_path = _challenge_path(project_path)
    challenge = load_json(runtime_path) if runtime_path.exists() else {}
    now = _now()
    capabilities = {str(item) for item in declared.get("capabilities", [])}
    verification_sources = declared.get("verification_sources") or []
    page_types = {
        _page_type(item.get("page_type"))
        for item in verification_sources
        if isinstance(item, dict)
    }
    source_metadata_complete = bool(verification_sources) and all(
        isinstance(item, dict)
        and str(item.get("url") or "").startswith(("https://", "http://"))
        and bool(item.get("title"))
        and bool(item.get("accessed"))
        and bool(item.get("page_type"))
        and item.get("opened") is True
        and "published_at" in item
        for item in verification_sources
    )
    verified_at = _parse_datetime(declared.get("verified_at"))
    expires_at = _parse_datetime(declared.get("expires_at"))
    challenge_created = _parse_datetime(challenge.get("created_at"))
    challenge_expires = _parse_datetime(challenge.get("expires_at"))
    failures: list[str] = []
    if not challenge:
        failures.append("missing_current_run_challenge")
    if not declared.get("verification_nonce"):
        failures.append("missing_verification_nonce")
    if not declared.get("run_id"):
        failures.append("missing_run_id")
    if not declared.get("web_run_id"):
        failures.append("missing_web_run_id")
    if challenge and declared.get("verification_nonce") != challenge.get(
        "verification_nonce"
    ):
        failures.append("verification_nonce_mismatch")
    if challenge and declared.get("run_id") != challenge.get("run_id"):
        failures.append("run_id_mismatch")
    if challenge and declared.get("web_run_id") != challenge.get("web_run_id"):
        failures.append("web_run_id_mismatch")
    if declared.get("project_id") != context["manifest"].get("project_id"):
        failures.append("project_id_mismatch")
    if declared.get("verified_by_codex_browsing") is not True:
        failures.append("not_verified_by_codex_browsing")
    if declared.get("verification_status") != "web_access_verified":
        failures.append("verification_status_not_verified")
    if declared.get("access_mode") != "live_search_available":
        failures.append("access_mode_not_live")
    if declared.get("live_search_available") is not True:
        failures.append("live_search_available_not_true")
    if not REQUIRED_CAPABILITIES <= capabilities:
        failures.append("required_capabilities_missing")
    if not REQUIRED_PAGE_TYPES <= page_types:
        failures.append("required_page_types_missing")
    if not source_metadata_complete:
        failures.append("verification_source_metadata_incomplete")
    if not verified_at or not challenge_created or verified_at < challenge_created:
        failures.append("verified_before_current_challenge")
    if not expires_at or not challenge_expires or expires_at != challenge_expires:
        failures.append("expires_at_mismatch")
    if not expires_at or now >= expires_at:
        failures.append("verification_expired")
    attestation = {
        "project_id": context["manifest"].get("project_id"),
        "web_run_id": declared.get("web_run_id"),
        "verification_nonce": declared.get("verification_nonce"),
        "run_id": declared.get("run_id"),
        "verified_at": declared.get("verified_at"),
        "expires_at": declared.get("expires_at"),
        "verification_sources": verification_sources,
    }
    attestation["proof_hash"] = canonical_hash(attestation)
    attestation_path = project_path / "inputs" / "web_access_attestations.jsonl"
    existing = read_jsonl(attestation_path)
    if any(
        row.get("web_run_id") == attestation["web_run_id"]
        and row.get("proof_hash") != attestation["proof_hash"]
        for row in existing
    ):
        failures.append("immutable_attestation_conflict")
    verified = not failures
    if verified:
        if not any(
            row.get("proof_hash") == attestation["proof_hash"] for row in existing
        ):
            write_jsonl(attestation_path, [*existing, attestation])
    declared_mode = str(declared.get("access_mode") or "").strip()
    reported_access_status = (
        "live_search_available"
        if verified
        else "cached_search_only"
        if declared_mode == "cached_search_only"
        else "web_access_unavailable"
    )
    result = {
        "project_id": context["manifest"].get("project_id"),
        "research_mode": mode,
        "web_access_status": reported_access_status,
        "web_access_verified": verified,
        "live_search_available": verified,
        "allow_evidence_mutation": verified,
        "allow_deterministic_recompute": verified,
        "synthetic_fixture": False,
        "research_status": (
            "research_in_progress" if verified else "blocked_no_live_web_access"
        ),
        "verification_nonce": declared.get("verification_nonce"),
        "run_id": declared.get("run_id"),
        "web_run_id": declared.get("web_run_id"),
        "verified_at": declared.get("verified_at"),
        "expires_at": declared.get("expires_at"),
        "verified_by_codex_browsing": declared.get("verified_by_codex_browsing")
        is True,
        "research_cutoff_date": declared.get("research_cutoff_date")
        or declared.get("verified_at"),
        "capabilities_confirmed": sorted(capabilities),
        "missing_capabilities": sorted(REQUIRED_CAPABILITIES - capabilities),
        "verification_sources": verification_sources,
        "verification_source_metadata_complete": source_metadata_complete,
        "verification_failures": sorted(set(failures)),
        "derived_from_frozen_evidence": False,
        "original_research_cutoff_date": None,
    }
    dump_json(project_path / "outputs" / "web_access_status.json", result)
    return result


def write_blocked_status(project: str | Path, status: dict[str, Any]) -> None:
    project_path = Path(project).resolve()
    payload = {
        **status,
        "research_status": status.get(
            "research_status", "blocked_no_live_web_access"
        ),
        "incomplete_stages": [
            "candidate_discovery",
            "24_function_evidence_research",
            "safety_research",
            "current_regulatory_review",
            "commercial_and_patent_research",
            "price_and_cost_source_research",
        ],
        "local_only_results": (
            "Existing project files may be inspected, but new real evidence cannot be added."
        ),
        "required_action": (
            "Run qmarker web-check in the current Codex session, browse and open the required "
            "page types, then write back the matching nonce and run_id before importing evidence."
        ),
        "prohibition": (
            "Do not use model memory or a committed historical proof to fill current research gaps."
        ),
    }
    dump_json(project_path / "outputs" / "research_status.json", payload)
    lines = [
        "# Research status",
        "",
        f"- research_status: `{payload['research_status']}`",
        f"- research_mode: `{status.get('research_mode')}`",
        f"- checked_at: `{date.today().isoformat()}`",
        f"- verification_failures: `{', '.join(status.get('verification_failures') or [])}`",
        "",
        "New real research is blocked until the current-run proof passes.",
    ]
    write_text(project_path / "outputs" / "research_status.md", "\n".join(lines))


def write_in_progress_status(project: str | Path, status: dict[str, Any]) -> None:
    project_path = Path(project).resolve()
    payload = {
        **status,
        "research_status": status["research_status"],
        "incomplete_stages": (
            []
            if status.get("derived_from_frozen_evidence")
            else [
                "24_function_evidence_research",
                "safety_research",
                "current_regulatory_review",
                "commercial_and_patent_research",
                "price_and_cost_source_research",
            ]
        ),
        "status_note": (
            "Outputs are derived from frozen, source-bearing evidence; no new evidence was added."
            if status.get("derived_from_frozen_evidence")
            else "Current-run live-Web proof is valid; evidence completion remains separately auditable."
        ),
    }
    dump_json(project_path / "outputs" / "research_status.json", payload)
    lines = [
        "# Research status",
        "",
        f"- research_status: `{payload['research_status']}`",
        f"- research_mode: `{status.get('research_mode')}`",
        f"- research_cutoff_date: `{status.get('research_cutoff_date')}`",
        f"- original_research_cutoff_date: `{status.get('original_research_cutoff_date')}`",
        "",
        payload["status_note"],
    ]
    write_text(project_path / "outputs" / "research_status.md", "\n".join(lines))


def require_research_access(
    project: str | Path, *, evidence_mutation: bool
) -> dict[str, Any]:
    status = web_access_status(project)
    allowed = (
        status.get("allow_evidence_mutation")
        if evidence_mutation
        else status.get("allow_deterministic_recompute")
    )
    if not allowed:
        write_blocked_status(project, status)
        action = "new real evidence" if evidence_mutation else "deterministic recomputation"
        raise QMarkerError(
            f"research_status: blocked_no_live_web_access; {action} is blocked in {status.get('research_mode')}: "
            + ", ".join(status.get("verification_failures") or ["access_not_authorized"])
        )
    write_in_progress_status(project, status)
    return status


def require_live_web_access(project: str | Path) -> dict[str, Any]:
    return require_research_access(project, evidence_mutation=True)
