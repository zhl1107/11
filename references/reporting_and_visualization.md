# Reporting and visualization protocol

Apply this protocol whenever packaging a real project or regenerating reports after evidence changes.

## 1. Required report depth

Generate a detailed final report, not only an executive summary. Cover project scope, data-quality boundaries, candidate ranking and sub-scores, evidence-domain coverage, study-by-study research findings, content and matrix distinctions, marker specification, product-route gates, production economics, risk and judgement, next decision-changing experiments, and a source index.

For every study or document used substantively, expose its design, population or model, botanical material and matrix, dose or exposure, comparator, duration, endpoint, main result, statistical information, narrow supported conclusion, evidence role, directness, bias risk, full-text status, limitations, and applicability. Preserve contradictory, null, adverse, and failed-development records.

Put the main reference immediately after the sentence or row it supports. Use a clickable direct URL when supplied. Keep the bibliography for audit, but never require a reviewer to search it to find a claim's basis.

## 2. Required reusable figures

Generate figures from structured project data, not manually edited values:

- candidate weighted ranking;
- six-dimension score profile for the leading or selected candidate;
- evidence counts by required domain;
- comparable absolute mass-fraction content records;
- health-food and cosmetic route gates;
- conservative, baseline, and optimistic cost scenarios.

Keep scores and confidence visually distinct. Exclude relative peak area from mass-content figures and label missing economics instead of drawing false-precision bars. Each figure must have a title, accessible description, units or scale, direct value labels or tooltips, and a nearby table or detailed record for audit.

## 3. Interactive HTML contract

Generate `outputs/interactive_report.html` by default from `qmarker report` and `qmarker all`. Make it a single self-contained UTF-8 file that opens from `file://` without a web server or third-party CDN.

Include:

- persistent section navigation;
- responsive and printable layouts;
- light/dark themes;
- candidate search and recommendation filtering;
- a linked candidate selector for ranking and six-axis profile charts;
- candidate tabs for overview, studies, content, and risk/judgement;
- evidence search plus domain and appraisal-status filters;
- expandable study records with claim-level source links;
- quantitative-content, route-gate, and economics views;
- a complete source registry;
- download of the exact structured JSON embedded in the report.

Use native buttons, inputs, selects, tables, and `details` controls so keyboard navigation works. Escape project strings before inserting them into HTML. Permit only explicit HTTP(S) links in clickable anchors. Never load remote code at report-open time.

## 4. Output and configuration

Read `config/reporting.yaml` or a project override. Treat `detail_level: detailed`, `citation_mode: inline_primary_source`, and enabled self-contained HTML as the default contract. Write reusable SVG figures under `outputs/charts/` and reference them from the Markdown report. The interactive HTML may redraw linked charts from the same embedded data.

Use `qmarker report --project <path> --html` to regenerate only the HTML. Use the full `qmarker report` command after evidence, route, specification, or economics changes so Markdown, DOCX, figures, and HTML remain synchronized.

## 5. Review checks

Before delivery, verify that:

- the HTML contains embedded report data and no required external network assets;
- candidate selection changes both detail and score visualization;
- evidence and source searches work;
- every fact-bearing study result has an adjacent main source;
- relative signals do not appear in quantitative charts;
- missing economics produces an information-gap view;
- static SVG charts and primary reports are non-empty;
- the HTML remains readable at mobile width and in print preview.
