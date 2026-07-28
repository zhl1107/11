from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .utils import QMarkerError, load_json, load_yaml, read_jsonl, resolve_config, write_text


SUPPORTED_SUFFIXES = {".csv", ".xlsx", ".json", ".jsonl", ".yaml", ".yml", ".md", ".markdown"}
RAW_SUFFIXES = {".fastq", ".fq", ".fastq.gz", ".fq.gz", ".mzml", ".mzxml", ".raw", ".wiff", ".d"}


def _compound_suffix(path: Path) -> str:
    name = path.name.lower()
    for suffix in sorted(RAW_SUFFIXES, key=len, reverse=True):
        if name.endswith(suffix):
            return suffix
    return path.suffix.lower()


def load_markdown(path: Path) -> Any:
    text = path.read_text(encoding="utf-8-sig")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            import yaml

            return yaml.safe_load(parts[1]) or {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    table_lines = [line for line in lines if line.startswith("|") and line.endswith("|")]
    if len(table_lines) >= 2:
        headers = [cell.strip() for cell in table_lines[0].strip("|").split("|")]
        rows: list[dict[str, str]] = []
        for line in table_lines[2:]:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) == len(headers):
                rows.append(dict(zip(headers, cells)))
        return rows
    pairs: dict[str, str] = {}
    for line in lines:
        match = re.match(r"^(?:[-*]\s*)?([^:：]+)[:：]\s*(.+)$", line)
        if match:
            pairs[match.group(1).strip()] = match.group(2).strip()
    return pairs or {"markdown_text": text}


def load_xlsx(path: Path) -> dict[str, list[dict[str, Any]]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    result: dict[str, list[dict[str, Any]]] = {}
    try:
        for sheet in workbook.worksheets:
            values = list(sheet.iter_rows(values_only=True))
            if not values:
                result[sheet.title] = []
                continue
            headers = [str(value).strip() if value is not None else f"column_{idx + 1}" for idx, value in enumerate(values[0])]
            records = []
            for raw_row in values[1:]:
                if not any(value not in (None, "") for value in raw_row):
                    continue
                records.append({headers[idx]: value for idx, value in enumerate(raw_row) if idx < len(headers)})
            result[sheet.title] = records
    finally:
        workbook.close()
    return result


def load_file(path: Path) -> Any:
    suffix = _compound_suffix(path)
    if suffix in RAW_SUFFIXES:
        raise QMarkerError(f"不支持原始数据文件 {path.name}；请提供处理后的结果表。")
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    if path.suffix.lower() == ".xlsx":
        return load_xlsx(path)
    if path.suffix.lower() == ".json":
        return load_json(path)
    if path.suffix.lower() == ".jsonl":
        return read_jsonl(path)
    if path.suffix.lower() in {".yaml", ".yml"}:
        return load_yaml(path)
    if path.suffix.lower() in {".md", ".markdown"}:
        return load_markdown(path)
    raise QMarkerError(f"不支持的文件格式: {path.name}")


def record_list(value: Any, preferred_sheet: str | None = None) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [dict(item) for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        for key in ("records", "items", "compounds", "evidence", "data"):
            if isinstance(value.get(key), list):
                return [dict(item) for item in value[key] if isinstance(item, dict)]
        if preferred_sheet and isinstance(value.get(preferred_sheet), list):
            return [dict(item) for item in value[preferred_sheet] if isinstance(item, dict)]
        for item in value.values():
            if isinstance(item, list):
                return [dict(row) for row in item if isinstance(row, dict)]
        return [dict(value)]
    return []


def load_aliases(project: Path) -> dict[str, list[str]]:
    raw = load_yaml(resolve_config(project, "column_aliases.yaml"))
    return {key: [key, *[str(item) for item in values]] for key, values in raw.items()}


def map_columns(records: list[dict[str, Any]], aliases: dict[str, list[str]]) -> list[dict[str, Any]]:
    lookup = {
        re.sub(r"[\s_\-()（）]+", "", alias).casefold(): canonical
        for canonical, names in aliases.items()
        for alias in names
    }
    mapped: list[dict[str, Any]] = []
    for record in records:
        output: dict[str, Any] = {}
        for key, value in record.items():
            normalized = re.sub(r"[\s_\-()（）]+", "", str(key)).casefold()
            canonical = lookup.get(normalized, str(key).strip())
            if canonical not in output or output[canonical] in (None, ""):
                output[canonical] = value
        mapped.append(output)
    return mapped


def load_project(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    manifest_path = project_path / "project.yaml"
    if not manifest_path.exists():
        raise QMarkerError(f"未找到项目清单: {manifest_path}")
    manifest = load_yaml(manifest_path)
    if not manifest.get("project_id"):
        from .project_management import ensure_project_identity

        manifest = ensure_project_identity(project_path)
    input_data: dict[str, Any] = {}
    for key, relative in (manifest.get("input_files") or {}).items():
        path = (project_path / str(relative)).resolve()
        if project_path not in path.parents and path != project_path:
            raise QMarkerError(f"输入文件必须位于项目目录内: {relative}")
        if not path.exists():
            input_data[key] = {"_missing_file": str(relative)}
            continue
        input_data[key] = load_file(path)
    return {"path": project_path, "manifest": manifest, "inputs": input_data}


def inspect_project(project: str | Path) -> dict[str, Any]:
    context = load_project(project)
    project_path: Path = context["path"]
    aliases = load_aliases(project_path)
    files: list[dict[str, Any]] = []
    blocked: list[str] = []
    for path in sorted((project_path / "inputs").rglob("*")) if (project_path / "inputs").exists() else []:
        if not path.is_file():
            continue
        suffix = _compound_suffix(path)
        if suffix in RAW_SUFFIXES:
            status = "blocked_raw_data"
            blocked.append(path.relative_to(project_path).as_posix())
        elif path.suffix.lower() in SUPPORTED_SUFFIXES:
            status = "supported"
        else:
            status = "ignored_unsupported"
        files.append({"file": path.relative_to(project_path).as_posix(), "status": status})

    mapped_columns: dict[str, list[str]] = {}
    missing_files: list[str] = []
    for key, data in context["inputs"].items():
        if isinstance(data, dict) and "_missing_file" in data:
            missing_files.append(data["_missing_file"])
            continue
        records = map_columns(record_list(data), aliases)
        mapped_columns[key] = sorted({column for row in records for column in row})

    plant = context["manifest"].get("plant") or {}
    missing_plant = [field for field in ("name", "part", "extraction_method") if not plant.get(field)]
    status = "ready_with_warnings" if blocked or missing_files or missing_plant else "ready"
    report = {
        "status": status,
        "plant": plant,
        "files": files,
        "blocked_raw_files": blocked,
        "missing_declared_files": missing_files,
        "missing_plant_fields": missing_plant,
        "mapped_columns": mapped_columns,
        "message": "原始组学/质谱数据需先处理为结果表。" if blocked else "支持的输入已识别。",
    }
    output = project_path / "outputs" / "data_quality_report.md"
    lines = [
        "# 数据质量报告",
        "",
        f"- 状态：`{status}`",
        f"- 植物：{plant.get('name') or '未提供'}",
        f"- 部位：{plant.get('part') or '未提供'}",
        f"- 提取方式：{plant.get('extraction_method') or '未提供'}",
        "",
        "## 文件识别",
        "",
    ]
    lines.extend(f"- `{item['file']}`：{item['status']}" for item in files)
    if not files:
        lines.append("- 未发现输入文件；可从植物信息启动候选检索计划。")
    lines.extend(["", "## 关键警告", ""])
    warnings = []
    if blocked:
        warnings.append("发现原始数据文件，请先提供处理后的结果表（代谢物、差异分析或通路结果）：" + "、".join(blocked))
    if missing_files:
        warnings.append("清单中缺失文件：" + "、".join(missing_files))
    if missing_plant:
        warnings.append("植物基础字段缺失：" + "、".join(missing_plant))
    lines.extend(f"- {item}" for item in warnings or ["未发现阻断性问题。"])
    write_text(output, "\n".join(lines))
    return report
