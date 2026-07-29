from __future__ import annotations

from typing import Any


_DESIGNS: dict[str, dict[str, str]] = {
    "HF01": {
        "model": "环磷酰胺免疫抑制小鼠或经筛选的低免疫应答人群",
        "primary": "抗体应答、NK细胞活性、淋巴细胞亚群",
        "secondary": "细胞因子谱、脾指数和安全指标",
        "control": "经验证的免疫调节阳性对照",
    },
    "HF02": {
        "model": "与现有证据一致的氧化应激细胞模型，并以动物组织氧化损伤复核",
        "primary": "MDA、SOD、GSH和总抗氧化能力",
        "secondary": "ROS、DNA氧化损伤和暴露量",
        "control": "N-乙酰半胱氨酸",
    },
    "HF03": {
        "model": "与病理机制匹配的认知损伤动物模型",
        "primary": "Morris水迷宫、Y迷宫和新物体识别",
        "secondary": "海马组织学、突触蛋白和氧化应激；同步排除镇静及运动能力影响",
        "control": "多奈哌齐或与模型匹配的认知阳性药",
    },
    "HF06": {
        "model": "戊巴比妥睡眠协同模型并结合活动度监测",
        "primary": "睡眠潜伏期、睡眠时长和觉醒次数",
        "secondary": "自主活动、镇静混杂和昼夜节律指标",
        "control": "与模型匹配的睡眠阳性对照",
    },
    "HF07": {
        "model": "负重游泳或跑台疲劳动物模型",
        "primary": "力竭时间、血乳酸和尿素氮",
        "secondary": "肝糖原、肌糖原、肌损伤及暴露量",
        "control": "红景天提取物或经验证的抗疲劳阳性对照",
    },
    "HF09": {
        "model": "高脂饮食诱导肥胖动物模型",
        "primary": "体脂率、脂肪垫重量和体重增量",
        "secondary": "能量摄入、呼吸交换率、脂肪组织学和肝脂质",
        "control": "奥利司他",
    },
    "HF10": {
        "model": "去卵巢骨质疏松动物模型",
        "primary": "micro-CT、BMD和骨小梁参数",
        "secondary": "骨转换指标、组织形态计量和骨力学测试",
        "control": "阿仑膦酸钠或雌激素对照",
    },
    "HF15": {
        "model": "与现有证据匹配的饮食或结肠炎动物模型",
        "primary": "菌群组成、α/β多样性和短链脂肪酸",
        "secondary": "肠屏障、炎症指标、粪便代谢组及单体暴露",
        "control": "模型适用的益生元或标准治疗对照",
    },
    "HF18": {
        "model": "乙醇或吲哚美辛诱导胃黏膜损伤模型",
        "primary": "溃疡指数、黏膜损伤面积和组织学",
        "secondary": "黏液层、PGE2、炎症与氧化应激指标",
        "control": "奥美拉唑或硫糖铝",
    },
    "HF19": {
        "model": "高脂饮食诱导血脂异常动物模型",
        "primary": "TC、TG、LDL-C和HDL-C",
        "secondary": "肝脏脂质、粪便胆汁酸、脂肪酸氧化及药代暴露",
        "control": "阿托伐他汀",
    },
    "HF20": {
        "model": "饮食诱导胰岛素抵抗动物模型",
        "primary": "空腹血糖、OGTT、胰岛素和HOMA-IR",
        "secondary": "肝糖原、胰岛组织学和药代暴露",
        "control": "二甲双胍",
    },
    "HF21": {
        "model": "自发性高血压动物模型或经筛选的血压偏高人群",
        "primary": "收缩压、舒张压和动态血压",
        "secondary": "心率、血管反应、肾素-血管紧张素指标和安全性",
        "control": "氯沙坦或与研究阶段匹配的阳性对照",
    },
    "HF22": {
        "model": "按来源证据选择CCl4、对乙酰氨基酚或酒精性肝损伤模型，不与脂肪肝模型混用",
        "primary": "ALT、AST和肝组织学",
        "secondary": "氧化应激、炎症、坏死面积及药代暴露",
        "control": "N-乙酰半胱氨酸或与损伤类型匹配的阳性对照",
    },
    "HF23": {
        "model": "全身或局部电离辐射损伤动物模型",
        "primary": "存活率、微核率和DNA损伤",
        "secondary": "造血恢复、氧化应激和组织病理",
        "control": "氨磷汀",
    },
}


def build_experiment_design(
    *,
    candidate: str,
    function_id: str,
    function_name: str,
    highest_level: str,
    direct_count: int,
    extract_count: int,
    evidence_ids: list[str],
) -> dict[str, Any]:
    design = _DESIGNS.get(
        function_id,
        {
            "model": f"与“{function_name}”直接终点匹配的分阶段验证模型",
            "primary": f"{function_name}的预注册主要终点",
            "secondary": "暴露量、剂量反应、安全性及机制验证指标",
            "control": "与模型匹配的阳性对照",
        },
    )
    if direct_count:
        gap = "缺少独立复现、剂量反应和可比暴露数据"
        dose_basis = "以现有阳性剂量、暴露可达性和预实验耐受性共同确定低中高剂量"
    elif extract_count:
        gap = "只有提取物背景，尚未证明目标单体是效应贡献者"
        dose_basis = "按提取物中实测含量折算单体等效剂量，并设置单体、标准化提取物和成分去除/回补组"
    elif highest_level in {"cell", "biochemical", "network_pharmacology", "molecular_docking"}:
        gap = "证据停留在机制或细胞层面，缺少功能终点验证"
        dose_basis = "依据细胞有效浓度、细胞毒性窗口和可达暴露确定剂量"
    else:
        gap = "缺少可归属于目标单体的直接研究"
        dose_basis = "先做药代和耐受预实验，再确定覆盖预期暴露的剂量范围"
    minimum_group_design = (
        "至少包括正常组、模型组、阳性对照组、低中高剂量单体组；"
        "若存在提取物背景，再增加标准化提取物组；随机分组并盲法评价主要终点"
    )
    decision_rule = (
        f"只有在主要终点“{design['primary']}”出现预设方向、具有剂量反应，"
        "且不由摄食量、镇静或一般毒性解释时，才进入下一阶段"
    )
    summary = (
        f"{candidate}—{function_name}：采用{design['model']}；主要观察{design['primary']}，"
        f"以{design['control']}为阳性对照。{decision_rule}"
    )
    return {
        "candidate": candidate,
        "function": function_id,
        "function_name": function_name,
        "current_evidence_gap": gap,
        "recommended_model": design["model"],
        "primary_endpoints": design["primary"],
        "secondary_endpoints": design["secondary"],
        "positive_control": design["control"],
        "dose_basis": dose_basis,
        "minimum_group_design": minimum_group_design,
        "decision_rule": decision_rule,
        "supporting_evidence_ids": evidence_ids,
        "summary_zh": summary,
    }
