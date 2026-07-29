from __future__ import annotations

from collections import Counter
from typing import Any

from .evidence_attribution import classify_evidence_attribution
from .experiment_design import build_experiment_design


RESEARCH_POTENTIAL_LEVELS = {
    "high_priority",
    "promising",
    "early_signal",
    "no_clear_signal",
    "not_yet_researched",
}
RESEARCH_RECOMMENDATIONS = {
    "primary_research_target",
    "priority_advancement_target",
    "worth_validating",
    "low_priority_reserve",
    "not_recommended_for_investment",
}
FUNCTION_RECOMMENDATIONS = {
    "first_choice_direction",
    "priority_validation_direction",
    "worth_supplementary_validation",
    "not_current_priority",
    "do_not_continue",
}
FINDING_DIRECTIONS = {
    "positive",
    "null",
    "negative",
    "contradictory",
    "adverse",
    "not_classified",
}

RESEARCH_POTENTIAL_WEIGHTS = {
    "evidence_strength": 0.25,
    "evidence_directness": 0.15,
    "evidence_consistency": 0.15,
    "target_function_relevance": 0.15,
    "compound_extract_linkage": 0.10,
    "replication": 0.05,
    "novelty_and_gap_value": 0.10,
    "experimental_feasibility": 0.05,
}

LEVEL_BASE = {
    "systematic_review": 10.0,
    "meta_analysis": 10.0,
    "randomized_controlled_trial": 9.5,
    "controlled_human_trial": 9.0,
    "human_clinical": 8.8,
    "human_observational": 7.5,
    "observational_human": 7.5,
    "animal": 6.2,
    "cell": 4.2,
    "biochemical": 3.4,
    "network_pharmacology": 2.0,
    "molecular_docking": 1.6,
    "database_prediction": 1.2,
    "patent": 1.5,
    "company_claim": 1.0,
    "unspecified": 0.8,
}
LEVEL_ORDER = {
    name: index
    for index, name in enumerate(
        (
            "information_missing",
            "database_prediction",
            "molecular_docking",
            "network_pharmacology",
            "company_claim",
            "patent",
            "biochemical",
            "cell",
            "animal",
            "human_observational",
            "observational_human",
            "human_clinical",
            "controlled_human_trial",
            "randomized_controlled_trial",
            "systematic_review",
            "meta_analysis",
        )
    )
}

HUMAN_LEVELS = {
    "systematic_review",
    "meta_analysis",
    "randomized_controlled_trial",
    "controlled_human_trial",
    "human_clinical",
    "human_observational",
    "observational_human",
}
ANIMAL_LEVELS = {"animal"}
CELL_LEVELS = {"cell"}
MECHANISM_LEVELS = {
    "biochemical",
    "network_pharmacology",
    "molecular_docking",
    "database_prediction",
}


def _source(row: dict[str, Any]) -> str:
    return str(
        row.get("url")
        or row.get("source_url")
        or row.get("doi")
        or row.get("source_id")
        or row.get("study_id")
        or ""
    ).strip()


def _level(row: dict[str, Any]) -> str:
    return str(
        row.get("evidence_level") or row.get("evidence_type") or "unspecified"
    ).strip().lower()


def _direction(row: dict[str, Any]) -> str:
    value = str(row.get("finding_direction") or "").strip().lower()
    if value in FINDING_DIRECTIONS:
        return value
    if "SYNTHETIC" in _source(row).upper():
        return "positive"
    text = f"{row.get('result', '')} {row.get('statistical_result', '')}".lower()
    if any(
        token in text
        for token in ("no significant", "not significant", "not different", "null", "无显著", "未见差异")
    ):
        return "null"
    if any(token in text for token in ("adverse", "toxicity", "harm", "不良", "毒性")):
        return "adverse"
    return "not_classified"


def _eligible(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if _source(row)
        and str(row.get("appraisal_status") or "usable_with_caution").lower()
        != "insufficient"
    ]


def _highest_level(rows: list[dict[str, Any]]) -> str:
    levels = {_level(row) for row in rows}
    return max(
        levels,
        key=lambda item: LEVEL_ORDER.get(item, 0),
        default="information_missing",
    )


def _evidence_stage(level: str, *, background_only: bool = False) -> str:
    if background_only:
        return "background_evidence"
    if level in {"systematic_review", "meta_analysis"}:
        return "evidence_synthesis"
    if level in HUMAN_LEVELS:
        return "human"
    if level in ANIMAL_LEVELS:
        return "animal"
    if level in CELL_LEVELS:
        return "cell"
    if level == "biochemical":
        return "biochemical"
    if level in MECHANISM_LEVELS:
        return "mechanistic_hypothesis"
    if level in {"patent", "company_claim"}:
        return "limited_disclosure"
    return "not_available"


def _round_score(value: float) -> float:
    return round(max(0.0, min(10.0, value)), 3)


def _tag_rows(
    rows: list[dict[str, Any]],
    *,
    compound_name: str,
    aliases: list[str],
) -> list[dict[str, Any]]:
    tagged: list[dict[str, Any]] = []
    for source_row in _eligible(rows):
        row = dict(source_row)
        role, reason = classify_evidence_attribution(
            row,
            target_compound=compound_name or row.get("compound_name"),
            aliases=aliases,
        )
        row["_attribution_role"] = role
        row["_attribution_reason"] = reason
        tagged.append(row)
    return tagged


def assess_research_potential(
    compound_rows: list[dict[str, Any]],
    extract_rows: list[dict[str, Any]],
    *,
    prioritized: bool,
    completed_search: bool,
    compound_name: str = "",
    compound_aliases: list[str] | None = None,
    function_id: str = "",
    function_name: str = "",
) -> dict[str, Any]:
    aliases = compound_aliases or []
    compound = _tag_rows(
        compound_rows,
        compound_name=compound_name,
        aliases=aliases,
    )
    extract = _tag_rows(
        extract_rows,
        compound_name=compound_name,
        aliases=aliases,
    )
    all_rows = [*compound, *extract]
    by_role = {
        role: [row for row in all_rows if row.get("_attribution_role") == role]
        for role in (
            "compound_direct_evidence",
            "compound_specific_secondary_evidence",
            "extract_background_evidence",
            "class_level_background_evidence",
            "mechanism_only_evidence",
        )
    }
    directions = Counter(_direction(row) for row in all_rows)
    positive_by_role = {
        role: [row for row in rows if _direction(row) == "positive"]
        for role, rows in by_role.items()
    }
    direct_positive = positive_by_role["compound_direct_evidence"]
    secondary_positive = positive_by_role["compound_specific_secondary_evidence"]
    extract_positive = positive_by_role["extract_background_evidence"]
    class_positive = positive_by_role["class_level_background_evidence"]
    mechanism_positive = positive_by_role["mechanism_only_evidence"]
    compound_positive = [*direct_positive, *secondary_positive]
    all_positive = [
        *compound_positive,
        *extract_positive,
        *class_positive,
        *mechanism_positive,
    ]

    candidate_rows = [
        *by_role["compound_direct_evidence"],
        *by_role["compound_specific_secondary_evidence"],
        *by_role["mechanism_only_evidence"],
    ]
    background_rows = [
        *by_role["extract_background_evidence"],
        *by_role["class_level_background_evidence"],
    ]
    highest = _highest_level(candidate_rows)
    highest_direct = _highest_level(by_role["compound_direct_evidence"])
    highest_background = _highest_level(background_rows)

    strengths = sorted(
        [
            *[LEVEL_BASE.get(_level(row), 0.8) for row in direct_positive],
            *[
                LEVEL_BASE.get(_level(row), 0.8) * 0.85
                for row in secondary_positive
            ],
            *[
                min(3.5, LEVEL_BASE.get(_level(row), 0.8))
                for row in extract_positive
            ],
            *[
                min(2.5, LEVEL_BASE.get(_level(row), 0.8))
                for row in class_positive
            ],
            *[
                min(3.4, LEVEL_BASE.get(_level(row), 0.8))
                for row in mechanism_positive
            ],
        ],
        reverse=True,
    )
    evidence_strength = (
        _round_score(strengths[0] + min(1.5, sum(strengths[1:4]) * 0.12))
        if strengths
        else 0.0
    )
    if direct_positive:
        evidence_directness = 10.0
    elif secondary_positive:
        evidence_directness = 7.5
    elif mechanism_positive:
        evidence_directness = 3.0
    elif extract_positive:
        evidence_directness = 2.0
    elif class_positive:
        evidence_directness = 1.5
    else:
        evidence_directness = 0.0

    classified = sum(
        directions[key]
        for key in ("positive", "null", "negative", "contradictory", "adverse")
    )
    evidence_consistency_score = (
        _round_score(
            10 * directions["positive"] / classified
            - 0.8 * directions["contradictory"]
            - 1.0 * directions["adverse"]
        )
        if classified
        else 0.0
    )
    if directions["contradictory"] or (
        directions["positive"] and (directions["negative"] or directions["adverse"])
    ):
        evidence_consistency = "inconsistent"
    elif directions["positive"] and directions["null"]:
        evidence_consistency = "mixed"
    elif directions["positive"]:
        evidence_consistency = "consistent_positive"
    elif classified:
        evidence_consistency = "no_positive_result"
    else:
        evidence_consistency = "insufficient_evidence"

    endpoint_rows = [
        row
        for row in [*compound_positive, *mechanism_positive]
        if row.get("function_endpoint")
        or row.get("endpoint")
        or row.get("primary_endpoint")
    ]
    target_relevance = (
        9.0
        if direct_positive
        else 7.0
        if secondary_positive and endpoint_rows
        else 5.0
        if endpoint_rows or mechanism_positive
        else 3.5
        if extract_positive or class_positive
        else 0.0
    )
    compound_extract_linkage = (
        9.0
        if compound_positive and extract_positive
        else 6.0
        if compound_positive
        else 3.0
        if extract_positive
        else 2.0
        if class_positive
        else 2.5
        if mechanism_positive
        else 0.0
    )
    independent = {
        str(row.get("independent_group") or _source(row))
        for row in [*compound_positive, *mechanism_positive]
        if row.get("independent_group") or _source(row)
    }
    replication = _round_score(len(independent) * 2.5)
    novelty = (
        8.0
        if (compound_positive or mechanism_positive)
        and highest in CELL_LEVELS | MECHANISM_LEVELS
        else 6.0
        if compound_positive
        else 5.0
        if extract_positive or class_positive
        else 3.0
        if not completed_search
        else 1.5
    )
    feasibility = (
        8.5
        if highest in CELL_LEVELS | MECHANISM_LEVELS
        else 7.0
        if highest in ANIMAL_LEVELS
        else 6.0
        if highest in HUMAN_LEVELS
        else 5.0
        if extract_positive
        else 3.0
    )
    dimensions = {
        "evidence_strength": evidence_strength,
        "evidence_directness": evidence_directness,
        "evidence_consistency": evidence_consistency_score,
        "target_function_relevance": target_relevance,
        "compound_extract_linkage": compound_extract_linkage,
        "replication": replication,
        "novelty_and_gap_value": novelty,
        "experimental_feasibility": feasibility,
    }
    score = _round_score(
        sum(
            dimensions[key] * RESEARCH_POTENTIAL_WEIGHTS[key]
            for key in dimensions
        )
    )

    human_positive = [
        row for row in compound_positive if _level(row) in HUMAN_LEVELS
    ]
    animal_positive = [
        row for row in direct_positive if _level(row) in ANIMAL_LEVELS
    ]
    animal_groups = {
        str(row.get("independent_group") or _source(row)) for row in animal_positive
    }
    direct_cells = [row for row in direct_positive if _level(row) == "cell"]
    if human_positive and evidence_consistency != "inconsistent":
        level = "high_priority"
    elif len(animal_groups) >= 2 and evidence_consistency == "consistent_positive":
        level = "high_priority"
    elif animal_positive or len(direct_cells) >= 2:
        level = "promising"
    elif all_positive or by_role["mechanism_only_evidence"]:
        level = "early_signal"
    elif completed_search:
        level = "no_clear_signal"
    else:
        level = "not_yet_researched"

    if level == "high_priority":
        rationale = "存在较高层级且方向基本一致的单体证据，直接性和重复性支持优先深入研究。"
    elif level == "promising":
        rationale = "已有目标单体的直接实验支持，但证据数量或层级仍不足以完成确认。"
    elif level == "early_signal" and extract_positive and not compound_positive:
        rationale = "目前仅有提取物背景支持，不能把效应归因于该单体，适合开展单体贡献验证。"
    elif level == "early_signal" and mechanism_positive and not compound_positive:
        rationale = "目前主要是机制或计算层面的早期线索，适合用于提出并验证研究假设。"
    elif level == "early_signal":
        rationale = "发现了单体相关的早期研究信号，但尚缺少更直接或更高级别的独立验证。"
    elif level == "no_clear_signal":
        rationale = "已完成可追踪检索，但暂未发现合格的直接或间接阳性研究信号。"
    else:
        rationale = "该成分与该功能的检索或证据整理尚未完成，目前保留为待调研方向。"

    uncertainties: list[str] = []
    if extract_positive and not compound_positive:
        uncertainties.append("提取物效应不能直接归因于该单体")
    if direct_positive and not extract_positive:
        uncertainties.append("单体证据不能自动证明复杂提取物")
    if directions["null"]:
        uncertainties.append(f"存在 {directions['null']} 项无显著结果")
    if directions["negative"] or directions["adverse"]:
        uncertainties.append("存在阴性或不利结果，需要解释剂量、模型或材料差异")
    if directions["contradictory"]:
        uncertainties.append("研究结果存在矛盾")
    if highest in CELL_LEVELS | MECHANISM_LEVELS:
        uncertainties.append("缺少与目标功能直接对应的动物或人体验证")
    if not all_rows:
        uncertainties.append("检索或证据整理尚未完成")

    evidence_ids = list(
        dict.fromkeys(
            str(row.get("study_id") or "")
            for row in all_rows
            if row.get("study_id")
        )
    )
    experiment = build_experiment_design(
        candidate=compound_name or "候选成分",
        function_id=function_id,
        function_name=function_name or function_id,
        highest_level=highest,
        direct_count=len(direct_positive),
        extract_count=len(extract_positive),
        evidence_ids=evidence_ids,
    )
    function_recommendation = recommendation_for_function(
        score,
        level,
        negative_count=directions["negative"] + directions["adverse"],
        contradictory_count=directions["contradictory"],
    )
    return {
        "research_potential_level": level,
        "research_potential_score": score,
        "research_potential_dimensions": {
            key: _round_score(value) for key, value in dimensions.items()
        },
        "evidence_stage": _evidence_stage(
            highest,
            background_only=not candidate_rows and bool(background_rows),
        ),
        "evidence_consistency": evidence_consistency,
        "compound_direct_support": bool(direct_positive),
        "compound_specific_secondary_support": bool(secondary_positive),
        "extract_level_support": bool(extract_positive),
        "class_level_support": bool(class_positive),
        "mechanism_support": bool(by_role["mechanism_only_evidence"]),
        "direct_compound_studies": len(by_role["compound_direct_evidence"]),
        "extract_background_studies": len(by_role["extract_background_evidence"]),
        "class_background_studies": len(by_role["class_level_background_evidence"]),
        "mechanism_only_studies": len(by_role["mechanism_only_evidence"]),
        "misattributed_records_removed": sum(
            1
            for row in all_rows
            if str(row.get("function_evidence_role") or "")
            == "compound_direct_function_evidence"
            and row.get("_attribution_role") != "compound_direct_evidence"
        ),
        "positive_evidence_count": directions["positive"],
        "null_evidence_count": directions["null"],
        "negative_evidence_count": directions["negative"] + directions["adverse"],
        "contradictory_evidence_count": directions["contradictory"],
        "highest_evidence_level": highest,
        "highest_direct_evidence_level": highest_direct,
        "highest_background_evidence_level": highest_background,
        "research_rationale": rationale,
        "key_findings": [
            str(row.get("supports") or row.get("result") or row.get("summary") or "")
            for row in all_positive[:5]
            if row.get("supports") or row.get("result") or row.get("summary")
        ],
        "key_sources": list(
            dict.fromkeys(_source(row) for row in all_rows if _source(row))
        )[:8],
        "main_uncertainties": uncertainties,
        "recommended_next_experiment": experiment["summary_zh"],
        "recommended_experiment_design": experiment,
        "claim_readiness": (
            "preliminary"
            if human_positive and evidence_consistency == "consistent_positive"
            else "insufficient"
        ),
        "function_recommendation": function_recommendation,
    }


def recommendation_for_research_score(score: float, best_level: str) -> str:
    if best_level == "high_priority" or score >= 8.0:
        return "primary_research_target"
    if score >= 7.0:
        return "priority_advancement_target"
    if best_level == "promising" or score >= 5.0:
        return "worth_validating"
    if best_level in {"early_signal", "not_yet_researched"} or score >= 2.5:
        return "low_priority_reserve"
    return "not_recommended_for_investment"


def recommendation_for_function(
    score: float,
    level: str,
    *,
    negative_count: int = 0,
    contradictory_count: int = 0,
) -> str:
    if level == "high_priority" and score >= 7.5:
        return "first_choice_direction"
    if level in {"high_priority", "promising"} and score >= 5.8:
        return "priority_validation_direction"
    if level in {"promising", "early_signal"} and score >= 3.2:
        return "worth_supplementary_validation"
    if (negative_count or contradictory_count) and score < 2.5:
        return "do_not_continue"
    return "not_current_priority"
