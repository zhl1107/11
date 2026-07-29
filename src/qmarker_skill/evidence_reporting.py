from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .compound_normalization import name_key
from .deep_research import load_appraised_evidence
from .evidence_attribution import (
    canonical_compound_key,
    classify_evidence_attribution,
    original_attribution_role,
)
from .health_functions import load_function_matrices
from .input_parser import load_project, record_list
from .scoring import load_ranking
from .utils import dump_json, write_csv


DATA_ACCESS_LEVEL_ZH = {
    "full_text_extracted": "已从论文全文提取",
    "abstract_numeric_data": "已从论文摘要提取数值",
    "abstract_qualitative_only": "论文摘要仅提供定性结果",
    "patent_full_text_extracted": "已从专利全文提取",
    "official_record_extracted": "已从官方记录提取",
}

EVIDENCE_LEVEL_ZH = {
    "systematic_review": "系统综述",
    "meta_analysis": "Meta分析",
    "randomized_controlled_trial": "随机对照人体研究",
    "controlled_human_trial": "对照人体研究",
    "observational_human": "观察性人体研究",
    "human_observational": "观察性人体研究",
    "human_clinical": "人体研究",
    "animal": "动物实验",
    "cell": "细胞实验",
    "biochemical": "生化机制实验",
    "network_pharmacology": "网络药理学线索",
    "molecular_docking": "分子对接线索",
    "patent": "专利实验记录",
    "company_claim": "企业披露记录",
    "unspecified": "证据层级未分类",
}

CANDIDATE_RECOMMENDATION_ZH = {
    "primary_research_target": "首要研究对象",
    "priority_advancement_target": "重点推进对象",
    "worth_validating": "值得验证",
    "low_priority_reserve": "低优先级储备",
    "not_recommended_for_investment": "暂不建议投入",
}

FUNCTION_RECOMMENDATION_ZH = {
    "first_choice_direction": "首选研究方向",
    "priority_validation_direction": "重点验证方向",
    "worth_supplementary_validation": "值得补充验证",
    "not_current_priority": "目前不建议优先",
    "do_not_continue": "不支持继续投入",
}


def _list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item or "").strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = [item.strip() for item in text.replace(";", ",").split(",")]
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item or "").strip()]
    return [str(parsed)]


def _slug(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "-", str(value or "").upper()).strip("-")
    return text[:48] or "GENERAL"


def _source_url(row: dict[str, Any]) -> str:
    return str(row.get("url") or row.get("source_url") or "").strip()


def _compound_equivalent(left: Any, right: Any) -> bool:
    aliases = {
        "heptamethoxyflavone": "hmf",
        "3567834heptamethoxyflavone": "hmf",
        "5demethylnobiletin": "5dn",
        "5hydroxy67834pentamethoxyflavone": "5dn",
    }
    left_key = aliases.get(name_key(left), name_key(left))
    right_key = aliases.get(name_key(right), name_key(right))
    return bool(left_key and left_key == right_key)


def _canonical_compound(value: Any) -> str:
    key = name_key(value)
    if key == "3567834heptamethoxyflavone":
        return "heptamethoxyflavone"
    if key == "5hydroxy67834pentamethoxyflavone":
        return "5-demethylnobiletin"
    return str(value or "")


def _study_matches(
    studies: list[dict[str, Any]], compound: str, function_id: str | None = None
) -> list[dict[str, Any]]:
    matches = [
        row
        for row in studies
        if _compound_equivalent(row.get("compound_name"), compound)
        or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
    ]
    if function_id:
        matches = [
            row
            for row in matches
            if str(row.get("function_id") or "").upper() == function_id.upper()
        ]
    return sorted(
        matches,
        key=lambda row: (
            not _compound_equivalent(row.get("compound_name"), compound),
            str(row.get("finding_direction") or "") != "positive",
            not bool(row.get("numeric_result") or row.get("effect_size")),
            -float(row.get("quality_score") or 0),
        ),
    )


def _evidence_ids(rows: list[dict[str, Any]]) -> list[str]:
    return list(
        dict.fromkeys(
            str(row.get("study_id") or row.get("commercial_id") or "")
            for row in rows
            if row.get("study_id") or row.get("commercial_id")
        )
    )


def _source_ids(rows: list[dict[str, Any]]) -> list[str]:
    return list(
        dict.fromkeys(
            str(row.get("source_record_id") or "")
            for row in rows
            if row.get("source_record_id")
        )
    )


def _urls(rows: list[dict[str, Any]]) -> list[str]:
    return list(dict.fromkeys(_source_url(row) for row in rows if _source_url(row)))


def _claim(
    *,
    claim_id: str,
    claim_type: str,
    text: str,
    compound: str,
    function_id: str = "",
    rows: list[dict[str, Any]],
    confidence: str,
) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "claim_type": claim_type,
        "compound_name": compound,
        "function_id": function_id,
        "claim_text_zh": text,
        "supporting_evidence_ids": _evidence_ids(rows),
        "source_record_ids": _source_ids(rows),
        "source_urls": _urls(rows),
        "confidence": confidence,
    }


def generate_evidence_complete_artifacts(project: str | Path) -> dict[str, Any]:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    ranking = load_ranking(project_path)
    matrices = load_function_matrices(project_path)
    studies = load_appraised_evidence(project_path)
    commercial = record_list(context["inputs"].get("commercial_evidence"))
    searches = record_list(context["inputs"].get("search_log"))
    outputs = project_path / "outputs"

    attribution_audit: list[dict[str, Any]] = []
    extract_keys = {"wholeextract", "projectlevel"}
    for rank_row in ranking:
        compound = str(rank_row.get("canonical_name") or "")
        target_key = canonical_compound_key(compound)
        candidate_rows = [
            row
            for row in studies
            if canonical_compound_key(row.get("compound_name")) == target_key
            or canonical_compound_key(row.get("compound_name")) in extract_keys
            or str(row.get("evidence_object_type") or "").lower()
            in {"plant_extract", "standardized_extract", "whole_extract"}
        ]
        for row in candidate_rows:
            corrected_role, reason = classify_evidence_attribution(
                row,
                target_compound=compound,
            )
            original_role = original_attribution_role(row)
            removed = (
                original_role == "compound_direct_evidence"
                and corrected_role != "compound_direct_evidence"
            )
            attribution_audit.append(
                {
                    "compound_name": compound,
                    "study_id": row.get("study_id"),
                    "source_title": row.get("title_zh") or row.get("citation"),
                    "original_evidence_role": original_role,
                    "corrected_evidence_role": corrected_role,
                    "correction_reason": reason,
                    "still_counts_in_research_potential": corrected_role
                    in {
                        "compound_direct_evidence",
                        "compound_specific_secondary_evidence",
                        "extract_background_evidence",
                        "class_level_background_evidence",
                        "mechanism_only_evidence",
                    },
                    "counts_as_direct_evidence": corrected_role
                    == "compound_direct_evidence",
                    "misattributed_record_removed": removed,
                    "score_change": (
                        "已从直接支持移除，候选科研潜力已重算"
                        if removed
                        else "归因角色未造成直接支持扣减"
                    ),
                    "source_url": _source_url(row),
                }
            )

    key_data: list[dict[str, Any]] = []
    for row in studies:
        if row.get("domain") not in {"efficacy", "patent"}:
            continue
        if not (
            row.get("numeric_result")
            or row.get("effect_size")
            or row.get("sample_size")
            or row.get("dose_exposure")
        ):
            continue
        key_data.append(
            {
                "evidence_id": row.get("study_id"),
                "compound_name": _canonical_compound(row.get("compound_name")),
                "function_id": row.get("function_id"),
                "official_function_name": row.get("official_function_name"),
                "source_title": row.get("title_zh") or row.get("citation"),
                "original_title": row.get("citation"),
                "authors_or_applicant": row.get("authors_or_applicant"),
                "year": row.get("year"),
                "journal_or_patent_number": row.get("journal_or_patent_number"),
                "model_or_population": row.get("population_model_zh")
                or row.get("population_model"),
                "group_design": row.get("group_design_zh")
                or row.get("group_design"),
                "sample_size_or_replicates": row.get("sample_size")
                or row.get("replicate_count"),
                "dose_or_concentration": row.get("dose_exposure_zh")
                or row.get("dose_exposure"),
                "duration": row.get("duration_zh") or row.get("duration"),
                "comparator": row.get("comparator_zh") or row.get("comparator"),
                "endpoint": row.get("endpoint_zh") or row.get("endpoint"),
                "numeric_result": row.get("numeric_result")
                or row.get("effect_size")
                or row.get("result_zh")
                or row.get("result"),
                "statistical_result": row.get("p_value")
                or row.get("confidence_interval")
                or row.get("statistical_result"),
                "finding_direction": row.get("finding_direction"),
                "evidence_object": row.get("evidence_object_type"),
                "data_access_level": row.get("data_access_level"),
                "data_access_level_zh": DATA_ACCESS_LEVEL_ZH.get(
                    str(row.get("data_access_level") or ""),
                    row.get("data_source_note") or "数据提取层级未标注",
                ),
                "supported_conclusion_zh": row.get("supported_conclusion_zh")
                or row.get("supports"),
                "limitation_zh": row.get("limitation_zh") or row.get("limitation"),
                "source_record_id": row.get("source_record_id"),
                "source_url": _source_url(row),
            }
        )
    key_data.sort(
        key=lambda row: (
            not bool(re.search(r"[\u3400-\u9fff]", str(row.get("numeric_result") or ""))),
            str(row.get("data_access_level") or "") not in {
                "full_text_extracted",
                "patent_full_text_extracted",
                "abstract_numeric_data",
            },
            not bool(row.get("statistical_result")),
        )
    )

    claims: list[dict[str, Any]] = []
    for rank_row in ranking:
        compound = str(rank_row.get("canonical_name") or "")
        recommendation = CANDIDATE_RECOMMENDATION_ZH.get(
            str(rank_row.get("research_recommendation") or ""),
            "低优先级储备",
        )
        top = rank_row.get("top_research_directions") or []
        rank_studies = []
        for direction in top[:3]:
            rank_studies.extend(
                _study_matches(studies, compound, str(direction.get("function_id") or ""))
            )
        rank_studies = list(
            {str(row.get("study_id")): row for row in rank_studies if row.get("study_id")}.values()
        )
        if rank_studies:
            claims.append(
                _claim(
                    claim_id=f"CLM-RANK-{_slug(compound)}-{int(rank_row.get('rank') or 0):02d}",
                    claim_type="candidate_ranking",
                    text=f"{compound}当前列为{recommendation}，科研潜力排名第{rank_row.get('rank')}。",
                    compound=compound,
                    rows=rank_studies[:8],
                    confidence="high" if rank_row.get("evidence_consistency") == "consistent_positive" else "medium",
                )
            )
        for ordinal, cell in enumerate(
            [
                item
                for item in matrices.get(compound, [])
                if item.get("research_potential_level")
                in {"high_priority", "promising", "early_signal"}
            ][:5],
            1,
        ):
            function_id = str(cell.get("function_id") or "")
            evidence = _study_matches(studies, compound, function_id)
            if not evidence:
                continue
            function_recommendation = FUNCTION_RECOMMENDATION_ZH.get(
                str(cell.get("function_recommendation") or ""),
                "值得补充验证",
            )
            base_id = f"CLM-{_slug(compound)}-{_slug(function_id)}-{ordinal:03d}"
            claims.append(
                _claim(
                    claim_id=base_id,
                    claim_type="function_priority",
                    text=(
                        f"{compound}在{cell.get('official_function_name')}方向的当前建议为"
                        f"{function_recommendation}。"
                    ),
                    compound=compound,
                    function_id=function_id,
                    rows=evidence[:8],
                    confidence="high"
                    if cell.get("research_potential_level") == "high_priority"
                    else "medium",
                )
            )
            claims.append(
                _claim(
                    claim_id=f"{base_id}-EXP",
                    claim_type="recommended_experiment",
                    text=str(cell.get("recommended_next_experiment") or ""),
                    compound=compound,
                    function_id=function_id,
                    rows=evidence[:8],
                    confidence="medium",
                )
            )

    commercial_rows: list[dict[str, Any]] = []
    for index, row in enumerate(commercial, 1):
        normalized = {
            "commercial_id": row.get("commercial_id") or f"COM-{index:04d}",
            "compound_name": row.get("compound_name"),
            "category": row.get("topic") or row.get("observation_type"),
            "supplier_or_company": row.get("supplier")
            or row.get("company_or_product"),
            "product_name": row.get("product_name")
            or row.get("company_or_product"),
            "specification": row.get("specification")
            or row.get("grade"),
            "purity": row.get("purity") or row.get("grade"),
            "pack_size": row.get("pack_size") or row.get("quantity_basis"),
            "price": row.get("price_display")
            or " ".join(
                str(item)
                for item in (row.get("price"), row.get("currency"), row.get("unit"))
                if str(item or "").strip()
            ),
            "application_area": row.get("application_area"),
            "finding_zh": row.get("summary_zh")
            or row.get("title_zh")
            or row.get("summary"),
            "commercial_risk_zh": row.get("commercial_risk_zh")
            or row.get("limitation_zh")
            or row.get("limitation"),
            "as_of": row.get("as_of") or row.get("accessed"),
            "source_record_id": row.get("source_record_id"),
            "source_url": _source_url(row),
        }
        commercial_rows.append(normalized)
        if normalized["source_url"]:
            claims.append(
                _claim(
                    claim_id=f"CLM-COM-{_slug(normalized['compound_name'])}-{index:03d}",
                    claim_type="commercial_finding",
                    text=str(normalized["finding_zh"] or ""),
                    compound=str(normalized["compound_name"] or "whole_extract"),
                    rows=[row],
                    confidence="medium",
                )
            )

    technical_rows = [
        row
        for matrix in matrices.values()
        for row in matrix
    ]
    coverage_rows: list[dict[str, Any]] = []
    for row in searches:
        screened = _list(row.get("screened_function_ids"))
        signals = set(_list(row.get("signal_function_ids")))
        no_signals = set(_list(row.get("no_signal_function_ids")))
        for function_id in screened:
            coverage_rows.append(
                {
                    "compound_name": row.get("compound_name"),
                    "function_id": function_id,
                    "scan_result": (
                        "发现相关线索"
                        if function_id in signals
                        else "完成扫描但未发现合格线索"
                        if function_id in no_signals
                        else "已完成广泛扫描，待二次归类"
                    ),
                    "search_id": row.get("search_id"),
                    "search_run_id": row.get("search_run_id"),
                    "query": row.get("query"),
                    "searched_at": row.get("searched_at")
                    or row.get("date_searched"),
                    "follow_up_queries": row.get("follow_up_queries"),
                }
            )

    claim_fields = [
        "claim_id",
        "claim_type",
        "compound_name",
        "function_id",
        "claim_text_zh",
        "supporting_evidence_ids",
        "source_record_ids",
        "source_urls",
        "confidence",
    ]
    data_fields = list(key_data[0].keys()) if key_data else [
        "evidence_id",
        "compound_name",
        "function_id",
        "official_function_name",
        "source_title",
        "numeric_result",
        "source_url",
    ]
    commercial_fields = list(commercial_rows[0].keys()) if commercial_rows else [
        "commercial_id",
        "compound_name",
        "category",
        "supplier_or_company",
        "product_name",
        "specification",
        "purity",
        "pack_size",
        "price",
        "finding_zh",
        "as_of",
        "source_url",
    ]
    write_csv(outputs / "key_experimental_data.csv", key_data, data_fields)
    dump_json(outputs / "key_experimental_data.json", key_data)
    write_csv(outputs / "commercial_research.csv", commercial_rows, commercial_fields)
    dump_json(outputs / "commercial_research.json", commercial_rows)
    write_csv(outputs / "claim_evidence_map.csv", claims, claim_fields)
    dump_json(outputs / "claim_evidence_map.json", claims)
    attribution_fields = list(attribution_audit[0].keys()) if attribution_audit else [
        "compound_name",
        "study_id",
        "original_evidence_role",
        "corrected_evidence_role",
        "correction_reason",
        "still_counts_in_research_potential",
        "counts_as_direct_evidence",
        "misattributed_record_removed",
        "score_change",
        "source_url",
    ]
    write_csv(
        outputs / "evidence_attribution_audit.csv",
        attribution_audit,
        attribution_fields,
    )
    dump_json(outputs / "evidence_attribution_audit.json", attribution_audit)
    write_csv(
        outputs / "full_24_function_technical_appendix.csv",
        technical_rows,
        list(technical_rows[0].keys()) if technical_rows else [],
    )
    dump_json(outputs / "full_24_function_technical_appendix.json", technical_rows)
    if coverage_rows:
        write_csv(
            outputs / "research_relevance_scan.csv",
            coverage_rows,
            list(coverage_rows[0].keys()),
        )
    dump_json(outputs / "research_relevance_scan.json", coverage_rows)
    return {
        "claims": claims,
        "key_experimental_data": key_data,
        "commercial_research": commercial_rows,
        "research_relevance_scan": coverage_rows,
        "evidence_attribution_audit": attribution_audit,
        "counts": {
            "claims": len(claims),
            "key_experimental_data": len(key_data),
            "commercial_research": len(commercial_rows),
            "research_relevance_scan": len(coverage_rows),
            "evidence_attribution_audit": len(attribution_audit),
        },
    }
