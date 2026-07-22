# Evidence appraisal fields and rules

## Required study fields

Use these columns in `inputs/study_evidence.csv`:

| Field | Meaning |
|---|---|
| `study_id` | Stable project identifier. |
| `citation` | Human-readable title or official document name. |
| `year` | Publication or update year. |
| `url` | Direct source URL, DOI, registry, patent, or official document. |
| `domain` | `identity_and_quality`, `content_and_process`, `efficacy`, `safety`, `regulatory`, `commercial`, or `patent`. |
| `compound_name` | Canonical compound, `whole_extract`, or `project_level`. |
| `plant_species` | Reported species; use `not_reported`, not a guessed identity. |
| `plant_part` | Reported part. |
| `matrix` | Raw plant, powder, extract type, essential oil, isolated compound, product, regulation, patent, etc. |
| `evidence_level` | Controlled vocabulary from `config/research_depth.yaml`. |
| `study_design` | Specific design or document type. |
| `population_model` | Human population, animal/cell model, sample set, jurisdiction, market, or patent family. |
| `sample_size` | Number and unit; use `not_applicable` or `not_reported` explicitly. |
| `dose_exposure` | Dose, concentration, extraction ratio, or exposure. |
| `duration` | Study/exposure duration. |
| `comparator` | Comparator or reference standard. |
| `endpoint` | Primary outcome or analytical endpoint. |
| `result` | Direction and magnitude without embellishment. |
| `statistical_result` | Effect estimate, interval, p-value, heterogeneity, or `not_reported`. |
| `supports` | The narrow claim the record can support. |
| `directness` | `direct`, `partially_direct`, or `indirect`. |
| `risk_of_bias` | `low`, `some_concerns`, `high`, or `not_applicable`; explain in `limitation`. |
| `full_text_status` | `full_text`, `abstract_only`, `official_full_text`, or `landing_page_only`. |
| `limitation` | Main reason not to overgeneralize. |
| `applicability` | Exact boundary for use in the project. |
| `accessed` | ISO date. |

Also record these v1 audit fields when available:

| Field | Meaning |
|---|---|
| `source_type` | Peer-reviewed study, official document, registry, patent disclosure, company claim, or database record. |
| `finding_direction` | `positive`, `null`, `negative`, `contradictory`, `adverse`, or `not_classified`. |
| `independent_group` | Stable author/institution/group label used to assess independent repetition. |
| `safety_outcome` | Route-, exposure-, dose-, adverse-event-, irritation-, sensitization-, toxicity-, or margin-specific safety result. |

## Automated quality score

The CLI calculates a transparent appraisal score rather than pretending to perform a full Cochrane, GRADE, or toxicological assessment:

1. Start with the configured evidence-level weight.
2. Multiply by directness: direct 1.00, partially direct 0.72, indirect 0.42.
3. Multiply by access completeness: full/official full text 1.00, abstract only 0.78, landing page only 0.55.
4. Multiply by risk-of-bias factor: low 1.00, some concerns 0.82, high 0.55, not applicable 0.90.
5. Multiply by field completeness. Explicit `not_reported` counts as documented but creates a warning.

This is a triage and audit score, not a validated evidence-grading instrument. The narrative must still explain design-specific bias and inconsistency.

## Directness rules

- Exact species + part + target process/matrix is direct for composition or process transfer.
- Exact species + part but different extraction process is partially direct.
- Another *Cinnamomum* species is indirect even when a paper calls it “cinnamon.”
- Whole-cinnamon clinical evidence is indirect for isolated cinnamaldehyde efficacy.
- Isolated-compound cell/animal evidence is indirect for a complex standardized extract.
- A patent example is process feasibility evidence only; claims are not proof of clinical efficacy, freedom to operate, scale economics, or current legal status.
- A product page demonstrates positioning and claimed specification only; it does not establish market size, demand, efficacy, or independent quality.
