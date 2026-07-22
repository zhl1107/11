---
name: qmarker-research-skill
description: Conduct auditable deep research for plant-extract quality markers and produce detailed source-linked reports with reusable visualizations and a self-contained interactive HTML review interface. Includes reproducible literature searches, study-level evidence appraisal, candidate discovery and ranking, China health-food/cosmetic route checks, patent and commercial due diligence, standardized-extract design, and preliminary 1000 kg mass-balance economics. Use for real botanical research reports, Q-marker screening, omics-supported prioritization, commercialization diligence, interactive evidence review, or extract feasibility work from CSV, XLSX, JSON, YAML, or Markdown inputs.
---

# QMarker Research Skill v1

Use the bundled `qmarker` CLI for deterministic parsing, normalization, evidence auditing, scoring, queues, route rules, mass balance, cost calculations, and report packaging. Use Codex browsing/research to collect evidence; use Python to validate, calculate, gate recommendations, and package outputs. Never substitute report polish for evidence depth.

## Workflow

1. Create or inspect a project folder containing `project.yaml` and an `inputs/` directory. Start even when only plant name, part, and extraction method are known.
2. Run `qmarker inspect --project <path>`. If FASTQ, raw MS, mzML, or vendor raw files are detected, ask for processed tables and continue with supported inputs.
3. Run `qmarker discover --project <path>`. Preserve each candidate's provenance. Mark related-species candidates as validation-only and ambiguous identities as `needs_review`.
4. For real projects, read and follow [references/deep_research_protocol.md](references/deep_research_protocol.md). Log searches and extract one structured row per study/document instead of writing unsourced narrative summaries.
5. Read [references/evidence_appraisal.md](references/evidence_appraisal.md) when creating or reviewing `study_evidence`. Preserve positive, null, contradictory, adverse, and failed-development findings.
6. Run `qmarker evidence --project <path>`. Fix structural errors and inspect domain coverage before scoring. An unresearched domain is not equivalent to negative evidence.
7. Never convert relative peak area into mass content. Never transfer plant content directly to extract content. Preserve species, part, matrix, process, analytical method, unit, study design, directness, and limitations.
8. Run `qmarker score --project <path>`. Keep overall score separate from confidence, and obey evidence-coverage recommendation gates. Treat docking, network pharmacology, patents, and company claims as low support for efficacy.
9. Run `qmarker research --project <path> --top-n N`. Review study tables and claim-level citations for each compound before relying on the next rank. Use `qmarker resume` after interruption.
10. Read and follow [references/reporting_and_visualization.md](references/reporting_and_visualization.md) before packaging a final report. Generate detailed Markdown/DOCX, six reusable SVG figures, and a self-contained `interactive_report.html`; do not treat visual polish as additional evidence.
11. Run `qmarker route`, `qmarker economics`, and `qmarker report`, or run the complete pipeline with `qmarker all`. Use `qmarker report --html` to regenerate only the interactive report after reviewing or amending evidence.
12. Label estimates as preliminary when source inputs are incomplete. Stop economics when marker mass balance is impossible. A patent yield may define a sensitivity envelope but is not a verified project yield or cost.

## Commands

```bash
qmarker inspect --project examples/demo_project
qmarker discover --project examples/demo_project
qmarker evidence --project examples/demo_project
qmarker score --project examples/demo_project
qmarker research --project examples/demo_project --top-n 3
qmarker route --project examples/demo_project
qmarker economics --project examples/demo_project
qmarker report --project examples/demo_project
qmarker report --project examples/demo_project --html
qmarker all --project examples/demo_project
qmarker resume --project examples/demo_project
```

Use `--skip-failed` with `research` or `resume` to continue past failed tasks. Use `--compound <canonical-name>` to rerun one compound.

## Data and evidence guardrails

- Accept CSV, XLSX, JSON, YAML, and Markdown. Read project-specific column aliases from `config/column_aliases.yaml`.
- Use source types exactly as defined: `experiment_detected`, `user_provided`, `literature_reported`, `database_reported`, and `related_species_inferred`.
- Keep unsupported and identity-ambiguous compounds in the audit trail; do not silently discard them.
- Keep China's allowed health-function list in `config/product_route_rules.yaml` or a project override. Update it from official sources instead of hard-coding a count.
- Treat commercial, regulatory, market, enterprise, patent, and pricing sections as `information_missing` until traceable sources are supplied.
- Put the main source immediately after the sentence or table row it supports. A bibliography alone does not meet the reviewability requirement.
- Make the final report detailed enough to expose study design, material/matrix, exposure, endpoint, result, narrow supported conclusion, directness, bias risk, limitations, applicability, and unresolved gaps. Do not collapse this evidence into a shallow executive summary.
- Generate reusable figures for ranking, score profile, evidence-domain coverage, absolute content, product-route gates, and economics scenarios. Exclude relative peak area from quantitative content charts.
- Make the HTML self-contained and usable offline. Include section navigation, candidate search/filtering, linked candidate detail tabs, evidence filters, collapsible study records, source links, theme/print controls, and embedded-data download.
- Preserve accessible text, chart labels, tooltips, keyboard-operable native controls, and print styles. A chart must always have a nearby table, value label, or detailed record that permits audit.
- Distinguish official findings, peer-reviewed results, patent applicant disclosures, manufacturer claims, and analyst inference in both data and prose.
- Do not report market size, price, patent freedom to operate, current regulatory eligibility, or production cost from an unverified search snippet.
- Treat demo evidence as synthetic fixtures only; never reuse demo values as real-world evidence.

## Installation

Link or copy this folder to the Codex skills directory as `qmarker-research-skill`, then restart or refresh Codex skill discovery. From the skill directory, run `python -m pip install -e ".[test]"` to install the `qmarker` CLI. In Codex, ensure the bundled Node runtime and `@oai/artifact-tool` workspace dependency are available for XLSX generation. See `README.md` for exact commands, environment variables, and the project schema.
