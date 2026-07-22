import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";

const [kind, payloadPath, outputPath] = process.argv.slice(2);
if (!kind || !payloadPath || !outputPath) {
  throw new Error("usage: build_workbooks.mjs <kind> <payload.json> <output.xlsx>");
}
const moduleRoot = process.env.QMARKER_NODE_MODULES;
if (!moduleRoot) throw new Error("QMARKER_NODE_MODULES is required");
const requireFromRuntime = createRequire(path.join(moduleRoot, "qmarker-loader.cjs"));
const { SpreadsheetFile, Workbook } = requireFromRuntime("@oai/artifact-tool");
const payload = JSON.parse(await fs.readFile(payloadPath, "utf8"));

const COLORS = {
  navy: "#17365D",
  teal: "#0F766E",
  pale: "#E8EEF5",
  soft: "#F7F9FC",
  border: "#D6DEE8",
  white: "#FFFFFF",
  ink: "#1F2937",
  blueInput: "#0000FF",
  greenLink: "#008000",
  warning: "#FFF2CC",
};

function colName(index) {
  let n = index + 1;
  let result = "";
  while (n > 0) {
    n -= 1;
    result = String.fromCharCode(65 + (n % 26)) + result;
    n = Math.floor(n / 26);
  }
  return result;
}

function cellValue(value) {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) return value.join("; ");
  if (typeof value === "object") return JSON.stringify(value);
  return value;
}

function baseSheet(workbook, name) {
  const sheet = workbook.worksheets.add(name);
  sheet.showGridLines = false;
  return sheet;
}

function titleBand(sheet, title, subtitle, columns) {
  const end = colName(columns - 1);
  const titleRange = sheet.getRange(`A1:${end}1`);
  titleRange.merge();
  titleRange.values = [[title]];
  titleRange.format = {
    fill: COLORS.navy,
    font: { bold: true, color: COLORS.white, size: 18 },
    rowHeight: 30,
    verticalAlignment: "center",
  };
  const subtitleRange = sheet.getRange(`A2:${end}2`);
  subtitleRange.merge();
  subtitleRange.values = [[subtitle]];
  subtitleRange.format = {
    fill: COLORS.soft,
    font: { color: "#52606D", size: 10 },
    rowHeight: 22,
    verticalAlignment: "center",
  };
}

function writeTable(sheet, startRow, headers, rows, options = {}) {
  const startCol = options.startCol ?? 0;
  const headerRange = sheet.getRangeByIndexes(startRow, startCol, 1, headers.length);
  headerRange.values = [headers];
  headerRange.format = {
    fill: options.headerFill ?? COLORS.teal,
    font: { bold: true, color: COLORS.white, size: 10 },
    wrapText: true,
    verticalAlignment: "center",
    rowHeight: 24,
    borders: { style: "continuous", color: COLORS.border },
  };
  if (rows.length > 0) {
    const values = rows.map((row) => row.map(cellValue));
    const body = sheet.getRangeByIndexes(startRow + 1, startCol, values.length, headers.length);
    body.values = values;
    body.format = {
      font: { color: COLORS.ink, size: 9 },
      wrapText: true,
      verticalAlignment: "center",
      borders: { style: "continuous", color: COLORS.border },
    };
    if (options.tableName) {
      const endCol = colName(startCol + headers.length - 1);
      const startColName = colName(startCol);
      sheet.tables.add(`${startColName}${startRow + 1}:${endCol}${startRow + rows.length + 1}`, true, options.tableName);
    }
  }
  const widths = options.widths ?? headers.map(() => 14);
  widths.forEach((width, idx) => {
    sheet.getRangeByIndexes(startRow, startCol + idx, Math.max(rows.length + 1, 1), 1).format.columnWidth = width;
  });
  sheet.freezePanes.freezeRows(startRow + 1);
}

function buildRanking() {
  const workbook = Workbook.create();
  const headers = [
    "Rank", "Compound", "Plant/extract", "Content/marker", "Scientific", "Commercial",
    "Feasibility", "Safety/regulatory", "Overall", "Confidence", "Recommendation",
    "Missing information", "Needs review", "Related species",
  ];
  const sheet = baseSheet(workbook, "Ranking");
  titleBand(sheet, "QMarker Candidate Ranking", payload.project?.project_name ?? "Evidence-constrained screening", headers.length);
  const rows = payload.ranking.map((r) => [
    r.rank, r.canonical_name, r.plant_and_extract_evidence, r.content_and_marker_value,
    r.scientific_value, r.commercial_potential, r.development_feasibility,
    r.safety_and_regulatory_readiness, r.overall_score, r.evidence_confidence,
    r.recommendation, r.missing_information, r.needs_review, r.related_species_candidate,
  ]);
  writeTable(sheet, 3, headers, rows, {
    tableName: "CandidateRankingTable",
    widths: [7, 22, 13, 13, 11, 11, 11, 15, 10, 11, 21, 32, 12, 13],
  });
  const weights = baseSheet(workbook, "Weights");
  payload.ranking.forEach((_, index) => {
    const row = index + 5;
    sheet.getRange(`I${row}`).formulas = [[`=C${row}*Weights!$B$5+D${row}*Weights!$B$6+E${row}*Weights!$B$7+F${row}*Weights!$B$8+G${row}*Weights!$B$9+H${row}*Weights!$B$10`]];
  });
  if (payload.ranking.length) {
    sheet.getRange(`C5:H${payload.ranking.length + 4}`).format.font = { color: COLORS.blueInput };
    sheet.getRange(`I5:I${payload.ranking.length + 4}`).format = { font: { color: COLORS.greenLink }, numberFormat: "0.000" };
    sheet.getRange(`J5:J${payload.ranking.length + 4}`).format.numberFormat = "0.0%";
    sheet.getRange(`I5:I${payload.ranking.length + 4}`).conditionalFormats.add("colorScale", {
      criteria: [
        { type: "lowestValue", color: "#FECACA" },
        { type: "percentile", value: 50, color: "#FEF3C7" },
        { type: "highestValue", color: "#BBF7D0" },
      ],
    });
  }
  titleBand(weights, "Scoring Weights", "Editable configuration mirrored from scoring.yaml", 3);
  const entries = Object.entries(payload.weights);
  writeTable(weights, 3, ["Dimension", "Weight", "Check"], entries.map(([name, value]) => [name, value, "configured"]), {
    tableName: "ScoringWeightsTable",
    widths: [34, 14, 18],
  });
  if (entries.length) weights.getRange(`B5:B${entries.length + 4}`).format = { font: { color: COLORS.blueInput }, numberFormat: "0.0%" };
  weights.getRange("A12").values = [["Weight sum"]];
  weights.getRange("B12").formulas = [[`=SUM(B5:B${entries.length + 4})`]];
  weights.getRange("B12").format.numberFormat = "0.0%";
  return workbook;
}

function buildSpecification() {
  const workbook = Workbook.create();
  const summary = baseSheet(workbook, "Summary");
  titleBand(summary, "Standardized Extract Specification", payload.product_name ?? "Draft", 5);
  writeTable(summary, 3, ["Field", "Value", "Status"], [
    ["Product", payload.product_name, payload.status],
    ["Target extract yield", payload.target_extract_yield, payload.target_extract_yield == null ? "information_missing" : "configured"],
    ["Marker count", payload.markers?.length ?? 0, "configured"],
  ], { tableName: "SpecificationSummaryTable", widths: [26, 40, 28] });
  summary.getRange("B6").format.numberFormat = "0.0%";
  const markers = baseSheet(workbook, "Markers");
  titleBand(markers, "Marker Combination", "Primary efficacy and supporting quality markers", 7);
  const markerRows = (payload.markers ?? []).map((m) => [m.compound_name, m.role, m.recommended_min_fraction, m.recommended_max_fraction, m.analytical_method, m.selection_basis, "batch_validation_required"]);
  writeTable(markers, 3, ["Compound", "Role", "Min fraction", "Max fraction", "Analytical method", "Selection basis", "Validation"], markerRows, {
    tableName: "MarkerSpecificationTable",
    widths: [22, 25, 14, 14, 24, 28, 24],
  });
  if (markerRows.length) markers.getRange(`C5:D${markerRows.length + 4}`).format.numberFormat = "0.00%";
  const qc = baseSheet(workbook, "Quality Controls");
  titleBand(qc, "Basic Quality Controls", "Limits require project-specific method and regulatory validation", 3);
  writeTable(qc, 3, ["Item", "Proposed status", "Notes"], (payload.basic_quality_controls ?? []).map((item) => [item, "required", "limit_and_method_to_be_defined"]), {
    tableName: "QualityControlsTable",
    widths: [30, 20, 42],
  });
  return workbook;
}

function buildMassBalance() {
  const workbook = Workbook.create();
  const sheet = baseSheet(workbook, "Mass Balance");
  const targetOutput = payload.scenarios?.find((item) => item.scenario === "baseline")?.parameters?.target_output_kg ?? 1000;
  titleBand(sheet, `${targetOutput} kg Standardized Extract Mass Balance`, payload.estimate_status, 15);
  const rows = payload.scenarios.map((s) => [
    s.scenario, s.raw_material_required_kg, s.crude_extract_kg,
    s.after_concentration_drying_kg, s.parameters.target_output_kg,
    s.parameters.crude_extract_yield, s.parameters.concentration_drying_yield,
    s.standardization_step_yield, s.parameters.total_extract_yield,
    s.marker_required_kg, s.marker_recovered_kg, s.attainable_marker_fraction,
    s.parameters.target_marker_content_fraction, s.total_batches,
    s.mass_balance.passes ? "OK" : "FAIL",
  ]);
  writeTable(sheet, 3, ["Scenario", "Raw kg", "Crude extract kg", "After conc/dry kg", "Product kg", "Crude yield", "Conc/dry yield", "Standardization yield", "Total yield", "Marker required kg", "Marker recovered kg", "Attainable marker %", "Target marker %", "Batches", "Check"], rows, {
    tableName: "MassBalanceTable",
    widths: [15, 14, 18, 18, 14, 14, 15, 19, 14, 18, 19, 18, 16, 10, 10],
  });
  if (rows.length) {
    sheet.getRange(`B5:E${rows.length + 4}`).format.numberFormat = "#,##0.00";
    sheet.getRange(`F5:I${rows.length + 4}`).format.numberFormat = "0.0%";
    sheet.getRange(`J5:K${rows.length + 4}`).format.numberFormat = "#,##0.00";
    sheet.getRange(`L5:M${rows.length + 4}`).format.numberFormat = "0.00%";
    sheet.getRange(`N5:N${rows.length + 4}`).format.numberFormat = "0";
    sheet.getRange(`O5:O${rows.length + 4}`).conditionalFormats.add("containsText", { text: "FAIL", format: { fill: "#FECACA", font: { color: "#991B1B", bold: true } } });
  }
  const equipment = baseSheet(workbook, "Equipment");
  titleBand(equipment, "Preliminary Equipment Requirements", "User input or capacity-derived placeholders", 3);
  writeTable(equipment, 3, ["Equipment", "Basis", "Value"], (payload.equipment_requirements ?? []).map((item) => [item.equipment, Object.keys(item).find((key) => key !== "equipment"), Object.values(item).find((_, idx) => Object.keys(item)[idx] !== "equipment")]), {
    tableName: "EquipmentTable", widths: [34, 34, 22],
  });
  return workbook;
}

function buildCostModel() {
  const workbook = Workbook.create();
  const scenarios = baseSheet(workbook, "Scenarios");
  titleBand(scenarios, "Preliminary Production Cost Model", `${payload.currency} | ${payload.estimate_status}`, 14);
  const rows = payload.scenarios.map((s) => [
    s.scenario, s.raw_material_required_kg, s.total_batches, s.labor_hours,
    s.solvent_net_consumption_l, s.electricity_kwh, s.steam_kg,
    s.cost_breakdown.raw_material, s.cost_breakdown.solvent, s.cost_breakdown.water,
    s.cost_breakdown.electricity, s.cost_breakdown.steam, s.cost_breakdown.labor,
    s.total_cost,
  ]);
  writeTable(scenarios, 3, ["Scenario", "Raw kg", "Batches", "Labor hours", "Net solvent L", "Electricity kWh", "Steam kg", "Raw material cost", "Solvent cost", "Water cost", "Electricity cost", "Steam cost", "Labor cost", "Total cost"], rows, {
    tableName: "CostScenarioTable",
    widths: [15, 13, 10, 14, 16, 17, 14, 18, 15, 14, 18, 14, 14, 18],
  });
  payload.scenarios.forEach((s, index) => {
    const row = index + 5;
    const fixedCosts = s.cost_breakdown.testing + s.cost_breakdown.packaging + s.cost_breakdown.environmental;
    scenarios.getRange(`N${row}`).formulas = [[`=SUM(H${row}:M${row})+${fixedCosts}`]];
  });
  if (rows.length) {
    scenarios.getRange(`B5:B${rows.length + 4}`).format.numberFormat = "#,##0.00";
    scenarios.getRange(`C5:C${rows.length + 4}`).format.numberFormat = "0";
    scenarios.getRange(`D5:G${rows.length + 4}`).format.numberFormat = "#,##0.00";
    scenarios.getRange(`H5:N${rows.length + 4}`).format.numberFormat = "#,##0.00;[Red](#,##0.00);-";
  }

  const breakdown = baseSheet(workbook, "Cost Breakdown");
  titleBand(breakdown, "Cost Breakdown and Unit Cost", "Formula-driven totals with visible components", 13);
  const categories = ["raw_material", "solvent", "water", "electricity", "steam", "labor", "testing", "packaging", "environmental"];
  writeTable(breakdown, 3, ["Scenario", ...categories, "Total", "Target kg", "Cost/kg"], payload.scenarios.map((s) => [s.scenario, ...categories.map((c) => s.cost_breakdown[c]), s.total_cost, s.parameters.target_output_kg, s.cost_per_kg]), {
    tableName: "DetailedCostTable",
    widths: [15, ...categories.map(() => 15), 17, 13, 15],
  });
  payload.scenarios.forEach((_, index) => {
    const row = index + 5;
    breakdown.getRange(`K${row}`).formulas = [[`=SUM(B${row}:J${row})`]];
    breakdown.getRange(`M${row}`).formulas = [[`=K${row}/L${row}`]];
  });
  if (payload.scenarios.length) breakdown.getRange(`B5:M${payload.scenarios.length + 4}`).format.numberFormat = "#,##0.00;[Red](#,##0.00);-";

  const sensitivity = baseSheet(workbook, "Sensitivity");
  titleBand(sensitivity, "Key Cost Parameters", "+10% one-at-a-time impact on baseline cost per kg", 3);
  writeTable(sensitivity, 3, ["Parameter", "+10% impact / kg", "Priority"], (payload.key_cost_parameters ?? []).map((item, idx) => [item.parameter, item.plus_10_percent_cost_per_kg_impact, idx + 1]), {
    tableName: "SensitivityTable", widths: [36, 24, 12],
  });
  if ((payload.key_cost_parameters ?? []).length) sensitivity.getRange(`B5:B${payload.key_cost_parameters.length + 4}`).format.numberFormat = "0.00;[Red](0.00);-";
  const checks = baseSheet(workbook, "Checks & Notes");
  titleBand(checks, "Checks and Limitations", "One assertion per row", 6);
  const checkRows = payload.scenarios.map((s) => [
    `${s.scenario} mass balance`, s.mass_balance.extract_yield_check_kg, s.parameters.target_output_kg,
    s.mass_balance.extract_yield_check_kg - s.parameters.target_output_kg, 0.000001, s.mass_balance.passes ? "OK" : "FAIL",
  ]);
  writeTable(checks, 3, ["Assertion", "Actual", "Expected", "Difference", "Tolerance", "Status"], checkRows, {
    tableName: "ModelChecksTable", widths: [32, 18, 18, 18, 16, 12],
  });
  if (checkRows.length) checks.getRange(`B5:E${checkRows.length + 4}`).format.numberFormat = "0.000000";
  if (checkRows.length) checks.getRange(`F5:F${checkRows.length + 4}`).conditionalFormats.add("containsText", { text: "FAIL", format: { fill: "#FECACA", font: { color: "#991B1B", bold: true } } });
  let noteRow = 10;
  for (const note of payload.limitations ?? []) {
    checks.getRange(`A${noteRow}:F${noteRow}`).merge();
    checks.getRange(`A${noteRow}`).values = [[note]];
    checks.getRange(`A${noteRow}:F${noteRow}`).format = { fill: COLORS.warning, wrapText: true, font: { color: COLORS.ink } };
    noteRow += 1;
  }
  return workbook;
}

let workbook;
if (kind === "ranking") workbook = buildRanking();
else if (kind === "specification") workbook = buildSpecification();
else if (kind === "mass_balance") workbook = buildMassBalance();
else if (kind === "cost_model") workbook = buildCostModel();
else throw new Error(`unknown workbook kind: ${kind}`);

const sheets = workbook.worksheets.items;
const inspection = await workbook.inspect({ kind: "sheet", include: "id,name", maxChars: 2000 });
if (!inspection.ndjson) throw new Error("workbook inspection returned no data");
const errors = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "qmarker final formula error scan",
  maxChars: 3000,
});
if (errors.ndjson && /#REF!|#DIV\/0!|#VALUE!|#NAME\?|#N\/A/.test(errors.ndjson)) {
  throw new Error(`formula error scan failed: ${errors.ndjson.slice(0, 1000)}`);
}
if (process.env.QMARKER_XLSX_QA === "1") {
  for (const sheet of sheets) {
    const preview = await workbook.render({ sheetName: sheet.name, autoCrop: "all", scale: 1, format: "png" });
    const bytes = new Uint8Array(await preview.arrayBuffer());
    if (bytes.length < 100) throw new Error(`render failed for ${sheet.name}`);
  }
}
await fs.mkdir(path.dirname(outputPath), { recursive: true });
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);
process.exit(0);
