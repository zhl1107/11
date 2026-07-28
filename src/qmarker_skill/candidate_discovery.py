from __future__ import annotations

from pathlib import Path
from typing import Any

from .compound_normalization import merge_candidates
from .input_parser import load_aliases, load_project, map_columns, record_list
from .utils import dump_json, write_csv, write_text


CANDIDATE_FIELDS = [
    "project_id",
    "canonical_name",
    "aliases",
    "inchikey",
    "cas",
    "pubchem_cid",
    "formula",
    "molecular_weight",
    "chemical_class",
    "source_types",
    "source_refs",
    "chemical_identifier_available",
    "reference_standard_available",
    "reference_standard_supplier",
    "reference_standard_grade",
    "reference_standard_source",
    "has_related_species_evidence",
    "related_species_only_candidate",
    "related_species_candidate",
    "needs_review",
    "observations",
    "source_records",
]

SOURCE_LEDGER_FIELDS = [
    "project_id",
    "search_run_id",
    "result_id",
    "source_record_id",
    "canonical_name",
    "source_type",
    "source_title",
    "source_id",
    "doi",
    "source_url",
    "target_plant",
    "plant_part",
    "extraction_method",
    "is_direct_evidence",
    "is_related_species",
    "identity_confidence",
    "needs_review",
]


def _records(context: dict[str, Any], key: str, default_source: str, aliases: dict[str, list[str]]) -> list[dict[str, Any]]:
    rows = map_columns(record_list(context["inputs"].get(key)), aliases)
    for row in rows:
        row.setdefault("source_type", default_source)
    return rows


def discover_candidates(project: str | Path) -> list[dict[str, Any]]:
    context = load_project(project)
    project_path: Path = context["path"]
    aliases = load_aliases(project_path)
    records: list[dict[str, Any]] = []
    records.extend(_records(context, "compounds", "user_provided", aliases))
    records.extend(_records(context, "omics_results", "experiment_detected", aliases))
    records.extend(_records(context, "literature_candidates", "literature_reported", aliases))
    records.extend(_records(context, "database_candidates", "database_reported", aliases))
    records.extend(_records(context, "related_species_candidates", "related_species_inferred", aliases))
    records.extend(_records(context, "discovery_candidates", "literature_reported", aliases))
    candidates = merge_candidates(records)
    project_id = context["manifest"].get("project_id")
    for candidate in candidates:
        candidate["project_id"] = project_id
    outputs = project_path / "outputs"
    write_csv(outputs / "candidate_pool.csv", candidates, CANDIDATE_FIELDS)
    dump_json(outputs / "candidate_pool.json", candidates)
    source_ledger = [
        {
            "project_id": project_id,
            "canonical_name": candidate["canonical_name"],
            **source,
        }
        for candidate in candidates
        for source in candidate.get("source_records", [])
    ]
    write_csv(outputs / "candidate_sources.csv", source_ledger, SOURCE_LEDGER_FIELDS)

    plant = context["manifest"].get("plant") or {}
    plan = [
        "# 候选成分检索计划",
        "",
        f"- 植物：{plant.get('name') or '未提供'}",
        f"- 部位：{plant.get('part') or '未提供'}",
        f"- 提取方式：{plant.get('extraction_method') or '未提供'}",
        f"- 当前去重候选数：{len(candidates)}",
        "",
        "## 后续检索顺序",
        "",
        "1. 当前项目实测或用户明确提供的成分。",
        "2. 同植物、同部位、相近提取工艺的原始研究。",
        "3. 权威化学成分数据库及已报道质量标志物。",
        "4. 同植物其他部位；明确标记矩阵差异。",
        "5. 必要时检索近缘植物；仅作为待验证候选。",
        "",
        "任何新增成分都需保存可核查来源；未检索到不等于不存在。",
    ]
    if not candidates:
        plan.extend(["", "> 当前只有植物信息，候选池为空；请由 Codex 完成来源检索后写入项目输入再运行 discover。"])
    write_text(outputs / "candidate_search_plan.md", "\n".join(plan))
    return candidates


def load_candidates(project: str | Path) -> list[dict[str, Any]]:
    path = Path(project).resolve() / "outputs" / "candidate_pool.json"
    if not path.exists():
        return discover_candidates(project)
    import json

    return json.loads(path.read_text(encoding="utf-8"))
