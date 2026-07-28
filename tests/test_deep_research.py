from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml

from qmarker_skill.candidate_discovery import discover_candidates
from qmarker_skill.deep_research import SEARCH_FIELDS, STUDY_FIELDS, audit_research
from qmarker_skill.html_report import generate_interactive_html
from qmarker_skill.product_route import evaluate_product_route
from qmarker_skill.scoring import score_candidates
from qmarker_skill.standardized_extract import design_standardized_extract
from qmarker_skill.cost_model import run_economics


def _configure_deep_inputs(project: Path) -> None:
    manifest_path = project / "project.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest.setdefault("input_files", {})["study_evidence"] = "inputs/study_evidence.csv"
    manifest["input_files"]["search_log"] = "inputs/search_log.csv"
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _study(index: int, domain: str, compound: str = "Veridic acid") -> dict[str, str]:
    return {
        "study_id": f"T-{index:02d}",
        "citation": f"Test evidence {index}",
        "year": "2026",
        "url": f"https://example.org/study/{index}",
        "domain": domain,
        "compound_name": compound,
        "plant_species": "Planta veridica",
        "plant_part": "root",
        "matrix": "70% ethanol extract",
        "evidence_level": "analytical_primary" if domain != "regulatory" else "official_regulation",
        "study_design": "controlled analytical study",
        "population_model": "three independent batches",
        "sample_size": "3 batches",
        "dose_exposure": "not_applicable",
        "duration": "not_applicable",
        "comparator": "reference standard",
        "endpoint": "identity and marker recovery",
        "result": "The predefined endpoint was measured.",
        "statistical_result": "descriptive statistics",
        "supports": "Narrow test claim.",
        "directness": "direct",
        "risk_of_bias": "low" if domain == "regulatory" else "some_concerns",
        "full_text_status": "official_full_text" if domain == "regulatory" else "full_text",
        "limitation": "Synthetic test record.",
        "applicability": "Software test only.",
        "accessed": "2026-07-21",
    }


def _write_deep_inputs(project: Path, *, invalid: bool = False) -> None:
    _configure_deep_inputs(project)
    domains = [
        "identity_and_quality",
        "content_and_process",
        "efficacy",
        "safety",
        "regulatory",
        "commercial",
        "patent",
    ]
    rows = [_study(index + 1, domain) for index, domain in enumerate(domains)]
    rows.extend(_study(index + 8, domains[index % len(domains)]) for index in range(5))
    if invalid:
        rows[0]["result"] = ""
    with (project / "inputs" / "study_evidence.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=STUDY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    search = {field: "recorded" for field in SEARCH_FIELDS}
    search.update(
        {
            "search_id": "S-01",
            "database_or_search_engine": "synthetic test index",
            "query": "test query",
            "searched_at": "2026-07-21",
            "results_screened": "12",
            "included_sources": json.dumps(
                [
                    {
                        "url": "https://example.org/study/1",
                        "title": "Synthetic evidence page",
                        "opened": True,
                        "accessed": "2026-07-21",
                        "source_type": "synthetic_fixture",
                    }
                ]
            ),
            "excluded_sources": "[]",
            "search_status": "complete",
        }
    )
    with (project / "inputs" / "search_log.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SEARCH_FIELDS)
        writer.writeheader()
        writer.writerow(search)


def test_deep_research_audit_and_outputs(demo_project: Path) -> None:
    _write_deep_inputs(demo_project)
    result = audit_research(demo_project)
    assert result["status"] == "pass"
    assert result["project"]["coverage"] == 1.0
    assert result["project"]["included_records"] == 12
    assert (demo_project / "outputs" / "study_evidence.csv").exists()
    assert (demo_project / "outputs" / "search_log.csv").exists()
    assert (demo_project / "outputs" / "evidence_coverage.md").exists()


def test_deep_research_missing_field_is_detected(demo_project: Path) -> None:
    _write_deep_inputs(demo_project, invalid=True)
    result = audit_research(demo_project)
    assert result["status"] == "needs_work"
    assert any("missing:result" in item for item in result["errors"])


def test_search_result_page_is_not_accepted_as_study_evidence(demo_project: Path) -> None:
    _write_deep_inputs(demo_project)
    path = demo_project / "inputs" / "study_evidence.csv"
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["url"] = "https://www.google.com/search?q=synthetic"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=STUDY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    result = audit_research(demo_project)
    assert any("search_result_url_not_evidence" in error for error in result["errors"])


def test_recommendation_is_capped_when_compound_research_is_absent(demo_project: Path) -> None:
    _write_deep_inputs(demo_project)
    discover_candidates(demo_project)
    ranking = score_candidates(demo_project)
    researched = next(row for row in ranking if row["canonical_name"] == "Veridic acid")
    unresearched = next(row for row in ranking if row["canonical_name"] == "Luminolide")
    assert researched["deep_research_coverage"] == 1.0
    assert unresearched["deep_research_coverage"] == 0.0
    assert unresearched["recommendation"] != "prioritize"
    assert "deep_research:minimum_compound_records" in unresearched["missing_information"]


def test_interactive_report_embeds_claim_level_sources(demo_project: Path) -> None:
    _write_deep_inputs(demo_project)
    discover_candidates(demo_project)
    score_candidates(demo_project)
    summary = {
        "route": evaluate_product_route(demo_project),
        "specification": design_standardized_extract(demo_project),
        "economics": run_economics(demo_project),
    }
    output = generate_interactive_html(demo_project, summary)
    html = output.read_text(encoding="utf-8")
    assert "https://example.org/study/1" in html
    assert "可支持的窄结论" in html
    assert "局限" in html
    assert "source registry" not in html.lower()
