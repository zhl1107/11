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
    parser = argparse.ArgumentParser(prog="qmarker", description="QMarker Research Skill v1.5.1")
    sub = parser.add_subparsers(dest="command", required=True)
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
    import_research.add_argument("--kind", required=True, choices=("study_evidence", "commercial_evidence", "search_log"))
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
    try:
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
            result = import_research_results(args.project, args.file, args.kind)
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
    except QMarkerError as exc:
        print(f"qmarker error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, default=json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
