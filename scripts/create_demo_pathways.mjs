import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";

const outputPath = process.argv[2];
if (!outputPath) throw new Error("output path required");
const moduleRoot = process.env.QMARKER_NODE_MODULES;
if (!moduleRoot) throw new Error("QMARKER_NODE_MODULES is required");
const requireFromRuntime = createRequire(path.join(moduleRoot, "qmarker-loader.cjs"));
const { SpreadsheetFile, Workbook } = requireFromRuntime("@oai/artifact-tool");

const workbook = Workbook.create();
const sheet = workbook.worksheets.add("Processed pathways");
sheet.showGridLines = false;
sheet.getRange("A1:F1").values = [["pathway", "normalized_enrichment_score", "adjusted_p_value", "direction", "source_id", "notice"]];
sheet.getRange("A2:F4").values = [
  ["Synthetic oxidative response", 1.8, 0.02, "up", "DEMO-TRANSCRIPT-001", "Synthetic processed result; no raw reads"],
  ["Synthetic barrier response", 1.3, 0.04, "up", "DEMO-TRANSCRIPT-002", "Synthetic processed result; no raw reads"],
  ["Synthetic lipid pathway", -1.1, 0.08, "down", "DEMO-TRANSCRIPT-003", "Synthetic processed result; no raw reads"],
];
sheet.getRange("A1:F1").format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF" }, wrapText: true };
sheet.getRange("A2:F4").format = { borders: { style: "continuous", color: "#D6DEE8" }, wrapText: true };
[28, 26, 20, 14, 24, 42].forEach((width, index) => {
  sheet.getRangeByIndexes(0, index, 4, 1).format.columnWidth = width;
});
sheet.getRange("C2:C4").format.numberFormat = "0.000";
sheet.tables.add("A1:F4", true, "ProcessedPathwaysTable");
sheet.freezePanes.freezeRows(1);
const inspect = await workbook.inspect({ kind: "table", range: "Processed pathways!A1:F4", include: "values,formulas", tableMaxRows: 6, tableMaxCols: 8 });
if (!inspect.ndjson) throw new Error("demo workbook inspection failed");
const preview = await workbook.render({ sheetName: "Processed pathways", range: "A1:F4", scale: 1, format: "png" });
if (new Uint8Array(await preview.arrayBuffer()).length < 100) throw new Error("demo workbook render failed");
await fs.mkdir(path.dirname(outputPath), { recursive: true });
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(outputPath);
process.exit(0);

