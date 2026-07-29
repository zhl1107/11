# QMarker Research Skill v1.7.3

## Report Deduplication and Evidence Attribution Fix

Version 1.7.3 retains the compound-by-compound 24-function relevance scan and
adds strict compound/extract/review evidence attribution, report deduplication,
progressive HTML disclosure, and function-specific experiment designs. Version
1.7.2 added a compound-by-compound 24-function relevance scan followed
by signal-driven deep searches. Reports now foreground distinct research
decisions, concrete experimental data extracted from full text, abstracts and
patents, and a clickable claim-to-evidence graph. No-result and incomplete
cells are hidden from the main narrative by default and remain available in
the complete technical appendix.

Commercial research is again a required evidence module. Compound standards,
extract products, suppliers, specifications, purity, public prices, patents,
raw-material markets and official quality standards are stored with dates and
source links. The interactive report uses Chinese display fields and measures
the actually rendered visible-English ratio instead of merely scanning source
code.

## Research Potential Reframing

The primary output is now an auditable assessment of each candidate compound's
research potential across the fixed 24 health functions. Research potential is
scored independently from claim readiness, regulation, safety, Q-marker
suitability, commercialization, batch content, and economics.

Each compound×function cell reports a five-level human-facing potential
judgement, a 0–10 score, evidence stage and consistency, compound/extract/
mechanism support boundaries, positive/null/negative/contradictory counts,
uncertainties, sources, and the next recommended experiment.

The workflow produces three separate rankings:

1. `research_potential_ranking` for scientific opportunity;
2. `qmarker_suitability_ranking` for quality-marker use;
3. `product_development_readiness_ranking` for product, regulatory, safety,
   scale-up, commercial, and cost readiness.

Missing product-development evidence never clears research potential and never
creates a default research `stop` recommendation.

## v1.6 的联网审计与研究边界（继续保留）

QMarker Research Skill 用于把“植物/提取物 + 已有实验资料”转化为可审阅的质量标志物研究项目。Codex负责实时联网检索并打开论文、数据库、政府官网、企业官网和专利页面；Python只负责可重复的清洗、去重、证据审计、评分、排序、路线门控、标志物选择、物料衡算和报告生成。

真实项目必须先执行 `qmarker web-check --project <项目目录>`。如果没有确认实时联网能力，流程会写出 `research_status: blocked_no_live_web_access` 并停止候选发现、功能调研、法规、市场、价格和成本来源调研。已有本地文件仍可检查，但不能被描述为完整联网研究，也不能用模型记忆补齐缺失来源。

`web-check`每次运行都会生成新的随机 `verification_nonce` 和 `run_id`，默认两小时有效。Codex必须在当前会话实际打开学术、数据库、政府、专利和企业实质页面后，写回同一组nonce、run ID、有效期及页面元数据。仓库中历史保存的联网状态、过期证明或不同run ID都不能授权新的真实调研。

项目支持三种明确运行模式：

- `live_research_mode`：允许在当前有效联网证明下新增真实证据；
- `frozen_evidence_recompute_mode`：允许离线重新评分、计算成本和生成报告，但只能使用已经冻结且带来源的证据，报告会标注 `derived_from_frozen_evidence` 和原始研究截止日期；
- `synthetic_fixture_mode`：仅用于离线测试和演示，不代表真实联网调研。

v1.6新增了研究持久化和多项目管理。每个项目都有不可变的 `project_id`，并登记在用户目录的 `~/.qmarker/projects.json`。搜索不再只保存一行摘要：每次查询、每条返回结果、纳入/排除决定、排除原因、打开后的来源记录及其最终证据去向分别保存到 `search_runs.jsonl`、`search_results.jsonl` 和 `source_records.jsonl`。正式证据通过 `search_run_id`、`result_id` 和 `source_record_id` 反向追踪到具体检索。

每次有效联网验证会追加到 `web_access_attestations.jsonl`，每次搜索绑定实际使用的 `web_run_id`。历史搜索按当时的联网证明审计，不会因后来创建新证明而失效；过期证明只是不再允许新增搜索，不会抹掉其有效期内已经完成的历史检索。

每次项目CLI运行都会生成 `outputs/runs/<run_id>/run_manifest.json`，记录命令、版本、输入和配置哈希、创建/修改文件、导入记录以及错误。`qmarker project resume`依据这些运行记录、已有输出和任务队列恢复到下一阶段，不重复已完成任务。

科研活性、保健食品功能市场匹配、保健食品主排序、保健食品路线和主功效标志物严格限定在用户指定的24项保健食品功能。候选发现仍覆盖植物的主要成分，不会因功能范围而漏掉化学成分；但范围外的抗炎、抗菌、抗肿瘤或神经保护等宽泛活性，只有在明确连接到某一项允许功能时才能作为辅助机制，不能独立得分。基础商业可行性和化妆品商业潜力单独计算，不会因为缺少24项功能证据而自动归零。每个候选都会生成完整的24项功能匹配矩阵。

24项调研分阶段执行：先做身份、存在性、含量和工艺预筛，再做植物/提取物层面的24项快速筛查；只对 `screening_top_m` 内或已有可信线索的候选做完整24项深度调研，最后仅对 `deep_research_top_n` 做逐研究审计。未进入深度调研的功能保持“尚未调研”，不会被伪装成阴性结果。

功能证据明确区分单体、植物提取物和标准化提取物。只有证据对象、直接性、证据角色、研究层级、功能终点和来源全部通过门槛时，功能才可判为 `true`。机制、分子对接、网络药理学、细胞机制和间接外推只能形成研究线索；植物提取物结果不能直接归因于某个单体，单体结果也不能自动证明复杂提取物。

离线演示项目使用明确标记为 `synthetic_fixture` 的合成数据，可在CI中运行，但最终状态为 `synthetic_fixture_not_live_research`，不会伪装成真实调研完成。

### 面向科研人员的交互式HTML

交互式HTML使用独立的人类阅读层，不显示Markdown原文、内部字段名、序列化字典或未翻译的状态值。页面首先汇报固定24项保健食品功能：每项功能都可展开查看候选成分的匹配状态、证据等级、直接证据数量、机制、局限和来源。候选详情默认打开24项功能矩阵，再按需查看逐研究证据、身份与含量、商业资料、风险和独立审判。

成本资料不足时，页面不会罗列程序变量或输出虚假单位成本，而是按“原料与规格、提取工艺、产能、人工、溶剂、能源、检测包装与环保”等业务类别说明还需补充什么、为什么重要。页面中的筛选和展开只用于导航与审阅，不会提高证据等级；没有来源或尚未调研的信息仍明确显示为信息不足。

一个供 Codex 使用的植物与植物提取物质量标志物（Q-Marker）深度调研 Skill。

它面向植物提取物研发人员、天然产物研究人员、质量研究人员和产品开发团队。用户只需提供植物名称、使用部位、提取方式，以及手头已有的成分、组学、工艺或成本资料，Codex 就可以按照一套可审计的工作流完成候选成分发现、证据调研、评分排序、商业路线判断、标准化提取物设计和初步生产成本测算。

这个 Skill 的目标不是替代药理、毒理、法规或工程专家，而是把项目早期分散且耗时的资料检索、证据整理和预可行性分析变成一套可复核、可继续迭代的研究底稿。

## 它能做什么

QMarker Research Skill 可以从很少的项目信息开始，逐步完成：

1. **建立候选成分池**：整合用户提供或实验检出的成分，并检索目标植物、目标部位、相近提取方式、药典或标准、数据库和文献中可能遗漏的成分。
2. **规范化成分身份**：整理名称、别名、CAS、PubChem、分子式和化学类别，合并重复成分，对无法唯一确认的身份标记为 `needs_review`。
3. **整理含量证据**：区分原植物、目标部位、提取物和项目实测含量，保留检测方法、提取方法、单位、来源及可信度。
4. **开展科研调研**：逐项研究活性、机制、靶点、细胞、动物、人体或临床、安全性、提取检测工艺和研究空白。
5. **开展商业调研**：整理应用场景、产品形式、竞品、替代成分、企业、专利、供应链、可追溯价格和商业化难点。
6. **证据驱动评分与排序**：区分自动证据评分、人工专家调整、最终得分和证据置信度，不用功效研究数量替代安全性或法规准备度。
7. **连续完成 Top 1 至 Top N 调研**：按排名建立队列，逐个生成成分档案；报告未通过完整性和引用检查时进入 `needs_review`，不会被错误标记为完成。
8. **判断产品路线**：使用 `true / false / unknown` 三态门控评估中国保健食品、化妆品或科研储备路线；法规尚未核查时不会自动回退到化妆品。
9. **设计标准化提取物**：分别选择主功效标志物、辅助质量标志物、身份鉴别标志物和必要的安全控制指标，而不是简单复制综合排名。
10. **测算 1000 kg 初步生产成本**：计算原料需求、批次数、设备、人工、溶剂、能源和其他成本，提供保守、基准和乐观三种情景，并检查物料守恒及目标规格可实现性。
11. **生成完整项目报告**：输出可审阅的 Markdown、CSV、JSON、XLSX、DOCX，以及可选的交互式 HTML 和 SVG 图表。

## 它如何工作

本项目把“研究判断”和“确定性计算”明确分开：

- **Codex 负责真实调研**：制定检索计划，联网搜索并打开原始来源，阅读论文、数据库、官方法规、专利、企业和价格资料，再把逐条证据写入结构化文件。
- **Python 负责确定性处理**：完成输入检查、列名映射、名称规范化、去重、证据审计、评分、排序、路线门控、任务队列、物料衡算、成本计算和报告打包。

命令行程序本身不会假装已经联网检索。搜索结果摘要不能直接作为正式证据；没有找到或无法验证的信息会被保留为 `information_missing`、`not_researched` 或 `searched_no_eligible_evidence`。

## 适合怎样调用

在 Codex 中可以直接提出类似请求：

> 使用 QMarker Research Skill 分析某植物根部的 70% 乙醇提取物。请自动发现候选成分，补充遗漏成分，筛选相关活性和疾病方向，按照排名深入分析 Top 5，并评估保健食品、化妆品、标准化提取物设计和 1000 kg 初步生产成本。所有关键结论请在正文中紧跟主要参考来源，不要编造缺失数据。

如果资料不完整，Skill 会先检查现有输入并列出信息缺口，然后在可以诚实推进的范围内继续工作，不要求用户预先手工填写全部中间证据表。

## 支持的输入

最低只需要：

- 植物或植物提取物名称；
- 使用部位；
- 提取方式。

还可以提供：

- 明确的化合物清单；
- 成分含量表；
- 处理后的代谢组结果；
- 处理后的转录组、通路或富集结果；
- 提取工艺参数；
- 原料、设备、人工、能源、检测、包装和环保成本资料。

支持 CSV、Excel、JSON、JSONL、YAML 和 Markdown。v1 不处理 FASTQ、mzML、原始质谱文件或厂商仪器原始数据；遇到这类文件时会要求先提供处理后的结果表。

最小项目配置示例：

```yaml
project_id: PRJ-20260728-XXXX
project_name: 某植物根部提取物研究
created_at: 2026-07-28T10:00:00+08:00
updated_at: 2026-07-28T10:00:00+08:00
project_status: created
current_stage: created
research_mode: live_research_mode
research_cutoff_date:
plant:
  name: 植物接受名
  synonyms: [植物同义名]
  part: root
  extraction_method: 70% ethanol
input_files: {}
```

## 主要输出

运行后会在项目的 `outputs/` 目录中生成研究底稿和报告，主要包括：

- `data_quality_report.md`：输入质量、缺失信息和可用性检查；
- `candidate_sources.csv`：候选成分与每条来源的对应关系；
- `candidate_pool.csv`：标准化、去重后的候选成分池；
- `candidate_ranking.xlsx`：证据评分、置信度、推荐和排名；
- `study_evidence.csv`、`commercial_evidence.csv`、`search_log.csv`：逐研究、逐商业观察和检索记录；
- `inputs/search_runs.jsonl`、`search_results.jsonl`、`source_records.jsonl`：逐次查询、逐条结果和正式来源台账；
- `inputs/web_access_attestations.jsonl`：不可变的历史联网证明；
- `task_queue.json`：Top N 连续调研状态和恢复信息；
- `runs/<run_id>/run_manifest.json`：每次CLI运行的输入、配置、文件变化和错误记录；
- `compounds/`：每个成分的身份、含量、科研、商业、风险、审判和验证文件；
- `product_route_report.md`：保健食品、化妆品或其他路线的三态判断；
- `standardized_extract_specification.xlsx`：标志物组合和标准化提取物建议；
- `mass_balance.xlsx`、`cost_model.xlsx`、`economics.json`：物料衡算、三情景成本和估算等级；
- `final_judgement.md/json`：独立 red-team 审判和最终建议；
- `final_project_report.md/docx`：完整项目报告；
- `interactive_report.html` 和 SVG 图表：可选的可视化审阅入口。

科研和商业报告中的关键陈述应在对应句子或段落后直接标注主要来源，而不是只在文末堆放参考文献，便于科研人员逐条审阅。

## 安装

### Windows PowerShell

```powershell
cd qmarker-research-skill
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
$target = Join-Path $env:USERPROFILE ".codex\skills\qmarker-research-skill"
New-Item -ItemType Junction -Path $target -Target (Resolve-Path ".")
```

### macOS / Linux

使用 `.venv/bin/python` 安装，并把项目目录软链接到：

```text
${CODEX_HOME:-$HOME/.codex}/skills/qmarker-research-skill
```

完成后刷新 Codex 的 Skill 发现。核心 CSV、JSON、Markdown、XLSX 和 DOCX 输出只依赖 `pyproject.toml` 声明的 Python 包；Excel 使用 `openpyxl` 生成，不依赖 Node 或 Codex 内部运行时。

## 运行演示项目

```bash
qmarker all --project examples/demo_project
```

演示项目包含 8 个虚构候选成分，以及合成的证据、价格、工艺和组织信息。它只用于验证离线确定性工作流，不代表已经完成真实联网研究，也不能把演示数据复用为真实项目证据。

## 核心命令

```bash
qmarker project create --path <项目目录> --name "项目名称" --plant-name "植物名" --plant-part "部位" --extraction-method "提取方式"
qmarker project list
qmarker project status --project <项目目录>
qmarker project validate --project <项目目录>
qmarker project freeze --project <项目目录>
qmarker project archive --project <项目目录>
qmarker project clone --project <项目目录> --target <新项目目录>
qmarker project reuse-source --project <目标项目> --from-project <来源项目> --source-record-id <来源记录ID> --plant-review "<复核>" --plant-part-review "<复核>" --extraction-review "<复核>" --evidence-object-review "<复核>" --function-review "<复核>" --directness-review "<复核>" --cutoff-review "<复核>"
qmarker project resume --project <项目目录>
qmarker inspect --project <项目目录>
qmarker web-check --project <项目目录>
qmarker discovery-plan --project <项目目录>
qmarker import-discovery --project <项目目录> --file <候选检索结果>
qmarker discover --project <项目目录>
qmarker research-plan --project <项目目录> --compound "成分名称"
qmarker import-research --project <项目目录> --kind study_evidence --file <证据文件>
qmarker import-research --project <项目目录> --kind search_bundle --file <完整检索台账文件>
qmarker evidence --project <项目目录>
qmarker score --project <项目目录>
qmarker next-task --project <项目目录>
qmarker research --project <项目目录> --top-n 5
qmarker resume --project <项目目录>
qmarker route --project <项目目录>
qmarker economics --project <项目目录>
qmarker report --project <项目目录>
qmarker all --project <项目目录>
```

真实项目不是简单执行一次 `qmarker all` 就自动完成联网调研。Codex 会按照 `SKILL.md` 依次执行候选发现计划、打开来源、写回证据、运行审计、研究 Top N、验证成分报告，最后再生成完整项目报告。

### 冻结、恢复与旧项目迁移

- `qmarker project freeze`生成 `inputs/frozen_evidence_manifest.json`，保存证据文件、关键配置和检索台账的SHA-256。冻结后只允许离线复算；任一受保护文件变化都会阻止继续生成结论。
- `qmarker project resume`会把中断时遗留的 `running` 任务转为 `needs_review`，保留已完成任务，再给出下一条应执行的命令。
- `qmarker project validate`会迁移旧版 `search_log.csv`、`web_access_status.json` 和 `task_queue.json`。原文件先复制到 `outputs/migrations/originals/`，迁移报告写入 `outputs/migration_report.*`。旧日志无法恢复逐条结果时会标为 `legacy_summary_only` 和 `legacy_information_missing`，不会伪造历史搜索结果。
- `qmarker project clone`只复制项目结构和配置，创建新的项目ID；证据和检索台账不会直接复制。跨项目来源必须重新审查，不能自动成为新项目的直接证据。
- `projects/*/inputs/` 下的大型检索台账和冻结清单默认不提交到Git；它们仍保存在本地项目中。需要团队共享时，应使用受控的数据包或Release，并注意企业报价、许可文献和个人信息的访问权限。

## 关键证据与决策原则

- 当前项目实测证据优先于外部文献；同植物、同部位和相近工艺优先于其他部位或近缘植物。
- 相对峰面积不能当作真实质量含量，原植物含量不能直接当作提取物含量。
- 近缘植物成分只能作为待验证候选，不能当作目标植物直接证据。
- 分子对接、网络药理学和数据库预测只能作为低等级支持。
- 功效研究不能提高安全准备度；安全评分只使用食用历史、毒性、遗传毒性、不良事件、刺激致敏、暴露剂量和安全边界等证据。
- 法规状态不明时输出 `regulatory_review_required`，不会把“尚未核查”误判为“不适合保健食品”。
- 综合得分与证据置信度分开；资料少不会直接等于“没有价值”，但会限制推荐等级。
- red-team 审判可以因身份不明、安全风险、法规不成立、含量不可验证、标准化失败、物料守恒失败或商业数据不可追溯而推翻高评分。
- 全局法规配置只说明评价框架的来源和日期，不会给所有候选自动增加法规分；候选法规分必须来自候选层面的可追溯证据。
- 区分“含近缘物种证据”和“只有近缘物种证据”；只有后者会限制评分、标志物选择和 red-team 结论。
- `user_provided` 只表示用户希望分析，不能证明目标植物中存在该成分；CAS 或 PubChem 也不能替代可追溯标准品证据。
- 批间稳定性按可比批次的均值、标准差和 CV 判断，主功效标志物必须与最终产品路线和目标功能一致。
- 最终项目结论由项目级 red-team 综合候选、路线、标志物、物料守恒、成本等级及安全法规风险后独立产生。
- 成本结果分为 `decision_grade`、`pre_feasibility_estimate` 和 `information_insufficient`；关键参数缺失时不输出虚假精确的单位成本。

## 当前 v1 的边界

- 不包含独立 Agent 框架、Web 前端、云数据库或付费数据库自动登录。
- 不处理原始组学和仪器数据，不替代正式的生物信息学或分析化学数据处理流程。
- 不提供正式 FTO 法律意见、注册申报结论、毒理学专家意见、完整工厂工程设计或投资级财务模型。
- 法规、企业、专利、价格和市场事实只对记录的来源及检索日期负责，需要在项目更新时重新核查。
- 自动证据评价是透明的早期筛选工具，不等同于 GRADE、Cochrane 风险偏倚评价或正式系统综述。
- `decision_grade` 成本结论要求关键参数主要来自实测、中试、供应商报价和真实当地价格；普通用户假设仍属于预可行性估算。

## 开发与测试

```bash
python -m pip install -e ".[test]"
pytest
qmarker --help
```

项目采用 [MIT License](LICENSE) 开源。
