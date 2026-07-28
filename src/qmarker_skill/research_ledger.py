from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .input_parser import load_file, record_list
from .utils import (
    QMarkerError,
    canonical_hash,
    read_jsonl,
    utc_now_iso,
    write_jsonl,
)


SEARCH_DECISIONS = {
    "included",
    "excluded",
    "duplicate",
    "not_opened",
    "pending_review",
}
EXCLUSION_REASONS = {
    "wrong_species",
    "wrong_plant_part",
    "wrong_extract",
    "wrong_function",
    "mechanism_only",
    "duplicate",
    "not_primary_evidence",
    "no_substantive_page_access",
    "insufficient_information",
    "other_with_note",
}
SEARCH_RUNS = "inputs/search_runs.jsonl"
SEARCH_RESULTS = "inputs/search_results.jsonl"
SOURCE_RECORDS = "inputs/source_records.jsonl"
ATTESTATIONS = "inputs/web_access_attestations.jsonl"
SEARCH_PAGE_PATTERNS = (
    "google.com/search",
    "scholar.google.",
    "bing.com/search",
    "search.yahoo.com",
)


def _parse_datetime(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def ledger_paths(project: str | Path) -> dict[str, Path]:
    root = Path(project).resolve()
    return {
        "search_runs": root / SEARCH_RUNS,
        "search_results": root / SEARCH_RESULTS,
        "source_records": root / SOURCE_RECORDS,
        "attestations": root / ATTESTATIONS,
    }


def create_search_run_id() -> str:
    return (
        f"SRN-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-"
        f"{secrets.token_hex(3).upper()}"
    )


def create_result_id() -> str:
    return f"RES-{secrets.token_hex(8).upper()}"


def create_source_record_id() -> str:
    return f"SRC-{secrets.token_hex(8).upper()}"


def _attestation_by_web_run(project: Path, web_run_id: str) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in read_jsonl(project / ATTESTATIONS)
            if row.get("web_run_id") == web_run_id
        ),
        None,
    )


def validate_historical_search_attestation(
    project: str | Path, search_run: dict[str, Any]
) -> list[str]:
    project_path = Path(project).resolve()
    if search_run.get("search_status") in {"synthetic_fixture", "legacy_summary_only"}:
        return []
    attestation = _attestation_by_web_run(
        project_path, str(search_run.get("web_run_id") or "")
    )
    if not attestation:
        return ["historical_web_attestation_missing"]
    expected_hash = attestation.get("proof_hash")
    comparable = {
        key: value for key, value in attestation.items() if key != "proof_hash"
    }
    if expected_hash != canonical_hash(comparable):
        return ["historical_web_attestation_integrity_failed"]
    searched_at = _parse_datetime(search_run.get("searched_at"))
    verified_at = _parse_datetime(attestation.get("verified_at"))
    expires_at = _parse_datetime(attestation.get("expires_at"))
    if not searched_at:
        return ["searched_at_invalid"]
    errors: list[str] = []
    if search_run.get("project_id") != attestation.get("project_id"):
        errors.append("attestation_project_id_mismatch")
    if (
        search_run.get("verification_nonce")
        and search_run.get("verification_nonce") != attestation.get("verification_nonce")
    ):
        errors.append("attestation_nonce_mismatch")
    if not verified_at or searched_at < verified_at:
        errors.append("search_before_bound_attestation")
    if not expires_at or searched_at > expires_at:
        errors.append("search_after_bound_attestation_expiry")
    return errors


def _validate_search_run(project_id: str, row: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if row.get("project_id") != project_id:
        errors.append("project_id_mismatch")
    for field in (
        "search_run_id",
        "research_stage",
        "query",
        "database_or_search_engine",
        "searched_at",
        "search_status",
    ):
        if row.get(field) in (None, ""):
            errors.append(f"{field}_missing")
    for field in ("results_returned", "results_screened"):
        try:
            if int(row.get(field)) < 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"{field}_not_nonnegative_integer")
    try:
        if int(row.get("results_screened")) > int(row.get("results_returned")):
            errors.append("results_screened_exceeds_results_returned")
    except (TypeError, ValueError):
        pass
    searched_at = _parse_datetime(row.get("searched_at"))
    if not searched_at:
        errors.append("searched_at_invalid")
    elif searched_at > datetime.now(timezone.utc):
        errors.append("searched_at_in_future")
    return errors


def _validate_result(project_id: str, row: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if row.get("project_id") != project_id:
        errors.append("project_id_mismatch")
    for field in ("result_id", "search_run_id", "rank", "title", "url", "screening_decision"):
        if row.get(field) in (None, ""):
            errors.append(f"{field}_missing")
    try:
        if int(row.get("rank")) < 1:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("rank_invalid")
    url = str(row.get("url") or "")
    if not url.startswith(("https://", "http://")):
        errors.append("url_invalid")
    decision = str(row.get("screening_decision") or "")
    if decision not in SEARCH_DECISIONS:
        errors.append("screening_decision_invalid")
    exclusion = str(row.get("exclusion_reason") or "")
    if decision in {"excluded", "duplicate"} and exclusion not in EXCLUSION_REASONS:
        errors.append("exclusion_reason_invalid")
    if decision == "included" and row.get("opened") is not True:
        errors.append("included_result_not_opened")
    if decision == "included" and any(pattern in url.lower() for pattern in SEARCH_PAGE_PATTERNS):
        errors.append("search_result_page_cannot_be_included")
    if not row.get("content_hash"):
        errors.append("content_hash_missing")
    return errors


def _deduplicate(rows: list[dict[str, Any]], id_field: str) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        identifier = str(row.get(id_field) or "")
        if identifier in by_id and canonical_hash(by_id[identifier]) != canonical_hash(row):
            raise QMarkerError(f"Conflicting immutable ledger record: {identifier}")
        by_id[identifier] = row
    return list(by_id.values())


def persist_search_records(
    project: str | Path,
    *,
    search_runs: list[dict[str, Any]],
    search_results: list[dict[str, Any]],
    source_records: list[dict[str, Any]] | None = None,
    allow_legacy: bool = False,
) -> dict[str, Any]:
    project_path = Path(project).resolve()
    from .project_management import ensure_project_identity
    from .web_access import require_research_access

    project_id = ensure_project_identity(project_path)["project_id"]
    if not allow_legacy:
        require_research_access(project_path, evidence_mutation=True)
    normalized_runs: list[dict[str, Any]] = []
    for row in search_runs:
        item = dict(row)
        item.setdefault("search_run_id", create_search_run_id())
        if not item.get("project_id"):
            if not allow_legacy:
                raise QMarkerError("search_run project_id is required")
            item["project_id"] = project_id
            item["legacy_information_missing"] = ["project_id"]
        errors = _validate_search_run(project_id, item)
        errors.extend(validate_historical_search_attestation(project_path, item))
        if errors:
            raise QMarkerError(
                f"Invalid search run {item.get('search_run_id')}: {', '.join(errors)}"
            )
        normalized_runs.append(item)
    run_ids = {row["search_run_id"] for row in normalized_runs}
    existing_run_ids = {
        row.get("search_run_id") for row in read_jsonl(project_path / SEARCH_RUNS)
    }
    normalized_results: list[dict[str, Any]] = []
    for row in search_results:
        item = dict(row)
        item.setdefault("result_id", create_result_id())
        if not item.get("project_id"):
            if not allow_legacy:
                raise QMarkerError("search_result project_id is required")
            item["project_id"] = project_id
        if item.get("search_run_id") not in run_ids | existing_run_ids:
            raise QMarkerError(
                f"Search result {item['result_id']} references an unknown search_run_id"
            )
        item.setdefault("linked_evidence_ids", [])
        errors = _validate_result(project_id, item)
        if errors:
            raise QMarkerError(
                f"Invalid search result {item.get('result_id')}: {', '.join(errors)}"
            )
        normalized_results.append(item)
    counts = {
        run_id: sum(row.get("search_run_id") == run_id for row in normalized_results)
        for run_id in run_ids
    }
    for row in normalized_runs:
        returned = int(row["results_returned"])
        if counts[row["search_run_id"]] != returned and row.get("search_status") != "legacy_summary_only":
            raise QMarkerError(
                f"Search run {row['search_run_id']} declares {returned} results but "
                f"{counts[row['search_run_id']]} result records were supplied"
            )
    normalized_sources: list[dict[str, Any]] = []
    result_ids = {
        row.get("result_id")
        for row in [*read_jsonl(project_path / SEARCH_RESULTS), *normalized_results]
    }
    result_by_id = {
        row.get("result_id"): row
        for row in [*read_jsonl(project_path / SEARCH_RESULTS), *normalized_results]
    }
    for row in source_records or []:
        item = dict(row)
        item.setdefault("source_record_id", create_source_record_id())
        if item.get("project_id") != project_id:
            raise QMarkerError("source_record project_id mismatch")
        if item.get("result_id") not in result_ids:
            raise QMarkerError("source_record references an unknown result_id")
        if not item.get("search_run_id"):
            raise QMarkerError("source_record search_run_id is required")
        if (
            result_by_id[item["result_id"]].get("search_run_id")
            != item.get("search_run_id")
        ):
            raise QMarkerError("source_record search_run_id/result_id relation mismatch")
        for field in ("title", "url", "source_type", "accessed_at", "content_hash"):
            if item.get(field) in (None, ""):
                raise QMarkerError(
                    f"source_record {item['source_record_id']} is missing {field}"
                )
        if any(
            pattern in str(item.get("url")).lower()
            for pattern in SEARCH_PAGE_PATTERNS
        ):
            raise QMarkerError("source_record cannot point to a search-result page")
        normalized_sources.append(item)
    source_result_ids = {
        row.get("result_id")
        for row in [
            *read_jsonl(project_path / SOURCE_RECORDS),
            *normalized_sources,
        ]
    }
    included_without_source = [
        row["result_id"]
        for row in normalized_results
        if row.get("screening_decision") == "included"
        and row["result_id"] not in source_result_ids
    ]
    if included_without_source:
        raise QMarkerError(
            "Included results require source_records: "
            + ", ".join(included_without_source)
        )
    paths = ledger_paths(project_path)
    write_jsonl(
        paths["search_runs"],
        _deduplicate([*read_jsonl(paths["search_runs"]), *normalized_runs], "search_run_id"),
    )
    write_jsonl(
        paths["search_results"],
        _deduplicate([*read_jsonl(paths["search_results"]), *normalized_results], "result_id"),
    )
    write_jsonl(
        paths["source_records"],
        _deduplicate(
            [*read_jsonl(paths["source_records"]), *normalized_sources],
            "source_record_id",
        ),
    )
    return {
        "search_run_ids": [row["search_run_id"] for row in normalized_runs],
        "result_ids": [row["result_id"] for row in normalized_results],
        "source_record_ids": [
            row["source_record_id"] for row in normalized_sources
        ],
    }


def import_search_bundle(project: str | Path, source: str | Path) -> dict[str, Any]:
    raw = load_file(Path(source).resolve())
    if not isinstance(raw, dict):
        raise QMarkerError(
            "Search bundle must be JSON/YAML with search_runs, search_results, and source_records arrays"
        )
    return persist_search_records(
        project,
        search_runs=record_list(raw.get("search_runs")),
        search_results=record_list(raw.get("search_results")),
        source_records=record_list(raw.get("source_records")),
    )


def assert_evidence_provenance(
    project: str | Path, rows: list[dict[str, Any]], *, allow_legacy: bool = False
) -> None:
    project_path = Path(project).resolve()
    from .project_management import ensure_project_identity

    project_id = ensure_project_identity(project_path)["project_id"]
    source_rows = read_jsonl(project_path / SOURCE_RECORDS)
    source_ids = {row.get("source_record_id") for row in source_rows}
    source_by_id = {row.get("source_record_id"): row for row in source_rows}
    result_rows = read_jsonl(project_path / SEARCH_RESULTS)
    result_ids = {row.get("result_id") for row in result_rows}
    result_by_id = {row.get("result_id"): row for row in result_rows}
    run_ids = {row.get("search_run_id") for row in read_jsonl(project_path / SEARCH_RUNS)}
    for index, row in enumerate(rows, start=1):
        if row.get("project_id") != project_id:
            if allow_legacy and not row.get("project_id"):
                continue
            raise QMarkerError(f"Evidence row {index} project_id mismatch")
        missing = [
            field
            for field in ("search_run_id", "result_id", "source_record_id")
            if not row.get(field)
        ]
        if missing and not allow_legacy:
            raise QMarkerError(
                f"Evidence row {index} lacks reverse provenance: {', '.join(missing)}"
            )
        if row.get("search_run_id") and row["search_run_id"] not in run_ids:
            raise QMarkerError(f"Evidence row {index} has unknown search_run_id")
        if row.get("result_id") and row["result_id"] not in result_ids:
            raise QMarkerError(f"Evidence row {index} has unknown result_id")
        if row.get("source_record_id") and row["source_record_id"] not in source_ids:
            raise QMarkerError(f"Evidence row {index} has unknown source_record_id")
        if row.get("source_record_id") in source_by_id:
            source = source_by_id[row["source_record_id"]]
            if (
                source.get("search_run_id") != row.get("search_run_id")
                or source.get("result_id") != row.get("result_id")
            ):
                raise QMarkerError(
                    f"Evidence row {index} provenance relation is inconsistent"
                )
        evidence_id = next(
            (
                str(row.get(field))
                for field in (
                    "study_id",
                    "commercial_id",
                    "record_id",
                    "content_evidence_id",
                    "evidence_id",
                )
                if row.get(field)
            ),
            None,
        )
        if evidence_id and row.get("result_id") in result_by_id:
            linked = result_by_id[row["result_id"]].get("linked_evidence_ids") or []
            if isinstance(linked, str):
                try:
                    import json

                    linked = json.loads(linked)
                except Exception:
                    linked = [linked]
            if evidence_id not in {str(item) for item in linked}:
                raise QMarkerError(
                    f"Evidence row {index} is not listed by its search result"
                )


def current_search_context(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    from .project_management import ensure_project_identity
    from .web_access import web_access_status

    manifest = ensure_project_identity(project_path)
    web = web_access_status(project_path)
    return {
        "project_id": manifest["project_id"],
        "search_run_id": create_search_run_id(),
        "web_run_id": web.get("web_run_id"),
        "verification_nonce": web.get("verification_nonce"),
        "searched_at": utc_now_iso(),
    }


def audit_search_ledger(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    from .project_management import ensure_project_identity

    project_id = ensure_project_identity(project_path)["project_id"]
    paths = ledger_paths(project_path)
    runs = read_jsonl(paths["search_runs"])
    results = read_jsonl(paths["search_results"])
    sources = read_jsonl(paths["source_records"])
    errors: list[str] = []
    run_ids = {row.get("search_run_id") for row in runs}
    result_ids = {row.get("result_id") for row in results}
    source_ids = {row.get("source_record_id") for row in sources}
    for field, rows, ids in (
        ("search_run_id", runs, run_ids),
        ("result_id", results, result_ids),
        ("source_record_id", sources, source_ids),
    ):
        if len(ids) != len(rows):
            errors.append(f"duplicate_{field}")
    for row in runs:
        errors.extend(
            f"{row.get('search_run_id')}:{error}"
            for error in _validate_search_run(project_id, row)
        )
        if row.get("search_status") != "legacy_summary_only":
            actual = sum(
                result.get("search_run_id") == row.get("search_run_id")
                for result in results
            )
            try:
                expected = int(row.get("results_returned"))
            except (TypeError, ValueError):
                expected = -1
            if actual != expected:
                errors.append(
                    f"{row.get('search_run_id')}:result_ledger_count_mismatch"
                )
        errors.extend(
            f"{row.get('search_run_id')}:{error}"
            for error in validate_historical_search_attestation(project_path, row)
        )
    for row in results:
        errors.extend(
            f"{row.get('result_id')}:{error}"
            for error in _validate_result(project_id, row)
        )
        if row.get("search_run_id") not in run_ids:
            errors.append(f"{row.get('result_id')}:unknown_search_run_id")
    source_by_result = {row.get("result_id") for row in sources}
    result_by_id = {row.get("result_id"): row for row in results}
    for row in sources:
        if row.get("project_id") != project_id:
            errors.append(f"{row.get('source_record_id')}:project_id_mismatch")
        if row.get("search_run_id") not in run_ids:
            errors.append(f"{row.get('source_record_id')}:unknown_search_run_id")
        if row.get("result_id") not in result_ids:
            errors.append(f"{row.get('source_record_id')}:unknown_result_id")
        elif result_by_id[row.get("result_id")].get("search_run_id") != row.get(
            "search_run_id"
        ):
            errors.append(
                f"{row.get('source_record_id')}:search_run_result_relation_mismatch"
            )
    for row in results:
        if (
            row.get("screening_decision") == "included"
            and row.get("result_id") not in source_by_result
        ):
            errors.append(f"{row.get('result_id')}:included_without_source_record")
    return {
        "status": "pass" if not errors else "needs_review",
        "project_id": project_id,
        "search_run_count": len(runs),
        "search_result_count": len(results),
        "included_result_count": sum(
            row.get("screening_decision") == "included" for row in results
        ),
        "excluded_result_count": sum(
            row.get("screening_decision") in {"excluded", "duplicate"}
            for row in results
        ),
        "source_record_count": len(sources),
        "errors": sorted(set(errors)),
    }
