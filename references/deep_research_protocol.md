# Deep research protocol

Apply this protocol whenever the user asks for research, due diligence, a full report, or a real plant project rather than a synthetic software demonstration.

## 1. Freeze the scope

Record the accepted botanical name, synonym, plant part, geography if relevant, starting material, extraction process, target matrix, intended population, route, and research cut-off date. Separate raw bark, powder, aqueous extract, hydroalcoholic extract, essential oil, isolated compound, and finished product. Never pool them silently.

## 2. Run reproducible searches

Search at least the following source groups and preserve each query in `inputs/search_log.csv`:

- PubMed and primary journal sources for chemistry, pharmacology, safety, pharmacokinetics, and human evidence.
- Official pharmacopoeia, standards, regulator, and risk-assessment sources for identity, specifications, permitted claims, and safety.
- Patent databases for process and claim-space examples. Treat patent examples as applicant disclosures, not independent validation.
- Manufacturer and product pages for named commercial comparators. Label every statement as a manufacturer claim unless independently verified.
- Current price or supply sources only when the source, unit, geography, grade, quantity, and date are recorded.

Use explicit species names and synonyms. Search both the whole extract and each Top candidate. Log negative searches and unresolved access barriers. Do not cite a search-result page as the substantive source.

Codex may first write a temporary CSV/JSON/YAML extraction file, then use `qmarker import-research --kind search_log` so the project manifest and deduplication remain deterministic.

## 3. Screen and extract study-level evidence

Create `inputs/study_evidence.csv`. One row must represent one study, official document, patent family, or commercial observation. Capture the fields defined in `references/evidence_appraisal.md`. A narrative summary without study design, matrix, result, limitation, and URL does not qualify as a deep-research record.

Use `qmarker import-research --kind study_evidence` and `--kind commercial_evidence` for Codex writeback. Record `finding_direction` so positive, null, negative, contradictory, and adverse results remain visible.

For human studies, capture randomization, blinding, comparator, sample size, formulation, species authentication, marker standardization, dose, duration, endpoint, effect estimate, uncertainty, attrition, adverse events, and funding when available. For analytical/process studies, capture sample count, origin, matrix, preparation, analytical method, validation, yield/recovery, and the exact boundary of transferability.

## 4. Appraise before synthesizing

Run `qmarker evidence --project <path>`. Resolve errors before scoring. Use `ready`, `usable_with_caution`, and `insufficient` statuses. Evidence level never substitutes for directness: a human trial on another species or an undefined cinnamon mixture may be high-level but indirect for *Cinnamomum cassia* bark extract.

Do not count network pharmacology, docking, patents, or company claims as confirmation of efficacy. Do not infer an isolated compound's clinical effect from a whole-extract trial.

## 5. Synthesize contradictions

Report positive, null, and adverse findings. Explain heterogeneity by species, part, process, dose, duration, population, endpoint, and study quality. State which conclusions survive these differences. When meta-analysis heterogeneity is high, do not present the pooled estimate without the heterogeneity and formulation caveat.

## 6. Apply decision gates

Run scoring only after the evidence audit. Overall score and evidence confidence are separate. Apply the coverage gates in `config/research_depth.yaml`; a sparse project cannot receive `prioritize` merely from manually supplied high sub-scores.

For every final recommendation, state:

- strongest direct evidence;
- weakest assumption;
- likely overinterpretation;
- next decision-changing experiment;
- quantified pause/stop conditions where possible;
- what remains unknown.

## 7. Cite at claim level

Place the main reference immediately after the sentence or table row it supports, using a clickable title or source ID linked to the direct source. A bibliography alone is insufficient. Keep a source registry for audit, but do not make reviewers hunt through it to identify a claim's basis.

## 8. Minimum deep-research deliverables

Produce `search_log.csv`, `study_evidence.csv`, `evidence_coverage.json`, `evidence_coverage.md`, per-compound evidence tables, a contradiction/uncertainty section, and a source-linked final report. If a domain was not researched, label it `not_researched`; if researched but no eligible evidence was found, label it `searched_no_eligible_evidence`.

A compound task is complete only when its package `validation.json` is `pass`; `needs_review` must be repaired and resumed before moving on.
