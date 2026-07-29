from __future__ import annotations

from collections import Counter
from typing import Any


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
        for token in (
            "no significant",
            "not significant",
            "not different",
            "null",
            "无显著",
            "未见差异",
        )
    ):
        return "null"
    if any(token in text for token in ("adverse", "toxicity", "harm", "不良", "毒性")):
        return "adverse"
    return "not_classified"


def _role(row: dict[str, Any]) -> str:
    return str(row.get("function_evidence_role") or "").strip().lower()


def _object(row: dict[str, Any]) -> str:
    value = str(row.get("evidence_object_type") or "").strip().lower()
    if value in {"compound", "isolated_compound", "single_compound", "monomer"}:
        return "compound"
    if value in {"plant_extract", "standardized_extract", "whole_extract"}:
        return "extract"
    if _role(row).startswith("compound_"):
        return "compound"
    if "extract" in _role(row):
        return "extract"
    return value or "unknown"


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
    return max(levels, key=lambda item: LEVEL_ORDER.get(item, 0), default="information_missing")


def _evidence_stage(level: str) -> str:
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
    if level in {"network_pharmacology", "molecular_docking", "database_prediction"}:
        return "mechanistic_hypothesis"
    if level in {"patent", "company_claim"}:
        return "limited_disclosure"
    return "not_available"


def _direct_compound(row: dict[str, Any]) -> bool:
    return (
        _object(row) == "compound"
        and _role(row) == "compound_direct_function_evidence"
        and str(row.get("directness") or "").lower() == "direct"
        and bool(row.get("function_endpoint") or row.get("endpoint") or row.get("primary_endpoint"))
    )


def _mechanism(row: dict[str, Any]) -> bool:
    return _role(row) in {
        "mechanism_support_only",
        "supporting_mechanism",
        "mechanism_only",
        "auxiliary_mechanism",
    } or _level(row) in MECHANISM_LEVELS


def _round_score(value: float) -> float:
    return round(max(0.0, min(10.0, value)), 3)


def _recommended_experiment(
    *,
    positive_compound: list[dict[str, Any]],
    positive_extract: list[dict[str, Any]],
    mechanism_rows: list[dict[str, Any]],
    highest_level: str,
    completed_search: bool,
) -> str:
    if highest_level in HUMAN_LEVELS:
        return "开展配方、剂量和目标人群明确的验证性人体研究，并预注册主要终点。"
    if any(_level(row) in ANIMAL_LEVELS for row in positive_compound):
        return "在独立实验室复现单体动物效应，同时补充暴露量、药代和剂量反应关系。"
    if any(_level(row) in CELL_LEVELS for row in positive_compound):
        return "先确认细胞效应的剂量反应、靶点特异性和可达暴露，再进入与目标功能直接对应的动物模型。"
    if mechanism_rows:
        return "先用生化结合/酶活与目标相关细胞模型验证机制线索，设置阳性对照和无效浓度范围。"
    if positive_extract:
        return "对提取物进行定量分级、成分去除/回补和单体对照实验，确认该成分是否贡献于提取物效应。"
    if completed_search:
        return "暂不投入高成本验证；定期更新检索，并优先完成低成本机制筛查。"
    return "完成该成分与该功能的可追踪系统检索，再决定是否进入细胞或生化筛查。"


def assess_research_potential(
    compound_rows: list[dict[str, Any]],
    extract_rows: list[dict[str, Any]],
    *,
    prioritized: bool,
    completed_search: bool,
) -> dict[str, Any]:
    compound = _eligible(compound_rows)
    extract = _eligible(extract_rows)
    all_rows = [*compound, *extract]
    directions = Counter(_direction(row) for row in all_rows)
    positive_compound = [row for row in compound if _direction(row) == "positive"]
    positive_extract = [row for row in extract if _direction(row) == "positive"]
    positive = [*positive_compound, *positive_extract]
    mechanism_rows = [row for row in all_rows if _mechanism(row)]
    direct_positive = [row for row in positive_compound if _direct_compound(row)]
    highest = _highest_level(all_rows)

    if positive:
        strengths = sorted((LEVEL_BASE.get(_level(row), 0.8) for row in positive), reverse=True)
        evidence_strength = _round_score(
            strengths[0] + min(1.5, sum(strengths[1:4]) * 0.12)
        )
    else:
        evidence_strength = 0.0

    if direct_positive:
        evidence_directness = 10.0
    elif positive_compound and any(
        str(row.get("directness") or "").lower() in {"direct", "partially_direct"}
        for row in positive_compound
    ):
        evidence_directness = 7.0
    elif positive_compound:
        evidence_directness = 5.0
    elif positive_extract:
        evidence_directness = 3.5
    elif mechanism_rows:
        evidence_directness = 2.5
    else:
        evidence_directness = 0.0

    classified = sum(
        directions[key]
        for key in ("positive", "null", "negative", "contradictory", "adverse")
    )
    if classified:
        evidence_consistency_score = _round_score(
            10
            * directions["positive"]
            / classified
            - 0.8 * directions["contradictory"]
            - 1.0 * directions["adverse"]
        )
    else:
        evidence_consistency_score = 0.0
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
        for row in positive
        if row.get("function_endpoint") or row.get("endpoint") or row.get("primary_endpoint")
    ]
    target_relevance = (
        9.0
        if direct_positive
        else 7.0
        if endpoint_rows
        else 5.0
        if positive or mechanism_rows
        else 0.0
    )
    compound_extract_linkage = (
        9.0
        if positive_compound and positive_extract
        else 6.0
        if positive_compound
        else 3.5
        if positive_extract
        else 2.0
        if mechanism_rows
        else 0.0
    )
    independent = {
        str(row.get("independent_group") or _source(row))
        for row in positive
        if row.get("independent_group") or _source(row)
    }
    replication = _round_score(len(independent) * 2.5)
    novelty = (
        8.0
        if (positive or mechanism_rows) and highest in CELL_LEVELS | MECHANISM_LEVELS
        else 6.0
        if positive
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
        if positive_extract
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
        sum(dimensions[key] * RESEARCH_POTENTIAL_WEIGHTS[key] for key in dimensions)
    )

    positive_human = [row for row in direct_positive if _level(row) in HUMAN_LEVELS]
    positive_animals = [row for row in direct_positive if _level(row) in ANIMAL_LEVELS]
    animal_groups = {
        str(row.get("independent_group") or _source(row)) for row in positive_animals
    }
    if positive_human and evidence_consistency not in {"inconsistent"}:
        level = "high_priority"
    elif len(animal_groups) >= 2 and evidence_consistency == "consistent_positive":
        level = "high_priority"
    elif positive_animals or (
        positive_extract and mechanism_rows and highest in HUMAN_LEVELS | ANIMAL_LEVELS
    ) or (len([row for row in positive_compound if _level(row) == "cell"]) >= 2):
        level = "promising"
    elif positive or mechanism_rows:
        level = "early_signal"
    elif completed_search:
        level = "no_clear_signal"
    else:
        level = "not_yet_researched"

    if level == "high_priority":
        rationale = "存在较高层级且方向基本一致的阳性证据，直接性和重复性支持优先深入研究。"
    elif level == "promising":
        rationale = "已有与目标功能直接相关的实验支持，但证据数量或层级仍不足以完成确认。"
    elif level == "early_signal":
        if positive_extract and not positive_compound:
            rationale = "已有提取物层面的背景支持，但尚不能把效应归因于该单体。"
        elif mechanism_rows and not [row for row in positive_compound if not _mechanism(row)]:
            rationale = "目前主要是机制、细胞或计算层面的早期线索，适合用于提出并验证研究假设。"
        else:
            rationale = "发现了早期阳性研究信号，但尚缺少更直接或更高层级的独立验证。"
    elif level == "no_clear_signal":
        rationale = "已完成可追踪检索，但暂未发现合格的直接或间接阳性研究信号。"
    else:
        rationale = "该成分与该功能的检索或证据整理尚未完成，目前只能保留为待调研方向。"

    uncertainties: list[str] = []
    if positive_extract and not positive_compound:
        uncertainties.append("提取物效应不能直接归因于该单体")
    if direct_positive and not positive_extract:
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

    claim_readiness = (
        "preliminary"
        if positive_human and evidence_consistency == "consistent_positive"
        else "insufficient"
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
        "evidence_stage": _evidence_stage(highest),
        "evidence_consistency": evidence_consistency,
        "compound_direct_support": bool(direct_positive),
        "extract_level_support": bool(positive_extract),
        "mechanism_support": bool(mechanism_rows),
        "positive_evidence_count": directions["positive"],
        "null_evidence_count": directions["null"],
        "negative_evidence_count": directions["negative"]
        + directions["adverse"],
        "contradictory_evidence_count": directions["contradictory"],
        "highest_evidence_level": highest,
        "research_rationale": rationale,
        "key_findings": [
            str(row.get("supports") or row.get("result") or row.get("summary") or "")
            for row in positive[:5]
            if row.get("supports") or row.get("result") or row.get("summary")
        ],
        "key_sources": list(dict.fromkeys(_source(row) for row in all_rows if _source(row)))[:8],
        "main_uncertainties": uncertainties,
        "recommended_next_experiment": _recommended_experiment(
            positive_compound=positive_compound,
            positive_extract=positive_extract,
            mechanism_rows=mechanism_rows,
            highest_level=highest,
            completed_search=completed_search,
        ),
        "claim_readiness": claim_readiness,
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
