---
name: qmarker-research-skill
description: Conduct auditable live-Web research on the research potential of botanical or traditional-medicine candidate compounds across a fixed set of 24 health functions. Map evidence stage, mechanism, directness, consistency, positive/null/negative/contradictory findings, and next experiments. Q-marker suitability, regulation, safety, commercial evidence, and economics remain downstream product-development modules and never erase research potential.
---

# QMarker Research Skill v1.7.3 — Report Deduplication and Evidence Attribution Fix

Use Codex browsing for research and the bundled `qmarker` CLI for deterministic validation, normalization, scoring, gating, mass balance, workbooks, and packaging. Python does not browse. Never imply that a CLI command has searched the internet.

## Mandatory live-Web gate

For every real project, run `qmarker web-check --project <path>` before research. This creates a current-run challenge containing a random `verification_nonce`, `run_id`, immutable `web_run_id`, `created_at`, and two-hour `expires_at`. The authoritative challenge lives in the ignored `.qmarker_runtime/` directory; a proof committed to the repository can never authorize a new run.

Codex must then use browsing in the current session, open substantive academic, database, government, patent, and company pages, and write the unchanged nonce, run ID, Web run ID, project ID, and expiry back to `inputs/web_access_status.json`. Set `verified_by_codex_browsing: true`, record `verified_at`, declare all verified capabilities, and store at least one opened page of each required type with URL, title, publication date when available, access date, page type, and `opened: true`. Do not invent this proof and do not copy a proof from an earlier session. Once validated, the proof is appended immutably to `inputs/web_access_attestations.jsonl`.

The real-project workflow may continue only when the current challenge and proof match, are unexpired, and produce `live_search_available: true`. An expired proof, nonce/run-ID mismatch, `web_access_unavailable`, or `cached_search_only` blocks evidence creation. When blocked, preserve `research_status: blocked_no_live_web_access`, list unfinished stages and local-only outputs, ask the user to enable network access, and stop. Never fill literature, regulation, patent, company, market, price, or cost-source gaps from model memory.

Use exactly one declared execution mode:

- `live_research_mode`: new real evidence is allowed only with a valid current-run Web proof.
- `frozen_evidence_recompute_mode`: source-bearing evidence explicitly frozen in `project.yaml` may be rescored and repackaged offline, but must not be extended or modified. Reports must say `derived_from_frozen_evidence` and show `original_research_cutoff_date`.
- `synthetic_fixture_mode`: offline CI/demo data only; it must never be presented as live research.

Keep `search_log` as a human-readable summary, but persist the complete search process in three append-only ledgers:

- `inputs/search_runs.jsonl`: one record per actual query, with unique `search_run_id`, project ID, bound `web_run_id` and nonce, stage, candidate/extract, function, engine, timestamp, returned/screened counts, and status.
- `inputs/search_results.jsonl`: one record for every returned result, including excluded, duplicate, not-opened, and pending results. Preserve rank, title, URL, metadata, screening decision, standardized exclusion reason, evidence links, and a content/metadata hash.
- `inputs/source_records.jsonl`: one record for each opened substantive source admitted to extraction. Store metadata, structured extraction, a short verification note/hash, and an allowed local-file path when applicable; do not save copyrighted full text by default.

Every formal candidate, study, commercial, content, regulatory, price, or other evidence record created from browsing must reverse-link `search_run_id`, `result_id`, and `source_record_id`. Save excluded results as carefully as included results. Only sources whose substantive page was opened and checked may enter `source_records` or formal evidence. Search-result pages, snippets, and free text such as “ranked result set” are never source records.

Validate each historical search against the immutable attestation identified by its own `web_run_id`. A later proof must neither invalidate nor authorize an earlier search. An expired proof cannot authorize a new search, but searches timestamped inside that proof’s original validity window remain historically valid.

Synthetic CI/demo projects may run offline only when explicitly marked `research_mode: synthetic_fixture` or with a synthetic demo notice. Their status must remain `synthetic_fixture_not_live_research`, never `research_complete`.

## Primary objective and fixed 24-function research scope

The primary task is:

> 对植物或中药材候选成分在固定24项健康功能中的研究潜力开展可审计联网调研。

Keep these distinctions explicit:

- “研究潜力”不等于“功能宣称成立”。
- “不能宣称”不等于“没有科研价值”。
- 机制和细胞证据可形成早期研究信号，但不能独立形成宣称准备度。
- 提取物证据不能直接归因于单体，但可作为单体研究方向的背景支持。
- 单体证据不能自动证明复杂提取物。
- 缺少安全、法规、商业、成本或批次含量信息不得清零科研潜力或停止科研候选。

Load `config/research_scope.yaml`. The project scope is immutable:

- `mode: fixed_health_function_allowlist`
- `scope_version: user_defined_24_functions`
- `allow_other_health_functions: false`

Candidate chemistry discovery stays broad. After identity and content work, however, scientific-value scoring, health-food function market fit, the health-food Top-N order, health-food route matching, and health-food primary efficacy-marker selection may use only evidence mapped to one of the configured 24 functions. Keep base commercial feasibility and cosmetic commercial potential separate; neither is automatically zero merely because no health-food function matches.

For every candidate, complete a 24-row research-potential matrix. In addition
to legacy technical compatibility fields, every cell must contain
`research_potential_level`, `research_potential_score`, `evidence_stage`,
`evidence_consistency`, `compound_direct_support`, `extract_level_support`,
`mechanism_support`, positive/null/negative/contradictory counts,
`highest_evidence_level`, `research_rationale`, `key_findings`, `key_sources`,
`main_uncertainties`, and `recommended_next_experiment`.

Use `high_priority`, `promising`, `early_signal`, `no_clear_signal`, and
`not_yet_researched`. Human reports must display these as `优先深入研究`,
`具有较好潜力`, `存在早期线索`, `暂未发现明确线索`, and `尚未完成调研`.

Classify every function record with one evidence role: `compound_direct_function_evidence`, `standardized_extract_direct_function_evidence`, `plant_extract_direct_function_evidence`, `mechanism_support_only`, or `indirect_or_extrapolated`. A `true` health-function support result requires a matching evidence object, directness, eligible evidence level, explicit functional endpoint, acceptable appraisal, a traceable source, and an actually positive result. Study design alone never converts a null, negative, contradictory, or adverse result into positive direct support. Plant-extract efficacy cannot be attributed to one compound, and compound efficacy cannot prove the complex extract.

Before research-potential scoring, normalize every admitted record into exactly
one attribution role:

- `compound_direct_evidence`: the experiment actually used the target compound,
  named it or a reliable alias, reported its dose or concentration, and produced
  an endpoint attributable to that compound;
- `compound_specific_secondary_evidence`: a systematic review, meta-analysis,
  narrative review, patent, or other compound-specific record that is relevant
  but is not an original compound experiment;
- `extract_background_evidence`: a plant extract, enriched fraction, volatile
  oil, formula, or mixture without a compound-specific intervention;
- `class_level_background_evidence`: evidence for a chemical class, analogue,
  related compound, or review that merely mentions the target;
- `mechanism_only_evidence`: biochemical, docking, network-pharmacology,
  database, or other mechanism-only signal.

Never infer a review from the substring `review` inside source labels such as
`peer_reviewed_full_text`; use explicit study design, evidence level, source
type, or review-title phrases. Extract evidence may improve relevance and
compound–extract linkage, but it never enters `compound_direct_support`, never
sets the compound's highest direct level, and cannot independently create a
first-tier candidate. Generate `outputs/evidence_attribution_audit.json` and
`.csv` with the original role, corrected role, reason, scoring inclusion,
direct-evidence inclusion, and score effect for every candidate–study
relationship.

Keep `health_function_support_state`, `regulatory_route_support_state`, and
`claim_readiness` independent. They must never zero research potential, remove
mechanism/cell evidence, or control the ranking of research directions.

Score research potential from 0–10 using evidence strength 25%, directness 15%,
consistency 15%, target-function relevance 15%, compound–extract linkage 10%,
replication 5%, novelty/gap value 10%, and experimental feasibility 5%. Only
positive findings raise potential; null, negative, contradictory, and adverse
results reduce consistency.

Use `not_yet_researched` when searching is incomplete or screening was not
prioritized. Use `no_clear_signal` only after a complete function-specific
negative search with a valid structured search log. Never describe incomplete
research as no value.

General anti-inflammatory, antimicrobial, antitumour, neuroprotective, or similar broad activities are out of scope unless explicitly linked to one of the 24 functions. Even when linked, they are auxiliary mechanisms rather than standalone function evidence. If no function has claim-supporting evidence, retain `health_food_function_match: false` but continue research-potential scoring.

Produce three independent rankings: research potential, Q-marker suitability,
and product-development readiness.

Before assigning a function status, run a broad bilingual relevance scan using
the compound standard name, aliases, CAS, chemical class, official function
name, experimental endpoints, physiological or disease models, and mechanism
terms. Any credible signal triggers a second, function-directed search. Store
the covered, signal and no-signal function IDs in the search log; a blank
structured evidence cell is not proof that the search was completed.

Research recommendations use `primary_research_target`,
`priority_advancement_target`, `worth_validating`, `low_priority_reserve`, or
`not_recommended_for_investment`. Function recommendations use
`first_choice_direction`, `priority_validation_direction`,
`worth_supplementary_validation`, `not_current_priority`, or
`do_not_continue`. Human reports must never display `supporting_direction` or
“辅助研究方向”. Missing product-development evidence must never create a
default research `stop`.

Extract concrete study data whenever present in the full text, abstract,
patent, official record, or company page. Every evidence row records
`data_access_level`; numeric abstract data remain usable but must be labelled
“数据来源：论文摘要”. Every factual report conclusion receives a stable
`claim_id` linked to supporting evidence IDs, source record IDs and direct
URLs. Human reports show the concrete model, groups, sample size or repeats,
dose, duration, comparator, endpoint, numeric result, statistics, limitation
and applicability—not an unsupported label such as “细胞研究” or “专利数据”.

The main Markdown, DOCX and HTML views show only meaningful or completed
low-priority directions. They hide incomplete/no-result rows by default and
place the complete 24-function coverage table in the technical appendix.
Commercial research remains required for priority compounds and the source
material/extract, with companies, products, specifications, purity, price or a
specific not-found item, date and traceable source.

Human reports use one project-level conclusion and priority section, one
signal-bearing compound×function matrix, concise candidate details, 10–15 key
data rows, and technical-file references for complete matrices and evidence
ledgers. Do not render the same full study narrative in multiple sections.
Interactive HTML uses five primary areas—research conclusions, research
browsing, key evidence, commercial/development, and a collapsed technical
appendix. Candidate and function details open in a shared evidence drawer;
key-study, supplier, price, patent, regulatory, cost, and audit details remain
collapsed until requested.

Recommended experiments must be function-specific. Store candidate, function,
current evidence gap, model, primary and secondary endpoints, positive control,
dose basis, minimum group design, decision rule, and supporting evidence IDs.
Candidate views show only the top one or two experiments; the report-level
strategy summarizes distinct function classes rather than repeating every
candidate sentence.

Keep `project_research_scope` separate from `current_regulatory_catalog_snapshot`. Update the latter from current official Chinese sources and report changes, but never allow a catalog update to expand the fixed project scope automatically.

## Required execution order

### 0. Create or recover an isolated project

1. Create a project with `qmarker project create --path <path> --name "<name>"` or register an existing project by running any project-aware command.
2. Treat `project_id` as immutable. Every search task/run/result, source, evidence row, candidate, score, route result, marker, cost record, task, and run manifest must carry that ID.
3. Never import an explicit foreign project ID. Cross-project reuse requires a separate reuse review of species, part, extraction, evidence object, function, directness, and cutoff; reused material is not automatically direct evidence.
4. Use `qmarker project status` and `qmarker project resume` after interruption. Resume from actual outputs, task validation, and run history; do not repeat completed work.
5. Use `qmarker project freeze` before offline recomputation. The freeze manifest hashes evidence, configs, and search ledgers. If any hash changes, stop with `blocked_frozen_evidence_modified`.

### 1. Inspect and freeze scope

1. Read `project.yaml` and every declared supported input.
2. Run `qmarker inspect --project <path>`.
3. Record accepted botanical name and synonyms, part, starting material, extraction process, target matrix, intended route/population, geography when relevant, and research cut-off date.
4. If FASTQ, mzML, raw mass-spectrometry, or vendor raw files appear, request processed result tables. Continue with usable inputs.
5. Read [references/deep_research_protocol.md](references/deep_research_protocol.md) for every real research project and [references/evidence_appraisal.md](references/evidence_appraisal.md) before extracting studies.

### 2. Perform candidate discovery, not just file merging

1. Run `qmarker discovery-plan --project <path>`.
2. Execute every pending task in `outputs/research_tasks/discovery_plan.json` with browsing. Search accepted species and synonyms, exact part, comparable process, reported constituents, Q-markers, official/pharmacopoeial markers, active constituents, databases, and—only when needed—related species.
3. Open the substantive source. Do not use a search-result snippet as evidence.
4. Write one candidate–source relationship per row to `inputs/discovery_candidates.csv`. Populate source type/title, DOI or direct URL, target plant, part, process, directness, related-species flag, identity confidence, review status, and access date.
5. Keep an unknown peak unknown. Never assign an identity from exact mass, retention time, database hit, or related species alone.
6. Run `qmarker import-discovery --project <path>`, then `qmarker discover --project <path>`.
7. Review `outputs/candidate_sources.csv` and `candidate_pool.csv`. Related-species candidates must remain indirect and `needs_review`.

If only plant information exists, do not stop after generating the plan. Codex must perform the searches and write back the results before scoring.

### 3. Build and audit the evidence ledger

Use staged research rather than immediately performing 24 deep searches for every compound:

1. Stage 1: identity, target-plant/part presence, absolute content, and process prescreening.
2. Stage 2: project plant/extract-level rapid screening across all 24 functions.
3. Stage 3: full 24-function candidate research only for the configured `screening_top_m` candidates or candidates with a credible in-scope signal.
4. Stage 4: study-level audit for the final `deep_research_top_n`.

Every candidate still receives 24 matrix rows. Non-prioritized cells must remain `unknown`, `function_score: 0`, and `research_status: screening_not_prioritized`.

For each candidate selected by this staged process:

1. Run `qmarker research-plan --project <path> --compound "<name>"`.
2. Search identity, content/process, efficacy, safety, regulatory, commercial, and patent domains. For each health function use the configured Chinese terms, English terms, endpoint terms, model terms, and exclusions together with compound names/aliases/identifiers and plant names/synonyms. Record searches, including negative searches and access barriers.
3. Extract one row per study, official document, patent family, or commercial observation. Preserve positive, null, negative, contradictory, and adverse findings.
4. Before importing evidence, write a search bundle containing `search_runs`, every `search_result`, and admitted `source_records`; import it first:

```bash
qmarker import-research --project <path> --kind search_bundle --file <bundle.json>
qmarker import-research --project <path> --kind study_evidence --file <file>
qmarker import-research --project <path> --kind commercial_evidence --file <file>
qmarker import-research --project <path> --kind search_log --file <file>
```

5. Run `qmarker evidence --project <path>`. Repair structural errors before scoring.
6. Put the main reference immediately after each substantive claim. A bibliography alone is not sufficient.
7. Leave unverified areas as `information_missing`, `not_researched`, or `searched_no_eligible_evidence`. Never convert an absence of evidence into a negative finding.

### 4. Score and research Top 1 through Top N

1. Run `qmarker score --project <path>`.
2. Inspect `automated_evidence_score`, `manual_expert_adjustment`, `final_score`, and `evidence_confidence` separately.
3. Do not let efficacy records increase safety readiness. Safety uses safety evidence only; regulatory readiness uses candidate-level official identity/status/pathway evidence only; commercial potential requires traceable commercial evidence. A current global regulatory framework never increases every candidate's score.
4. Use `qmarker next-task --project <path>` to obtain the next candidate and its research plan.
5. Complete and audit that candidate’s evidence, rerun scoring, then run `qmarker research --project <path> --compound "<name>"`.
6. Check the task’s `validation` object in `outputs/task_queue.json`. Only `pass` becomes `completed`; failed packages become `needs_review`.
7. Continue to the next rank. Use `qmarker resume --project <path> --top-n N` after interruption. Completed tasks are not repeated.

`qmarker research` packages and validates already researched evidence; it is not the browsing step. Codex must complete steps 1–5 for each candidate before relying on the report.

### 5. Decide route, marker combination, and economics

1. Update a project override of `config/product_route_rules.yaml` only from a current official Chinese source. Save jurisdiction, official source, version/status, and retrieval/as-of date. Do not hard-code the number of allowed functions.
2. Run `qmarker route --project <path>`. Interpret route gates as `true`, `false`, or `unknown`. Bind every route conclusion to `candidate_or_extract`, `selected_function`, and `product_route`; do not borrow evidence maturity from another compound or function. Report the exact supporting candidate, supporting extract, function-specific highest level, direct evidence, safety level, and regulatory status. Missing regulatory configuration must yield `regulatory_review_required`, never an automatic cosmetic fallback.
   Use `health_function_match_state` / `cosmetic_claim_match_state: false` only with `searched_no_eligible_match` and a traceable complete-search source; otherwise retain `unknown`.
3. Review marker suitability dimensions in `standardized_extract_specification.xlsx`: route-specific efficacy and safety, QC, analytical, identity, and safety-control need. Overall rank does not select the primary efficacy marker. Require target-plant presence evidence, a traceable reference-standard source, and comparable multi-batch CV before crediting those dimensions.
   Keep `base_commercial_feasibility`, `health_food_function_market_fit`, and `cosmetic_commercial_potential` separate. A candidate with no matching health-food function may still have cosmetic commercial potential and must be considered in a separate cosmetic ordering.
4. Run `qmarker economics --project <path>`. Preserve value source category, date, currency, and region. Accept only `decision_grade`, `pre_feasibility_estimate`, or `information_insufficient`.
5. Stop the cost conclusion if mass balance or marker attainability fails. Do not output precise unit cost when critical inputs are missing.

### 6. Finalize

After evidence imports and Top-N validation, run `qmarker report --project <path>` or `qmarker all --project <path>`. Review candidate sources and ranking, evidence audit, every compound `validation.json`, route gates, marker suitability, mass/cost checks, and the independent project-level fields in `final_judgement.json`.

A task is complete only when the package validator confirms the exact fixed function names, no out-of-scope rows, evidence-count consistency, traceable key sources, valid direct roles for every `true`, complete negative logs for every `false`, zero scores for every `unknown`, and the current imported validation version. Any task completed under an older validation version must return to `needs_review`.

Interactive HTML and SVG are review aids and never evidence. The interactive HTML is a human-facing report assembled from structured evidence, not a developer console, field dump, or Markdown viewer. Do not display raw Markdown, internal `snake_case` field names, serialized dictionaries, or untranslated enum values.

The HTML must provide, at minimum:

- a human-readable project conclusion, live-Web status, research cut-off date, research coverage, and explicit evidence boundaries;
- a prominent compound×24-function research-potential heatmap before candidate details, using the five Chinese potential levels rather than true/false/unknown;
- candidate search and selection with research-potential score, best functions, highest evidence level, consistency, and the new research recommendation;
- candidate detail pages whose default tab is research potential;
- every function cell must expose evidence counts, highest level, compound/extract/mechanism boundaries, positive/null/negative/contradictory counts, rationale, next experiment, uncertainties, and sources;
- expandable study cards containing design, material, exposure, comparator, endpoint, result, statistical information, supported conclusion, appraisal, limitations, applicability, and an inline source;
- separate detailed views for content, commercial evidence, risk register, and independent judgement;
- three visibly independent rankings for research potential, Q-marker suitability, and product-development readiness;
- route-gate states with evidence sources, full marker-suitability details, economics scenarios, mass balance, parameter provenance, and sensitivity information;
- when economics inputs are incomplete, business-language gap groups such as raw material/specification, extraction recovery, production capacity, labor, solvent, utilities, and testing/packaging/environmental costs. Never expose internal parameter keys to readers.

Information absent from the evidence ledger must remain visibly marked as missing. Use progressive disclosure: show decision-relevant summaries first and let the reader expand study-level detail. Never turn missing values into conclusions or hide material limitations.

## Core commands

```bash
qmarker project create --path <path> --name "project name"
qmarker project list
qmarker project status --project <path>
qmarker project validate --project <path>
qmarker project freeze --project <path>
qmarker project archive --project <path>
qmarker project clone --project <path> --target <new-path>
qmarker project reuse-source --project <target> --from-project <source> --source-record-id <id> --plant-review "<review>" --plant-part-review "<review>" --extraction-review "<review>" --evidence-object-review "<review>" --function-review "<review>" --directness-review "<review>" --cutoff-review "<review>"
qmarker project resume --project <path>
qmarker inspect --project <path>
qmarker web-check --project <path>
qmarker discovery-plan --project <path>
qmarker import-discovery --project <path> --file <file>
qmarker discover --project <path>
qmarker research-plan --project <path> --compound "compound"
qmarker import-research --project <path> --kind study_evidence --file <file>
qmarker import-research --project <path> --kind search_bundle --file <bundle.json>
qmarker evidence --project <path>
qmarker score --project <path>
qmarker next-task --project <path>
qmarker research --project <path> --top-n 5
qmarker resume --project <path>
qmarker route --project <path>
qmarker economics --project <path>
qmarker report --project <path>
qmarker all --project <path>
```

## Non-negotiable evidence rules

- Accept CSV, XLSX, JSON, JSONL, YAML, and Markdown; reject unsupported raw analytical files with guidance.
- Never treat relative peak area as mass content or raw-plant content as extract content.
- Never treat related-species data as direct target-plant evidence.
- Distinguish `has_related_species_evidence` from `related_species_only_candidate`. Apply related-species caps only to the latter, and clear that state when direct target-plant evidence is added.
- Treat `user_provided` as a research request, not proof of presence. Do not infer reference-standard availability from CAS, PubChem, or InChIKey.
- Calculate batch mean, SD, CV, range, method comparability, and measurement-basis comparability before crediting stability.
- Align primary efficacy markers with the final `target_route` and `target_function_or_claim`.
- Treat docking, network pharmacology, database prediction, patents, and manufacturer claims as limited evidence of their actual type.
- Do not invent literature, content, regulation, company, patent, price, demand, safety, or market data.
- Keep demo records explicitly synthetic and never reuse them as real evidence.
- Preserve current user files and source provenance. Manual expert input may adjust a score but must not replace automated evidence scores.
- Use openpyxl-generated core XLSX; Node and interactive HTML are not core workflow dependencies.

## Installation

Install with `python -m pip install -e ".[test]"`, link this folder into the Codex skills directory, and refresh Skill discovery. Read `README.md` for the project schema, synthetic demo, output list, and truthful v1 limitations.
