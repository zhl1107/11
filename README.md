# QMarker Research Skill v1

QMarker Research is a Codex-compatible skill plus a deterministic Python CLI for plant-extract quality-marker screening, evidence organization, candidate ranking, sequential compound dossiers, product-route triage, standardized-extract design, preliminary production economics, reusable SVG visualizations, and self-contained interactive HTML reports.

The software does **not** fabricate literature, regulations, companies, patents, prices, market facts, or safety conclusions. Real-world claims enter through source-bearing project inputs; missing evidence remains visibly missing. The bundled demo is entirely synthetic.

## Install

Register the folder with Codex. On Windows PowerShell, a junction keeps the workspace copy as the editable source:

```powershell
$skillTarget = Join-Path $env:USERPROFILE ".codex\skills\qmarker-research-skill"
New-Item -ItemType Junction -Path $skillTarget -Target (Resolve-Path ".")
```

On macOS/Linux:

```bash
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
ln -s "$(pwd)" "${CODEX_HOME:-$HOME/.codex}/skills/qmarker-research-skill"
```

Then install the CLI and refresh/restart Codex so it re-discovers `SKILL.md`:

```bash
cd qmarker-research-skill
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
```

On macOS/Linux, activate with `.venv/bin/activate`. Codex workspaces already provide the Node runtime and `@oai/artifact-tool` used for XLSX authoring. Outside Codex, set:

```text
QMARKER_NODE=/absolute/path/to/node
QMARKER_NODE_MODULES=/absolute/path/to/node_modules
```

`QMARKER_NODE_MODULES` must contain `@oai/artifact-tool`. If it is unavailable, Markdown/CSV/JSON/DOCX outputs still run, while XLSX generation reports a clear setup error.

## Project contract

Create `project.yaml` with plant metadata and file mappings:

```yaml
project_name: Example
plant:
  name: Plant name
  part: root
  extraction_method: 70% ethanol
input_files:
  compounds: inputs/compounds.csv
  literature_candidates: inputs/literature_candidates.yaml
  content_evidence: inputs/content_evidence.csv
  activity_evidence: inputs/activity_evidence.json
  study_evidence: inputs/study_evidence.yaml
  search_log: inputs/search_log.yaml
  compound_scores: inputs/compound_scores.csv
  route_evidence: inputs/route_evidence.yaml
  standardized_extract: inputs/standardized_extract.yaml
  cost_parameters: inputs/cost_parameters.yaml
```

All mappings are optional. A plant-only project is valid and produces a candidate search plan plus explicit evidence gaps. Supported files are CSV, XLSX, JSON, YAML, and Markdown. FASTQ, mzML, vendor raw MS files, and similar raw data are rejected with a request for processed result tables.

## Run the synthetic demo

```bash
qmarker inspect --project examples/demo_project
qmarker evidence --project examples/demo_project
qmarker all --project examples/demo_project
qmarker report --project examples/demo_project --html
```

The generated files are placed under `examples/demo_project/outputs/`.

The full pipeline writes a detailed `final_project_report.md`, DOCX, six reusable SVG charts under `outputs/charts/`, and `interactive_report.html`. The HTML works offline and supports candidate search/filtering, linked score and detail views, evidence filtering, expandable study records, route and economics review, source searching, print layout, and embedded-data download.

## Evidence rules

- Deep research uses a study-level evidence ledger with design, sample/model, dose or exposure, endpoints, result, statistics, directness, risk of bias, full-text status, limitations, and a direct source URL.
- `qmarker evidence` audits project coverage against `config/research_depth.yaml` and writes `study_evidence.csv`, `search_log.csv`, and `evidence_coverage.md/json`.
- Claims in generated research reports carry their main reference immediately after the statement; patents and company pages are labeled as applicant/manufacturer evidence rather than independent validation.
- Final reports expose study design, material and matrix, exposure, endpoint, result, supported conclusion, directness, bias risk, limitations, applicability, and missing information instead of reducing research to an unsourced summary.
- Interactive and static charts are generated from structured outputs; relative peak area is excluded from quantitative content figures.
- Relative peak area is non-quantitative and never enters marker mass balance.
- Plant, plant-part, extract, and project-measured content are separate matrices.
- Related-species evidence is capped and marked as validation-only.
- Ambiguous names and unknown peaks remain `needs_review`.
- Scores are 0-10 sub-scores; Python applies weights from `config/scoring.yaml`.
- Route rules are configuration data. The default health-function list is intentionally empty until updated from an official source.
- Economics are labeled `pre_feasibility_estimate` unless all critical inputs are source-backed.
- Missing critical cost inputs return `information_insufficient`; the CLI does not invent a precise unit cost.

## Queue control

```bash
qmarker research --project <project> --top-n 3
qmarker resume --project <project>
qmarker resume --project <project> --skip-failed
qmarker research --project <project> --compound "compound name"
```

The queue persists in `outputs/task_queue.json`. Completed entries are not repeated unless a specific compound is requested.

## License

Released under the [MIT License](LICENSE).
