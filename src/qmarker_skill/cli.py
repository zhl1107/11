from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .candidate_discovery import discover_candidates
from .cost_model import run_economics
from .deep_research import audit_research, require_valid_research
from .html_report import generate_interactive_html
from .input_parser import inspect_project
from .product_route import evaluate_product_route
from .project_management import (
    archive_project,
    clone_project,
    create_project,
    create_source_reuse_record,
    derive_project_status,
    ensure_project_identity,
    freeze_project,
    list_projects,
    register_project,
    resume_project,
    validate_project,
)
from .research_ledger import import_search_bundle
from .research_workflow import (
    create_compound_research_plan,
    create_discovery_plan,
    import_discovery_results,
    import_research_results,
    next_research_task,
)
from .report_generator import (
    generate_compound_report,
    generate_economics_workbooks,
    generate_final_reports,
    generate_ranking_workbook,
    generate_specification_workbook,
)
from .scoring import score_candidates
from .run_tracking import RunTracker
from .standardized_extract import design_standardized_extract
from .task_queue import run_queue
from .utils import QMarkerError, json_default
from .web_access import (
    create_web_access_challenge,
    require_research_access,
)


def _project(value: str) -> Path:
    path = Path(value).resolve()
    if not path.exists():
        raise argparse.ArgumentTypeError(f"项目目录不存在: {value}")
    return path


def _run_research(args: argparse.Namespace) -> dict:
    require_research_access(args.project, evidence_mutation=False)
    require_valid_research(args.project)
    return run_queue(
        args.project,
        lambda compound: generate_compound_report(args.project, compound),
        top_n=getattr(args, "top_n", None),
        skip_failed=getattr(args, "skip_failed", False),
        compound=getattr(args, "compound", None),
    )


def command_all(project: Path, *, skip_failed: bool = False) -> dict:
    web = require_research_access(project, evidence_mutation=False)
    quality = inspect_project(project)
    candidates = discover_candidates(project)
    if not candidates:
        create_discovery_plan(project)
        raise QMarkerError(
            "Candidate pool is empty. Codex must execute outputs/research_tasks/discovery_plan.json, "
            "write source-bearing discovery results, and run import-discovery before qmarker all."
        )
    evidence = require_valid_research(project)
    ranking = score_candidates(project)
    generate_ranking_workbook(project)
    queue = run_queue(project, lambda compound: generate_compound_report(project, compound), skip_failed=skip_failed)
    route = evaluate_product_route(project)
    specification = design_standardized_extract(project)
    generate_specification_workbook(project, specification)
    economics = run_economics(project)
    if economics.get("scenarios"):
        generate_economics_workbooks(project, economics)
    reports = generate_final_reports(project, {"route": route, "specification": specification, "economics": economics})
    return {
        "quality": quality["status"],
        "web_access": web,
        "candidates": len(candidates),
        "evidence_audit": evidence["status"],
        "ranking": len(ranking),
        "completed_tasks": len([task for task in queue["tasks"] if task["status"] == "completed"]),
        "route": route["selected_route"],
        "reports": [str(path) for path in reports],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qmarker", description="QMarker Research Skill v1.6.0")
    sub = parser.add_subparsers(dest="command", required=True)
    project = sub.add_parser(
        "project",
        help="create, list, validate, freeze, archive, clone, resume, or review cross-project source reuse",
    )
    project_sub = project.add_subparsers(dest="project_command", required=True)
    create = project_sub.add_parser("create")
    create.add_argument("--path", required=True, type=Path)
    create.add_argument("--name", required=True)
    create.add_argument("--plant-name", default="")
    create.add_argument("--plant-part", default="")
    create.add_argument("--extraction-method", default="")
    create.add_argument(
        "--research-mode",
        default="live_research_mode",
        choices=("live_research_mode", "synthetic_fixture_mode"),
    )
    project_sub.add_parser("list")
    for action in ("status", "validate", "freeze", "archive", "resume"):
        command = project_sub.add_parser(action)
        command.add_argument("--project", required=True, type=_project)
    clone = project_sub.add_parser("clone")
    clone.add_argument("--project", required=True, type=_project)
    clone.add_argument("--target", required=True, type=Path)
    clone.add_argument("--name")
    reuse = project_sub.add_parser("reuse-source")
    reuse.add_argument("--project", required=True, type=_project)
    reuse.add_argument("--from-project", required=True, type=_project)
    reuse.add_argument("--source-record-id", required=True)
    for field in (
        "plant-review",
        "plant-part-review",
        "extraction-review",
        "evidence-object-review",
        "function-review",
        "directness-review",
        "cutoff-review",
    ):
        reuse.add_argument(f"--{field}", required=True)
    for name in ("inspect", "web-check", "discover", "discovery-plan", "evidence", "score", "route", "economics", "report", "all", "next-task"):
        command = sub.add_parser(name)
        command.add_argument("--project", required=True, type=_project)
        if name == "all":
            command.add_argument("--skip-failed", action="store_true")
        if name == "report":
            command.add_argument("--html", action="store_true", help="only regenerate the self-contained interactive HTML report")
    import_discovery = sub.add_parser("import-discovery")
    import_discovery.add_argument("--project", required=True, type=_project)
    import_discovery.add_argument("--file", type=Path)
    research_plan = sub.add_parser("research-plan")
    research_plan.add_argument("--project", required=True, type=_project)
    research_plan.add_argument("--compound", required=True)
    import_research = sub.add_parser("import-research")
    import_research.add_argument("--project", required=True, type=_project)
    import_research.add_argument("--file", required=True, type=Path)
    import_research.add_argument("--kind", required=True, choices=("study_evidence", "commercial_evidence", "search_log", "search_bundle"))
    research = sub.add_parser("research")
    research.add_argument("--project", required=True, type=_project)
    research.add_argument("--top-n", type=int)
    research.add_argument("--skip-failed", action="store_true")
    research.add_argument("--compound")
    resume = sub.add_parser("resume")
    resume.add_argument("--project", required=True, type=_project)
    resume.add_argument("--top-n", type=int)
    resume.add_argument("--skip-failed", action="store_true")
    resume.add_argument("--compound")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    tracker: RunTracker | None = None
    try:
        if args.command == "project":
            if args.project_command == "list":
                result = {"projects": list_projects()}
                print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
                return 0
            if args.project_command == "create":
                result = create_project(
                    args.path,
                    project_name=args.name,
                    plant_name=args.plant_name,
                    plant_part=args.plant_part,
                    extraction_method=args.extraction_method,
                    research_mode=args.research_mode,
                )
                tracker = RunTracker(args.path, "project create")
                tracker.complete(result)
                register_project(args.path)
                print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
                return 0
            if args.project_command == "clone":
                result = clone_project(args.project, args.target, project_name=args.name)
                tracker = RunTracker(args.target, "project clone")
                tracker.complete(result)
                register_project(args.target)
                print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
                return 0
            if args.project_command == "reuse-source":
                ensure_project_identity(args.project)
                tracker = RunTracker(args.project, "project reuse-source")
                result = create_source_reuse_record(
                    args.project,
                    args.from_project,
                    args.source_record_id,
                    plant_review=args.plant_review,
                    plant_part_review=args.plant_part_review,
                    extraction_review=args.extraction_review,
                    evidence_object_review=args.evidence_object_review,
                    function_review=args.function_review,
                    directness_review=args.directness_review,
                    cutoff_review=args.cutoff_review,
                )
                tracker.complete(result)
                register_project(args.project)
                print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
                return 0
            ensure_project_identity(args.project)
            tracker = RunTracker(args.project, f"project {args.project_command}")
            if args.project_command == "status":
                result = derive_project_status(args.project)
            elif args.project_command == "validate":
                result = validate_project(args.project)
            elif args.project_command == "freeze":
                result = freeze_project(args.project)
            elif args.project_command == "archive":
                result = archive_project(args.project)
            elif args.project_command == "resume":
                result = resume_project(args.project)
            else:
                parser.error("unknown project command")
                return 2
            tracker.complete(result)
            register_project(args.project)
            print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
            return 0

        ensure_project_identity(args.project)
        tracker = RunTracker(args.project, args.command)
        if args.command == "inspect":
            result = inspect_project(args.project)
        elif args.command == "web-check":
            result = create_web_access_challenge(args.project)
        elif args.command == "discover":
            require_research_access(args.project, evidence_mutation=False)
            result = {"candidates": len(discover_candidates(args.project))}
        elif args.command == "discovery-plan":
            require_research_access(args.project, evidence_mutation=True)
            result = create_discovery_plan(args.project)
        elif args.command == "import-discovery":
            require_research_access(args.project, evidence_mutation=True)
            result = import_discovery_results(args.project, args.file)
        elif args.command == "research-plan":
            require_research_access(args.project, evidence_mutation=True)
            result = create_compound_research_plan(args.project, args.compound)
        elif args.command == "import-research":
            require_research_access(args.project, evidence_mutation=True)
            result = (
                import_search_bundle(args.project, args.file)
                if args.kind == "search_bundle"
                else import_research_results(args.project, args.file, args.kind)
            )
        elif args.command == "next-task":
            require_research_access(args.project, evidence_mutation=True)
            result = next_research_task(args.project)
        elif args.command == "evidence":
            require_research_access(args.project, evidence_mutation=False)
            result = audit_research(args.project)
        elif args.command == "score":
            require_research_access(args.project, evidence_mutation=False)
            ranking = score_candidates(args.project)
            generate_ranking_workbook(args.project)
            result = {"ranked": len(ranking)}
        elif args.command in {"research", "resume"}:
            result = _run_research(args)
        elif args.command == "route":
            require_research_access(args.project, evidence_mutation=False)
            route = evaluate_product_route(args.project)
            specification = design_standardized_extract(args.project)
            generate_specification_workbook(args.project, specification)
            result = {"route": route, "specification": specification}
        elif args.command == "economics":
            require_research_access(args.project, evidence_mutation=False)
            economics = run_economics(args.project)
            if economics.get("scenarios"):
                generate_economics_workbooks(args.project, economics)
            result = economics
        elif args.command == "report":
            require_research_access(args.project, evidence_mutation=False)
            route = evaluate_product_route(args.project)
            specification = design_standardized_extract(args.project)
            economics = run_economics(args.project)
            summary = {"route": route, "specification": specification, "economics": economics}
            paths = (generate_interactive_html(args.project, summary),) if args.html else generate_final_reports(args.project, summary)
            result = {"reports": [str(path) for path in paths]}
        elif args.command == "all":
            result = command_all(args.project, skip_failed=args.skip_failed)
        else:
            parser.error("unknown command")
            return 2
        tracker.complete(result)
        register_project(args.project)
    except QMarkerError as exc:
        if tracker:
            tracker.fail(exc)
        print(f"qmarker error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        if tracker:
            tracker.fail(exc)
        raise
    print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
