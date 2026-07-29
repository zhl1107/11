from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .deep_research import parse_source_records
from .input_parser import load_file, record_list
from .research_ledger import (
    ATTESTATIONS,
    SEARCH_RUNS,
    create_search_run_id,
)
from .utils import (
    canonical_hash,
    dump_json,
    load_json,
    read_jsonl,
    utc_now_iso,
    write_jsonl,
    write_text,
)


MIGRATION_VERSION = 3


def _migrate_research_potential_outputs(
    project_path: Path, report: dict[str, Any]
) -> None:
    matrix_path = project_path / "outputs" / "health_function_matrix.json"
    if matrix_path.exists():
        report["preserved_originals"].append(_backup(project_path, matrix_path))
        matrices = load_json(matrix_path)
        changed = 0
        if isinstance(matrices, dict):
            for rows in matrices.values():
                for row in rows if isinstance(rows, list) else []:
                    if "research_potential_level" in row:
                        added = False
                        defaults = {
                            "compound_specific_secondary_support": False,
                            "class_level_support": False,
                            "direct_compound_studies": int(
                                row.get("direct_evidence_count") or 0
                            ),
                            "extract_background_studies": 0,
                            "class_background_studies": 0,
                            "mechanism_only_studies": 0,
                            "misattributed_records_removed": 0,
                            "highest_direct_evidence_level": row.get(
                                "highest_evidence_level", "information_missing"
                            ),
                            "highest_background_evidence_level": "information_missing",
                            "recommended_experiment_design": {},
                        }
                        for key, value in defaults.items():
                            if key not in row:
                                row[key] = value
                                added = True
                        changed += int(added)
                        continue
                    researched = str(row.get("research_status") or "") not in {
                        "",
                        "screening_not_prioritized",
                        "search_incomplete",
                    }
                    has_signal = str(row.get("research_signal_state") or "") == "true"
                    row.update(
                        {
                            "research_potential_level": (
                                "early_signal"
                                if has_signal
                                else "no_clear_signal"
                                if researched
                                else "not_yet_researched"
                            ),
                            "research_potential_score": float(
                                row.get("function_score") or 0
                            ),
                            "evidence_stage": "not_available",
                            "evidence_consistency": "insufficient_evidence",
                            "compound_direct_support": False,
                            "extract_level_support": False,
                            "mechanism_support": bool(
                                row.get("supporting_mechanisms")
                            ),
                            "positive_evidence_count": 0,
                            "null_evidence_count": 0,
                            "negative_evidence_count": 0,
                            "contradictory_evidence_count": 0,
                            "highest_evidence_level": "information_missing",
                            "research_rationale": (
                                "旧版矩阵已迁移；需要用现有证据重新计算研究潜力。"
                            ),
                            "key_findings": [],
                            "main_uncertainties": ["需要重新计算研究潜力"],
                            "recommended_next_experiment": (
                                "用现有可追溯证据重新生成24项研究潜力矩阵。"
                            ),
                            "claim_readiness": "insufficient",
                        }
                    )
                    changed += 1
        if changed:
            dump_json(matrix_path, matrices)
            report["created_records"]["research_potential_matrix_rows"] = changed

    ranking_path = project_path / "outputs" / "candidate_ranking.json"
    if ranking_path.exists():
        report["preserved_originals"].append(_backup(project_path, ranking_path))
        ranking = load_json(ranking_path)
        changed = 0
        if isinstance(ranking, list):
            for row in ranking:
                if "research_potential_score" in row:
                    if "research_tier" not in row:
                        recommendation = str(
                            row.get("research_recommendation") or ""
                        )
                        row["research_tier"] = (
                            "tier_1_evidence_leading"
                            if recommendation == "primary_research_target"
                            else "tier_2_priority_advancement"
                            if recommendation == "priority_advancement_target"
                            else "tier_3_function_validation"
                            if recommendation == "worth_validating"
                            else "reserve_tier"
                        )
                        changed += 1
                    continue
                scientific = float(row.get("scientific_value") or 0)
                old_recommendation = row.get("recommendation")
                row.update(
                    {
                        "research_potential_score": scientific,
                        "research_potential_level": (
                            "early_signal"
                            if scientific > 0
                            else "not_yet_researched"
                        ),
                        "research_recommendation": (
                            "low_priority_reserve"
                            if scientific > 0
                            else "watchlist"
                        ),
                        "recommendation": (
                            "low_priority_reserve"
                            if scientific > 0
                            else "watchlist"
                        ),
                        "top_research_directions": [],
                        "qmarker_suitability_score": 0.0,
                        "product_development_readiness_score": float(
                            row.get("overall_score") or 0
                        ),
                        "product_development_recommendation": old_recommendation
                        or "collect_more_evidence",
                    }
                )
                changed += 1
        if changed:
            dump_json(ranking_path, ranking)
            report["created_records"]["research_potential_ranking_rows"] = changed


def _backup(project: Path, source: Path) -> str:
    relative = source.relative_to(project)
    target = project / "outputs" / "migrations" / "originals" / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(source, target)
    return target.relative_to(project).as_posix()


def migrate_legacy_project(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    from .project_management import ensure_project_identity

    manifest = ensure_project_identity(project_path)
    project_id = manifest["project_id"]
    report_path = project_path / "outputs" / "migration_report.json"
    if report_path.exists():
        prior = load_json(report_path)
        if prior.get("migration_version") == MIGRATION_VERSION:
            return prior
    report: dict[str, Any] = {
        "migration_version": MIGRATION_VERSION,
        "project_id": project_id,
        "migrated_at": utc_now_iso(),
        "preserved_originals": [],
        "created_records": {},
        "legacy_information_missing": [],
        "notes": [],
    }
    inputs = manifest.get("input_files") or {}
    ledger_inputs = {
        "search_runs": "inputs/search_runs.jsonl",
        "search_results": "inputs/search_results.jsonl",
        "source_records": "inputs/source_records.jsonl",
        "web_access_attestations": "inputs/web_access_attestations.jsonl",
    }
    if any(inputs.get(key) != value for key, value in ledger_inputs.items()):
        manifest.setdefault("input_files", {}).update(ledger_inputs)
        (project_path / "project.yaml").write_text(
            yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    web_path = project_path / str(
        inputs.get("web_access_status") or "inputs/web_access_status.json"
    )
    legacy_web_run_id: str | None = None
    if web_path.exists():
        report["preserved_originals"].append(_backup(project_path, web_path))
        proof = load_json(web_path)
        if isinstance(proof, dict) and proof.get("verified_at"):
            modern_proof = all(
                proof.get(field)
                for field in (
                    "project_id",
                    "web_run_id",
                    "verification_nonce",
                    "run_id",
                    "expires_at",
                )
            )
            legacy_web_run_id = proof.get("web_run_id") or (
                "LEGACY-WEB-" + canonical_hash(proof)[:16].upper()
            )
            attestation = {
                "project_id": project_id,
                "web_run_id": legacy_web_run_id,
                "verification_nonce": proof.get("verification_nonce"),
                "run_id": proof.get("run_id"),
                "verified_at": proof.get("verified_at"),
                "expires_at": proof.get("expires_at"),
                "verification_sources": proof.get("verification_sources") or [],
            }
            if not modern_proof:
                attestation["legacy_summary_only"] = True
                attestation["legacy_information_missing"] = [
                    field
                    for field in ("web_run_id", "verification_nonce", "run_id")
                    if not proof.get(field)
                ]
            attestation["proof_hash"] = canonical_hash(
                {key: value for key, value in attestation.items() if key != "proof_hash"}
            )
            attestations = read_jsonl(project_path / ATTESTATIONS)
            if not any(
                item.get("web_run_id") == legacy_web_run_id
                for item in attestations
            ):
                write_jsonl(project_path / ATTESTATIONS, [*attestations, attestation])
                report["created_records"]["web_access_attestations"] = 1

    search_relative = inputs.get("search_log")
    search_path = project_path / str(search_relative) if search_relative else project_path / "inputs" / "search_log.csv"
    existing_runs = read_jsonl(project_path / SEARCH_RUNS)
    if search_path.exists() and not existing_runs:
        report["preserved_originals"].append(_backup(project_path, search_path))
        migrated_runs: list[dict[str, Any]] = []
        for row in record_list(load_file(search_path)):
            included = parse_source_records(
                row.get("included_sources") or row.get("included")
            )
            migrated_runs.append(
                {
                    "project_id": project_id,
                    "search_run_id": create_search_run_id(),
                    "web_run_id": legacy_web_run_id,
                    "verification_nonce": None,
                    "research_stage": row.get("scope") or "legacy_unknown_stage",
                    "candidate_or_extract": row.get("compound_name"),
                    "function_id": row.get("function_id"),
                    "query": row.get("query") or "legacy_information_missing",
                    "database_or_search_engine": row.get("database_or_search_engine")
                    or row.get("database")
                    or "legacy_information_missing",
                    "searched_at": row.get("searched_at")
                    or row.get("date_searched")
                    or datetime.now(timezone.utc).isoformat(),
                    "results_returned": int(row.get("results_screened") or 0),
                    "results_screened": int(row.get("results_screened") or 0),
                    "search_status": "legacy_summary_only",
                    "legacy_original_status": row.get("search_status") or row.get("status"),
                    "legacy_included_source_metadata": included,
                    "legacy_information_missing": [
                        "individual_search_results",
                        "result_rank",
                        "screening_decision_per_result",
                        "result_content_hash",
                    ],
                }
            )
        write_jsonl(project_path / SEARCH_RUNS, migrated_runs)
        report["created_records"]["search_runs"] = len(migrated_runs)
        report["legacy_information_missing"].append(
            "Historical search_log had summaries only; no individual results were fabricated."
        )

    queue_path = project_path / "outputs" / "task_queue.json"
    if queue_path.exists():
        report["preserved_originals"].append(_backup(project_path, queue_path))
        queue = load_json(queue_path)
        if isinstance(queue, dict):
            changed = False
            if not queue.get("project_id"):
                queue["project_id"] = project_id
                changed = True
            for task in queue.get("tasks", []):
                if not task.get("project_id"):
                    task["project_id"] = project_id
                    changed = True
            if changed:
                queue["migration_status"] = "legacy_task_queue_project_id_added"
                dump_json(queue_path, queue)
                report["created_records"]["task_queue_project_binding"] = 1

    report["notes"].append(
        "Legacy summary rows remain legacy_summary_only and cannot support a new complete-search claim."
    )
    _migrate_research_potential_outputs(project_path, report)
    dump_json(report_path, report)
    lines = [
        "# Legacy project migration",
        "",
        f"- Project ID: `{project_id}`",
        f"- Migration version: `{MIGRATION_VERSION}`",
        f"- Migrated at: `{report['migrated_at']}`",
        "",
        "Original files were copied to `outputs/migrations/originals/` before any compatibility update.",
        "Historical per-result records were not reconstructed; unavailable details are marked `legacy_information_missing`.",
    ]
    write_text(project_path / "outputs" / "migration_report.md", "\n".join(lines))
    return report
