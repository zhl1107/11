# QMarker Research Skill v1

QMarker Research is a Codex Skill plus a deterministic Python CLI. Codex performs online research and writes source-bearing evidence; Python validates, normalizes, scores, gates, calculates, and packages the result. The CLI never pretends that it has searched the web.

## Install

```powershell
cd qmarker-research-skill
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
$target = Join-Path $env:USERPROFILE ".codex\skills\qmarker-research-skill"
New-Item -ItemType Junction -Path $target -Target (Resolve-Path ".")
```

On macOS/Linux, use `.venv/bin/python` and symlink the folder into `${CODEX_HOME:-$HOME/.codex}/skills/qmarker-research-skill`. Refresh Codex Skill discovery afterward.

Core CSV, JSON, Markdown, XLSX, and DOCX outputs require only the Python dependencies declared in `pyproject.toml`. XLSX files use `openpyxl`; Node and `@oai/artifact-tool` are not required.

## Minimal project

```yaml
project_name: Example root extract
plant:
  name: Accepted botanical name
  synonyms: [Botanical synonym]
  part: root
  extraction_method: 70% ethanol
input_files: {}
```

All input mappings are optional. Codex creates and imports the intermediate discovery and research ledgers during the workflow; the user does not need to populate them manually. Supported inputs are CSV, XLSX, JSON, YAML, and Markdown. FASTQ, mzML, vendor raw MS files, and similar raw data require processed result tables.

## Real workflow

```bash
qmarker inspect --project <project>
qmarker discovery-plan --project <project>
# Codex browses, opens sources, and writes candidate-source rows.
qmarker import-discovery --project <project> --file <codex-results>
qmarker discover --project <project>
qmarker score --project <project>
qmarker next-task --project <project>
qmarker research-plan --project <project> --compound "candidate"
# Codex browses and writes study, commercial, and search records.
qmarker import-research --project <project> --kind study_evidence --file <file>
qmarker import-research --project <project> --kind commercial_evidence --file <file>
qmarker import-research --project <project> --kind search_log --file <file>
qmarker evidence --project <project>
qmarker score --project <project>
qmarker research --project <project> --compound "candidate"
qmarker route --project <project>
qmarker economics --project <project>
qmarker report --project <project>
```

Repeat `next-task` through the requested Top N. `research` packages evidence and validates the compound dossier; it does not browse. Invalid packages are `needs_review`, not `completed`.

## Synthetic offline demo

```bash
qmarker all --project examples/demo_project
```

The demo contains eight fictional candidates and synthetic evidence, prices, processes, and organizations. It proves deterministic behavior only; it is not a live research test and no demo value may be reused in a real project.

## Important outputs

- `candidate_sources.csv`, `candidate_pool.csv`, `candidate_ranking.xlsx`
- `study_evidence.csv`, `search_log.csv`, `evidence_coverage.json/md`
- `task_queue.json` and per-compound `validation.json`
- per-compound identity, content, study, technical, commercial, risk, and independent judgement files
- `product_route_report.md`, `standardized_extract_specification.xlsx`
- `mass_balance.xlsx`, `cost_model.xlsx`, `economics.json`
- `final_judgement.json/md`, `final_project_report.md/docx`
- optional `interactive_report.html` and SVG review figures

## Decision behavior

- Scores expose `automated_evidence_score`, `manual_expert_adjustment`, `final_score`, and `evidence_confidence` separately.
- Efficacy evidence cannot increase safety readiness. Commercial potential requires traceable commercial observations.
- Route checks are `true`, `false`, or `unknown`. Missing official regulatory configuration produces `regulatory_review_required`.
- Marker roles use efficacy, QC, analytical, identity, and safety-control suitability; overall rank is not the selector.
- Red-team judgement can overturn a score because of identity, related-species-only evidence, safety, route, content, standardization, mass balance, cost, prediction-only evidence, or untraceable commercial data.
- Economics are `decision_grade`, `pre_feasibility_estimate`, or `information_insufficient`. Critical missing parameters suppress precise unit cost.

## Current v1 limits

- No independent agent framework, web frontend, cloud database, paid-database login, raw-omics pipeline, formal FTO opinion, factory engineering package, or investment-grade financial model.
- Regulatory, commercial, patent, supplier, and price facts remain current only to the recorded source and access date.
- Automated evidence appraisal is a transparent triage aid, not GRADE, Cochrane RoB, a toxicology opinion, or legal advice.
- A `decision_grade` cost label requires predominantly measured/pilot/quotation/local-price critical inputs; ordinary user assumptions remain pre-feasibility.

## Development

```bash
python -m pip install -e ".[test]"
pytest
qmarker --help
```

Released under the [MIT License](LICENSE).
