import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";

const [outputDir, ...workbookPaths] = process.argv.slice(2);
if (!outputDir || workbookPaths.length === 0) throw new Error("usage: render_workbooks.mjs <output-dir> <xlsx...>");
const moduleRoot = process.env.QMARKER_NODE_MODULES;
if (!moduleRoot) throw new Error("QMARKER_NODE_MODULES is required");
const requireFromRuntime = createRequire(path.join(moduleRoot, "qmarker-loader.cjs"));
const { FileBlob, SpreadsheetFile } = requireFromRuntime("@oai/artifact-tool");
await fs.mkdir(outputDir, { recursive: true });

for (const workbookPath of workbookPaths) {
  const blob = await FileBlob.load(workbookPath);
  const workbook = await SpreadsheetFile.importXlsx(blob);
  const errors = await workbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
    options: { useRegex: true, maxResults: 100 },
    summary: "final imported workbook formula error scan",
    maxChars: 3000,
  });
  if (errors.ndjson && /#REF!|#DIV\/0!|#VALUE!|#NAME\?|#N\/A/.test(errors.ndjson)) {
    throw new Error(`formula error in ${workbookPath}: ${errors.ndjson}`);
  }
  const stem = path.basename(workbookPath, path.extname(workbookPath));
  for (const sheet of workbook.worksheets.items) {
    const preview = await workbook.render({ sheetName: sheet.name, autoCrop: "all", scale: 1.5, format: "png" });
    const safeSheet = sheet.name.replace(/[^a-zA-Z0-9_-]+/g, "_");
    const target = path.join(outputDir, `${stem}__${safeSheet}.png`);
    await fs.writeFile(target, new Uint8Array(await preview.arrayBuffer()));
  }
}
process.exit(0);

