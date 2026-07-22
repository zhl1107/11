from __future__ import annotations

from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .input_parser import load_aliases, load_project, map_columns, record_list
from .utils import as_float, load_yaml, resolve_config


RELATIVE_UNITS = {"relative_peak_area", "peak_area", "peak_area%", "relative_area", "相对峰面积", "峰面积%"}


def mass_fraction(value: Any, unit: Any) -> tuple[float | None, bool, str]:
    numeric = as_float(value, name="content_value")
    normalized = str(unit or "").strip().lower().replace("μ", "µ").replace(" ", "")
    if normalized in RELATIVE_UNITS or "peak" in normalized or "峰面积" in normalized:
        return None, False, "relative_signal_not_mass_content"
    conversions = {
        "%": 1 / 100,
        "percent": 1 / 100,
        "w/w%": 1 / 100,
        "mg/g": 1 / 1000,
        "g/kg": 1 / 1000,
        "mg/kg": 1 / 1_000_000,
        "µg/g": 1 / 1_000_000,
        "ug/g": 1 / 1_000_000,
        "ppm": 1 / 1_000_000,
        "fraction": 1,
    }
    if normalized not in conversions:
        return None, False, f"unsupported_unit:{unit}"
    fraction = float(numeric) * conversions[normalized]
    if fraction < 0 or fraction > 1:
        return None, False, "mass_fraction_out_of_range"
    return fraction, True, "converted_to_mass_fraction"


def load_content_evidence(project: str | Path) -> list[dict[str, Any]]:
    context = load_project(project)
    project_path: Path = context["path"]
    aliases = load_aliases(project_path)
    levels = load_yaml(resolve_config(project_path, "evidence_levels.yaml"))["content_priority"]
    rows = map_columns(record_list(context["inputs"].get("content_evidence")), aliases)
    normalized: list[dict[str, Any]] = []
    for row in rows:
        name = str(row.get("compound_name") or "").strip()
        if not name or row.get("content_value") in (None, ""):
            continue
        fraction, quantitative, note = mass_fraction(row.get("content_value"), row.get("content_unit"))
        evidence_level = str(row.get("evidence_level") or "same_plant_same_part_other_extraction")
        normalized.append(
            {
                **row,
                "compound_name": name,
                "compound_key": name_key(name),
                "mass_fraction": fraction,
                "quantitative_mass_content": quantitative,
                "conversion_note": note,
                "evidence_level": evidence_level,
                "evidence_priority": int(levels.get(evidence_level, 0)),
            }
        )
    return normalized


def summarize_content(candidates: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        keys = {name_key(candidate["canonical_name"]), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        records = [row for row in evidence if row["compound_key"] in keys]
        quantitative = [row for row in records if row["quantitative_mass_content"]]
        best = max(quantitative, key=lambda row: row["evidence_priority"], default=None)
        result[candidate["canonical_name"]] = {
            "records": records,
            "quantitative_record_count": len(quantitative),
            "relative_signal_record_count": len(records) - len(quantitative),
            "best_mass_fraction": best.get("mass_fraction") if best else None,
            "best_matrix": best.get("matrix") if best else None,
            "best_evidence_level": best.get("evidence_level") if best else None,
        }
    return result

