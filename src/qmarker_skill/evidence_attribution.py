from __future__ import annotations

from typing import Any, Iterable

from .compound_normalization import name_key


EVIDENCE_ATTRIBUTION_ROLES = {
    "compound_direct_evidence",
    "compound_specific_secondary_evidence",
    "extract_background_evidence",
    "class_level_background_evidence",
    "mechanism_only_evidence",
}

_CANONICAL_KEYS = {
    "heptamethoxyflavone": "heptamethoxyflavone",
    "3567834heptamethoxyflavone": "heptamethoxyflavone",
    "hmf": "heptamethoxyflavone",
    "5demethylnobiletin": "5demethylnobiletin",
    "5hydroxy67834pentamethoxyflavone": "5demethylnobiletin",
    "5dn": "5demethylnobiletin",
}

_MECHANISM_LEVELS = {
    "biochemical",
    "network_pharmacology",
    "molecular_docking",
    "database_prediction",
}
_SECONDARY_LEVELS = {"systematic_review", "meta_analysis"}
_EXTRACT_NAMES = {"wholeextract", "projectlevel", "chenpiextract", "citrusextract"}


def canonical_compound_key(value: Any) -> str:
    key = name_key(value)
    return _CANONICAL_KEYS.get(key, key)


def compound_keys(name: Any, aliases: Iterable[Any] = ()) -> set[str]:
    keys = {canonical_compound_key(name)}
    keys.update(canonical_compound_key(alias) for alias in aliases)
    keys.discard("")
    return keys


def compound_equivalent(left: Any, right: Any) -> bool:
    left_key = canonical_compound_key(left)
    right_key = canonical_compound_key(right)
    return bool(left_key and left_key == right_key)


def _level(row: dict[str, Any]) -> str:
    return str(row.get("evidence_level") or row.get("evidence_type") or "").strip().lower()


def _role(row: dict[str, Any]) -> str:
    return str(row.get("function_evidence_role") or "").strip().lower()


def _object_type(row: dict[str, Any]) -> str:
    value = str(row.get("evidence_object_type") or "").strip().lower()
    if value in {"isolated_compound", "single_compound", "monomer"}:
        return "compound"
    if value in {
        "plant_extract",
        "standardized_extract",
        "whole_extract",
        "fraction",
        "essential_oil",
        "mixture",
        "formula",
    }:
        return "extract"
    if value in {"chemical_class", "compound_class", "flavonoids", "polymethoxyflavones"}:
        return "class"
    key = canonical_compound_key(row.get("compound_name"))
    if key in _EXTRACT_NAMES:
        return "extract"
    matrix = str(row.get("matrix") or "").lower()
    if any(
        token in matrix
        for token in (
            "extract",
            "fraction",
            "flavonoid-rich",
            "essential oil",
            "mixture",
            "decoction",
            "powder",
            "提取物",
            "组分",
            "挥发油",
            "复方",
        )
    ):
        return "extract"
    return value or "unknown"


def _is_review(row: dict[str, Any]) -> bool:
    design = str(row.get("study_design") or "").strip().lower()
    source_type = str(row.get("source_type") or "").strip().lower()
    title = " ".join(
        str(row.get(field) or "").lower() for field in ("citation", "title_zh")
    )
    review_source_types = {
        "systematic_review",
        "meta_analysis",
        "narrative_review",
        "review_article",
    }
    review_phrases = (
        "systematic review",
        "meta-analysis",
        "meta analysis",
        "narrative review",
        "scoping review",
        "综述",
        "荟萃分析",
    )
    return (
        _level(row) in _SECONDARY_LEVELS
        or source_type in review_source_types
        or any(phrase in design or phrase in title for phrase in review_phrases)
    )


def _review_relationship(row: dict[str, Any]) -> str:
    explicit = str(
        row.get("review_relationship")
        or row.get("review_evidence_type")
        or row.get("secondary_evidence_role")
        or ""
    ).strip().lower()
    if explicit:
        return explicit
    if _object_type(row) == "extract":
        return "review_of_extract_or_chemical_class"
    return "systematic_review_of_compound" if _level(row) in _SECONDARY_LEVELS else "narrative_review_of_compound"


def _has_compound_exposure(row: dict[str, Any]) -> bool:
    dose = str(
        row.get("dose_exposure")
        or row.get("dose_or_concentration")
        or row.get("concentration")
        or ""
    ).strip()
    return bool(dose and dose.lower() not in {"not_reported", "not_applicable", "未报告", "不适用"})


def _has_endpoint(row: dict[str, Any]) -> bool:
    return bool(
        str(
            row.get("function_endpoint")
            or row.get("endpoint")
            or row.get("primary_endpoint")
            or ""
        ).strip()
    )


def classify_evidence_attribution(
    row: dict[str, Any],
    *,
    target_compound: Any,
    aliases: Iterable[Any] = (),
) -> tuple[str, str]:
    """Return the corrected evidence role and a concise audit reason."""

    target_keys = compound_keys(target_compound, aliases)
    row_key = canonical_compound_key(row.get("compound_name"))
    level = _level(row)
    role = _role(row)
    object_type = _object_type(row)
    exact_compound = bool(row_key and row_key in target_keys) or bool(
        not target_keys
        and object_type == "compound"
        and role == "compound_direct_function_evidence"
    )

    if object_type == "extract":
        return (
            "extract_background_evidence",
            "研究材料为提取物、组分或混合物，未证明效应可归属于目标单体",
        )
    if object_type == "class" or (row_key and not exact_compound):
        return (
            "class_level_background_evidence",
            "研究对象为化学类别、其他成分或非目标单体，只能作为类别背景",
        )
    if level in _MECHANISM_LEVELS or role in {
        "mechanism_support_only",
        "supporting_mechanism",
        "mechanism_only",
        "auxiliary_mechanism",
    }:
        return (
            "mechanism_only_evidence",
            "记录仅提供机制、计算或生化层面的研究线索",
        )
    if _is_review(row):
        relationship = _review_relationship(row)
        if exact_compound and relationship in {
            "systematic_review_of_compound",
            "narrative_review_of_compound",
        }:
            return (
                "compound_specific_secondary_evidence",
                "二次研究明确以目标单体为研究对象，但不作为单体原始实验计数",
            )
        return (
            "class_level_background_evidence",
            "综述仅提及目标成分，或综述对象是提取物/化学类别",
        )
    if (
        exact_compound
        and object_type in {"compound", "unknown"}
        and role == "compound_direct_function_evidence"
        and str(row.get("directness") or "").strip().lower() == "direct"
        and _has_compound_exposure(row)
        and _has_endpoint(row)
    ):
        return (
            "compound_direct_evidence",
            "研究实际使用目标单体，报告了剂量或浓度及可归属的功能终点",
        )
    if exact_compound:
        missing = []
        if not _has_compound_exposure(row):
            missing.append("单体剂量或浓度")
        if not _has_endpoint(row):
            missing.append("功能终点")
        if role != "compound_direct_function_evidence":
            missing.append("直接功能证据角色")
        reason = "目标单体相关记录不满足直接实验归因条件"
        if missing:
            reason += "，缺少" + "、".join(missing)
        return "compound_specific_secondary_evidence", reason
    return (
        "class_level_background_evidence",
        "记录未证明研究材料就是目标单体",
    )


def original_attribution_role(row: dict[str, Any]) -> str:
    role = _role(row)
    if role == "compound_direct_function_evidence":
        return "compound_direct_evidence"
    if "extract" in role:
        return "extract_background_evidence"
    if "mechanism" in role:
        return "mechanism_only_evidence"
    if str(row.get("directness") or "").strip().lower() == "indirect":
        return "class_level_background_evidence"
    return "unclassified"
