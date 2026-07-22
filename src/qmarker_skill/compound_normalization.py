from __future__ import annotations

import re
import unicodedata
from typing import Any

from .utils import as_bool


SOURCE_TYPES = {
    "experiment_detected",
    "user_provided",
    "literature_reported",
    "database_reported",
    "related_species_inferred",
}


def name_key(name: Any) -> str:
    text = unicodedata.normalize("NFKC", str(name or "")).strip().casefold()
    text = re.sub(r"\b(compound|peak|成分)\b", "", text)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text)


def split_aliases(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in re.split(r"[;,；，|]", str(value)) if item.strip()]


def merge_candidates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alias_to_key: dict[str, str] = {}
    for record in records:
        canonical = str(record.get("canonical_name") or record.get("compound_name") or record.get("name") or "").strip()
        if not canonical:
            continue
        key = name_key(canonical)
        alias_to_key.setdefault(key, key)
        for alias in split_aliases(record.get("alias")):
            alias_to_key.setdefault(name_key(alias), key)

    merged: dict[str, dict[str, Any]] = {}
    for record in records:
        original_name = str(record.get("compound_name") or record.get("name") or "").strip()
        if not original_name:
            continue
        canonical_name = str(record.get("canonical_name") or original_name).strip()
        key = alias_to_key.get(name_key(original_name), name_key(canonical_name))
        source_type = str(record.get("source_type") or "user_provided").strip()
        if source_type not in SOURCE_TYPES:
            source_type = "user_provided"
        entry = merged.setdefault(
            key,
            {
                "canonical_name": canonical_name,
                "aliases": [],
                "source_types": [],
                "source_refs": [],
                "cas": None,
                "pubchem_cid": None,
                "formula": None,
                "molecular_weight": None,
                "chemical_class": None,
                "needs_review": False,
                "related_species_candidate": False,
                "observations": [],
                "source_records": [],
            },
        )
        if original_name != entry["canonical_name"] and original_name not in entry["aliases"]:
            entry["aliases"].append(original_name)
        for alias in split_aliases(record.get("alias")):
            if alias != entry["canonical_name"] and alias not in entry["aliases"]:
                entry["aliases"].append(alias)
        if source_type not in entry["source_types"]:
            entry["source_types"].append(source_type)
        source_ref = record.get("source_id") or record.get("source_ref") or record.get("source_url")
        if source_ref and str(source_ref) not in entry["source_refs"]:
            entry["source_refs"].append(str(source_ref))
        source_record = {
            "source_type": source_type,
            "source_title": record.get("source_title") or record.get("citation"),
            "source_id": record.get("source_id") or record.get("source_ref"),
            "doi": record.get("doi"),
            "source_url": record.get("source_url") or record.get("url"),
            "target_plant": record.get("target_plant") or record.get("plant_species"),
            "plant_part": record.get("plant_part"),
            "extraction_method": record.get("extraction_method"),
            "is_direct_evidence": as_bool(record.get("is_direct_evidence")),
            "is_related_species": as_bool(record.get("is_related_species")) or source_type == "related_species_inferred",
            "identity_confidence": record.get("identity_confidence") or "not_assessed",
            "needs_review": as_bool(record.get("needs_review")),
        }
        fingerprint = tuple(str(source_record.get(field) or "") for field in ("source_type", "source_title", "source_id", "doi", "source_url"))
        existing = {
            tuple(str(item.get(field) or "") for field in ("source_type", "source_title", "source_id", "doi", "source_url"))
            for item in entry["source_records"]
        }
        if fingerprint not in existing:
            entry["source_records"].append(source_record)
        for field in ("cas", "pubchem_cid", "formula", "molecular_weight", "chemical_class"):
            incoming = record.get(field)
            if incoming not in (None, ""):
                if entry[field] in (None, ""):
                    entry[field] = incoming
                elif str(entry[field]) != str(incoming):
                    entry["needs_review"] = True
                    entry["observations"].append(f"conflicting_{field}")
        ambiguous = as_bool(record.get("needs_review")) or bool(re.search(r"unknown|未知|unidentified", original_name, re.I))
        entry["needs_review"] = entry["needs_review"] or ambiguous
        related = source_type == "related_species_inferred" or as_bool(record.get("is_related_species"))
        entry["related_species_candidate"] = entry["related_species_candidate"] or related
        if related:
            entry["needs_review"] = True
            source_record["is_direct_evidence"] = False
            source_record["needs_review"] = True
    return sorted(merged.values(), key=lambda row: row["canonical_name"].casefold())
