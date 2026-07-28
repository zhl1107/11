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
    "official_standard_reported",
    "pharmacopoeia_reported",
    "related_species_inferred",
}
IDENTIFIER_FIELDS = ("inchikey", "cas", "pubchem_cid")
TARGET_PRESENCE_SOURCE_TYPES = {
    "experiment_detected",
    "literature_reported",
    "official_standard_reported",
    "pharmacopoeia_reported",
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


def _identifier(value: Any, field: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    if not text:
        return ""
    if field == "inchikey":
        return re.sub(r"\s+", "", text).upper()
    if field == "cas":
        return re.sub(r"[^0-9]", "", text)
    if field == "pubchem_cid":
        match = re.search(r"\d+", text)
        return match.group(0) if match else text.casefold()
    return text.casefold()


def _source_priority(source_type: str) -> int:
    return {
        "experiment_detected": 6,
        "official_standard_reported": 5,
        "pharmacopoeia_reported": 5,
        "literature_reported": 4,
        "database_reported": 3,
        "user_provided": 2,
        "related_species_inferred": 1,
    }.get(source_type, 0)


def _normalized_record(record: dict[str, Any]) -> dict[str, Any] | None:
    original_name = str(record.get("compound_name") or record.get("name") or "").strip()
    if not original_name:
        return None
    canonical_name = str(record.get("canonical_name") or original_name).strip()
    source_type = str(record.get("source_type") or "user_provided").strip()
    if source_type not in SOURCE_TYPES:
        source_type = "user_provided"
    related = source_type == "related_species_inferred" or as_bool(record.get("is_related_species"))
    aliases = split_aliases(record.get("alias"))
    names = {name_key(original_name), name_key(canonical_name), *[name_key(alias) for alias in aliases]}
    names.discard("")
    identifiers = {field: _identifier(record.get(field), field) for field in IDENTIFIER_FIELDS}
    return {
        "raw": record,
        "original_name": original_name,
        "canonical_name": canonical_name,
        "aliases": aliases,
        "names": names,
        "identifiers": identifiers,
        "source_type": source_type,
        "related": related,
    }


def _record_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    record = item["raw"]
    return (
        0 if item["identifiers"]["inchikey"] else 1,
        item["identifiers"]["inchikey"],
        0 if item["identifiers"]["cas"] else 1,
        item["identifiers"]["cas"],
        0 if item["identifiers"]["pubchem_cid"] else 1,
        item["identifiers"]["pubchem_cid"],
        sorted(item["names"])[0] if item["names"] else "",
        -_source_priority(item["source_type"]),
        str(record.get("source_id") or record.get("doi") or record.get("source_url") or ""),
    )


def _group_values(items: list[dict[str, Any]], members: set[int], field: str) -> set[str]:
    return {items[index]["identifiers"][field] for index in members if items[index]["identifiers"][field]}


def _conflicting_identifiers(items: list[dict[str, Any]], left: set[int], right: set[int]) -> list[str]:
    conflicts = []
    for field in IDENTIFIER_FIELDS:
        left_values = _group_values(items, left, field)
        right_values = _group_values(items, right, field)
        if left_values and right_values and left_values.isdisjoint(right_values):
            conflicts.append(field)
    return conflicts


def _groups_match(items: list[dict[str, Any]], left: set[int], right: set[int]) -> bool:
    for field in IDENTIFIER_FIELDS:
        if _group_values(items, left, field) & _group_values(items, right, field):
            return True
    left_names = {value for index in left for value in items[index]["names"]}
    right_names = {value for index in right for value in items[index]["names"]}
    return bool(left_names & right_names)


def _source_record(item: dict[str, Any]) -> dict[str, Any]:
    record = item["raw"]
    related = item["related"]
    direct = as_bool(record.get("is_direct_evidence")) and not related
    return {
        "project_id": record.get("project_id"),
        "search_run_id": record.get("search_run_id"),
        "result_id": record.get("result_id"),
        "source_record_id": record.get("source_record_id"),
        "source_type": item["source_type"],
        "source_title": record.get("source_title") or record.get("citation"),
        "source_id": record.get("source_id") or record.get("source_ref"),
        "doi": record.get("doi"),
        "source_url": record.get("source_url") or record.get("url"),
        "target_plant": record.get("target_plant") or record.get("plant_species"),
        "plant_part": record.get("plant_part"),
        "extraction_method": record.get("extraction_method"),
        "is_direct_evidence": direct,
        "is_related_species": related,
        "identity_confidence": record.get("identity_confidence") or "not_assessed",
        "needs_review": as_bool(record.get("needs_review")),
    }


def _choose_canonical(items: list[dict[str, Any]], members: set[int]) -> str:
    candidates = []
    for index in members:
        item = items[index]
        candidates.append(
            (
                -len(item["aliases"]),
                -_source_priority(item["source_type"]),
                len(item["canonical_name"]),
                item["canonical_name"].casefold(),
                item["canonical_name"],
            )
        )
    return min(candidates)[-1]


def merge_candidates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge candidates deterministically without collapsing identifier conflicts.

    Identifier matches are considered in the order InChIKey, CAS, PubChem CID, then
    normalized names/aliases. Any non-empty identifier conflict blocks the merge and
    marks both resulting candidate groups for review.
    """

    items = sorted(
        [item for record in records if (item := _normalized_record(record)) is not None],
        key=_record_sort_key,
    )
    groups: list[set[int]] = [{index} for index in range(len(items))]
    conflict_indices: dict[int, set[str]] = {index: set() for index in range(len(items))}

    changed = True
    while changed:
        changed = False
        for left_index in range(len(groups)):
            if not groups[left_index]:
                continue
            for right_index in range(left_index + 1, len(groups)):
                if not groups[right_index] or not _groups_match(items, groups[left_index], groups[right_index]):
                    continue
                conflicts = _conflicting_identifiers(items, groups[left_index], groups[right_index])
                if conflicts:
                    for index in groups[left_index] | groups[right_index]:
                        conflict_indices[index].update(conflicts)
                    continue
                groups[left_index].update(groups[right_index])
                groups[right_index].clear()
                changed = True

    merged: list[dict[str, Any]] = []
    for members in (group for group in groups if group):
        canonical_name = _choose_canonical(items, members)
        source_records: list[dict[str, Any]] = []
        source_types: list[str] = []
        source_refs: list[str] = []
        aliases: set[str] = set()
        observations: set[str] = set()
        field_values: dict[str, Any] = {}
        related_present = False
        target_presence = False
        explicit_nonrelated_review = False
        ambiguous_name = False

        for index in sorted(members):
            item = items[index]
            record = item["raw"]
            aliases.update({item["original_name"], item["canonical_name"], *item["aliases"]})
            related_present = related_present or item["related"]
            source_type = item["source_type"]
            if source_type not in source_types:
                source_types.append(source_type)
            source_ref = record.get("source_id") or record.get("source_ref") or record.get("source_url")
            if source_ref and str(source_ref) not in source_refs:
                source_refs.append(str(source_ref))
            source_record = _source_record(item)
            fingerprint = tuple(
                str(source_record.get(field) or "")
                for field in ("source_type", "source_title", "source_id", "doi", "source_url")
            )
            if fingerprint not in {
                tuple(str(existing.get(field) or "") for field in ("source_type", "source_title", "source_id", "doi", "source_url"))
                for existing in source_records
            }:
                source_records.append(source_record)
            if (
                not item["related"]
                and source_type in TARGET_PRESENCE_SOURCE_TYPES
                and (source_type == "experiment_detected" or source_record["is_direct_evidence"])
            ):
                target_presence = True
            explicit_nonrelated_review = explicit_nonrelated_review or (
                not item["related"] and as_bool(record.get("needs_review"))
            )
            ambiguous_name = ambiguous_name or bool(
                re.search(r"unknown|未知|unidentified", item["original_name"], re.I)
            )
            for field in (
                "inchikey",
                "cas",
                "pubchem_cid",
                "formula",
                "molecular_weight",
                "chemical_class",
                "reference_standard_available",
                "reference_standard_supplier",
                "reference_standard_grade",
                "reference_standard_source",
            ):
                incoming = record.get(field)
                if incoming not in (None, ""):
                    current = field_values.get(field)
                    if current in (None, ""):
                        field_values[field] = incoming
                    elif str(current).strip().casefold() != str(incoming).strip().casefold():
                        observations.add(f"conflicting_{field}")
            for field in conflict_indices[index]:
                observations.add(f"conflicting_{field}")

        related_only = related_present and not target_presence
        if related_only:
            observations.add("related_species_only_candidate")
        needs_review = bool(observations) or explicit_nonrelated_review or ambiguous_name or related_only
        aliases.discard(canonical_name)
        source_records.sort(
            key=lambda row: (
                -_source_priority(str(row.get("source_type") or "")),
                str(row.get("source_id") or row.get("doi") or row.get("source_url") or ""),
            )
        )
        source_types.sort(key=lambda value: (-_source_priority(value), value))
        chemical_identifier_available = any(field_values.get(field) not in (None, "") for field in IDENTIFIER_FIELDS)
        standard_source = field_values.get("reference_standard_source")
        reference_standard_available = as_bool(field_values.get("reference_standard_available")) and bool(standard_source)
        merged.append(
            {
                "canonical_name": canonical_name,
                "aliases": sorted(aliases, key=str.casefold),
                "source_types": source_types,
                "source_refs": sorted(source_refs),
                "inchikey": field_values.get("inchikey"),
                "cas": field_values.get("cas"),
                "pubchem_cid": field_values.get("pubchem_cid"),
                "formula": field_values.get("formula"),
                "molecular_weight": field_values.get("molecular_weight"),
                "chemical_class": field_values.get("chemical_class"),
                "chemical_identifier_available": chemical_identifier_available,
                "reference_standard_available": reference_standard_available,
                "reference_standard_supplier": field_values.get("reference_standard_supplier"),
                "reference_standard_grade": field_values.get("reference_standard_grade"),
                "reference_standard_source": standard_source,
                "has_related_species_evidence": related_present,
                "related_species_only_candidate": related_only,
                # Backward-compatible field: now means related-species-only, not merely any related evidence.
                "related_species_candidate": related_only,
                "needs_review": needs_review,
                "observations": sorted(observations),
                "source_records": source_records,
            }
        )
    return sorted(
        merged,
        key=lambda row: (
            row["canonical_name"].casefold(),
            str(row.get("inchikey") or ""),
            str(row.get("cas") or ""),
            str(row.get("pubchem_cid") or ""),
        ),
    )
