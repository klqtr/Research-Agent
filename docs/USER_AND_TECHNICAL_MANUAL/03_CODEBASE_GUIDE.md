# 03 · 代码库逐文件指南

先从应用入口读起，再沿调用方向阅读。函数清单来自当前 Python AST，行号对应本工作区，修改代码后应重新核对。脚本可能在顶层执行，阅读时不要把导入脚本当成安全探测。

## 目录与顶层文件

| 路径 | 责任与影响 |
|---|---|
| src/、src/web/ | 运行应用和页面资源。后端、原件访问及页面事件都来自这里。 |
| tests/、scripts/ | 前者保存回归与契约，后者负责启动、采样、评测、生成报告或维护。删除会影响验证或复现。 |
| docs/、reports/、output/ | 设计和规则、报告与截图、可提交的历史 PDF 等，应用运行不依赖这些报告。 |
| data/ | 文库 DB、外部 PDF、评测题目、OCR 语言包。外部资料和本地库不能靠公开代码仓库自动恢复。 |
| experiments/ | 原始 JSON/JSONL/XML、运行摘要和 LATEST 指针。它们是结果证据，勿覆盖。 |
| tmp/、checkpoints/ | 本地测试、备份和审计产物，内容混合。 |
| .venv/、.pytest_cache/、.git/ | 本机解释器环境、测试缓存、版本控制元数据。 |
| README.md、RUN_LOG.md、NIGHT_PROGRESS.md、NEXT_STEPS.md、MORNING_REPORT.md、PHASE2_PROGRESS.md、PHASE2_FINAL_REPORT.md | 入口、进度和交接材料。按时间读取历史结论。 |
| requirements.txt、requirements-dev.txt、requirements-lock.txt、requirements-report.txt | 运行、测试、精确环境记录、可选报告依赖。 |
| .env.example、.env | 前者是配置样例，后者是忽略的本机配置，可包含凭据。 |
| pytest.ini、Dockerfile、.dockerignore | 测试发现与临时目录、镜像入口、构建上下文排除规则。 |
| .gitignore、.gitattributes、LICENSE | 忽略规则、Git 文本属性与许可证。 |

## Python 运行模块

调用边来自项目内部静态导入，动态、同文件和 HTTP 调用结合每段说明与[调用链](08_CODE_TRACE.md)阅读。

### [src/__init__.py](../../src/__init__.py)

标识 Python 包，供 src.app 等导入；无运行初始化。

- 内部依赖 无显式源码导入。
- 静态调用方 见应用入口、包加载或间接调用。

### [src/agent.py](../../src/agent.py)

旧 /api/ask 的直接检索、可选模型生成与引用关卡。返回证据和模式。删除会影响兼容 API 及部分评测。

- 内部依赖 [src/evidence_verifier.py](../../src/evidence_verifier.py)、[src/model.py](../../src/model.py)、[src/retrieval.py](../../src/retrieval.py)、[src/versions.py](../../src/versions.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[src/planner.py](../../src/planner.py)、[scripts/evaluate.py](../../scripts/evaluate.py)。

- [`answer`](../../src/agent.py#L11) · `question, papers, settings, strategy='fusion', diversify=True, use_model=False`

### [src/app.py](../../src/app.py)

ASGI 装配层。HTTP 请求→参数校验、库查找和业务调用→JSON/PDF/PNG/CSV。Uvicorn、浏览器及 TestClient 使用。移除会失去服务入口与静态挂载。

- 内部依赖 [src/agent.py](../../src/agent.py)、[src/config.py](../../src/config.py)、[src/model.py](../../src/model.py)、[src/model_budget.py](../../src/model_budget.py)、[src/page_analysis.py](../../src/page_analysis.py)、[src/parsing.py](../../src/parsing.py)、[src/planner.py](../../src/planner.py)、[src/references.py](../../src/references.py)、[src/research_agent.py](../../src/research_agent.py)、[src/research_map.py](../../src/research_map.py)、[src/store.py](../../src/store.py)、[src/tools.py](../../src/tools.py)、[src/tracking.py](../../src/tracking.py)、[src/translation.py](../../src/translation.py)、[src/versions.py](../../src/versions.py)。
- 静态调用方 [scripts/phase2_demo_probe.py](../../scripts/phase2_demo_probe.py)、[tests/test_core.py](../../tests/test_core.py)、[tests/test_extended_api.py](../../tests/test_extended_api.py)、[tests/test_page_analysis.py](../../tests/test_page_analysis.py)、[tests/test_phase2_api.py](../../tests/test_phase2_api.py)、[tests/test_tracking.py](../../tests/test_tracking.py)。

- [`create_app`](../../src/app.py#L32) · `settings=None`

### [src/arxiv_metadata.py](../../src/arxiv_metadata.py)

解析公开 Atom 元数据与批量抓取指定标识；供元数据扩展脚本。版本误配会污染来源。

- 内部依赖 无显式源码导入。
- 静态调用方 [scripts/enrich_metadata.py](../../scripts/enrich_metadata.py)、[scripts/fetch_phase2_papers.py](../../scripts/fetch_phase2_papers.py)、[scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py)、[tests/test_reference_discovery.py](../../tests/test_reference_discovery.py)。

- [`parse_metadata`](../../src/arxiv_metadata.py#L9) · `raw`
- [`fetch_metadata`](../../src/arxiv_metadata.py#L35) · `identifiers`

### [src/citation_graph.py](../../src/citation_graph.py)

论文列表→家族图、引用锚点及 PageRank，供 tools/图谱 API。标识匹配和标题边界影响图边误配；方向影响排名。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/tools.py](../../src/tools.py)、[scripts/evaluate_graph.py](../../scripts/evaluate_graph.py)、[tests/test_citation_graph.py](../../tests/test_citation_graph.py)。

- [`compact`](../../src/citation_graph.py#L7) · `text`
- [`complete_title_match`](../../src/citation_graph.py#L11) · `title, reference, needle=None, haystack=None`
- [`numeric_citation_counts`](../../src/citation_graph.py#L30) · `paper`
- [`year_metadata`](../../src/citation_graph.py#L41) · `paper`
- [`build_graph`](../../src/citation_graph.py#L53) · `papers`

### [src/config.py](../../src/config.py)

从 .env 与进程环境装配 Settings。load_local_env 用 setdefault，进程环境优先；返回的 Settings 给应用、解析器、Agent 和脚本。修改默认值会改变路径、模型权限与预算。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/app.py](../../src/app.py)、[scripts/enrich_metadata.py](../../scripts/enrich_metadata.py)、[scripts/evaluate.py](../../scripts/evaluate.py)、[scripts/evaluate_graph.py](../../scripts/evaluate_graph.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/expand_references.py](../../scripts/expand_references.py)、[scripts/import_papers.py](../../scripts/import_papers.py)、[scripts/phase2_corpus.py](../../scripts/phase2_corpus.py)、[scripts/phase2_demo_probe.py](../../scripts/phase2_demo_probe.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)、[scripts/prepare_graph_review.py](../../scripts/prepare_graph_review.py)、[scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py)、[scripts/robustness.py](../../scripts/robustness.py)、[scripts/scan_real_sample.py](../../scripts/scan_real_sample.py)、[tests/test_core.py](../../tests/test_core.py)、[tests/test_extended_api.py](../../tests/test_extended_api.py)、[tests/test_model_contract.py](../../tests/test_model_contract.py)、[tests/test_native_tools.py](../../tests/test_native_tools.py)、[tests/test_page_analysis.py](../../tests/test_page_analysis.py)、[tests/test_phase2_agent.py](../../tests/test_phase2_agent.py)、[tests/test_phase2_api.py](../../tests/test_phase2_api.py)、[tests/test_phase2_model.py](../../tests/test_phase2_model.py)、[tests/test_planner.py](../../tests/test_planner.py)、[tests/test_tracking.py](../../tests/test_tracking.py)。

- [`load_local_env`](../../src/config.py#L7)
- [`Settings`](../../src/config.py#L23)

### [src/evidence_verifier.py](../../src/evidence_verifier.py)

输入结构化断言和证据，输出通过项、拒绝项、支持状态。主 Agent 和兼容问答使用。放宽规则会改变可发布内容。

- 内部依赖 [src/retrieval.py](../../src/retrieval.py)。
- 静态调用方 [src/agent.py](../../src/agent.py)、[src/research_agent.py](../../src/research_agent.py)、[src/versions.py](../../src/versions.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)、[tests/test_phase2_evidence.py](../../tests/test_phase2_evidence.py)。

- [`normalized`](../../src/evidence_verifier.py#L14) · `text`
- [`quantities`](../../src/evidence_verifier.py#L18) · `text`
- [`verify_claims`](../../src/evidence_verifier.py#L28) · `payload, evidence`

### [src/hierarchy.py](../../src/hierarchy.py)

将标题文本映射为级别、将标题序列组成父子树；解析器调用。改动影响目录展示和定位，不改变原件。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/parsing.py](../../src/parsing.py)、[tests/test_page_analysis.py](../../tests/test_page_analysis.py)。

- [`heading_level`](../../src/hierarchy.py#L5) · `title`
- [`build_tree`](../../src/hierarchy.py#L10) · `headings`

### [src/model.py](../../src/model.py)

封装端点校验、健康、原生工具和 JSON 请求，输入消息或 Prompt，输出响应和用量；Agent、翻译与旧规划使用。更换协议需保持调用 ID 及错误语义。

- 内部依赖 [src/model_budget.py](../../src/model_budget.py)。
- 静态调用方 [src/agent.py](../../src/agent.py)、[src/app.py](../../src/app.py)、[src/research_agent.py](../../src/research_agent.py)、[src/translation.py](../../src/translation.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[tests/test_core.py](../../tests/test_core.py)、[tests/test_model_contract.py](../../tests/test_model_contract.py)、[tests/test_native_tools.py](../../tests/test_native_tools.py)、[tests/test_phase2_model.py](../../tests/test_phase2_model.py)。

- [`ModelUnavailable`](../../src/model.py#L19)
- [`ModelCapabilityUnsupported`](../../src/model.py#L23)
- [`ModelClient`](../../src/model.py#L27)
- [`ModelClient.__init__`](../../src/model.py#L28) · `self, settings, group_id=None`
- [`ModelClient._validate_endpoint`](../../src/model.py#L33) · `self`
- [`ModelClient.accounting`](../../src/model.py#L48) · `self`
- [`ModelClient._http_options`](../../src/model.py#L51) · `self`
- [`ModelClient.chat`](../../src/model.py#L60) · `self, messages, tools=None, json_mode=True, max_tokens=None`
- [`ModelClient.health`](../../src/model.py#L76) · `self`
- [`ModelClient.probe_capabilities`](../../src/model.py#L89) · `self`
- [`ModelClient.complete`](../../src/model.py#L110) · `self, prompt, system=SYSTEM, json_mode=True`
- [`ModelClient._request`](../../src/model.py#L133) · `self, body`
- [`ModelClient.plan_native`](../../src/model.py#L184) · `self, objective`
- [`ModelClient.finish_native`](../../src/model.py#L213) · `self, objective, plan, outputs`

### [src/model_budget.py](../../src/model_budget.py)

请求前计算并事务预留，完成时写状态和供应商用量；ModelClient 及状态 API 使用。换路径或删库会破坏累计记账。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/app.py](../../src/app.py)、[src/model.py](../../src/model.py)、[tests/test_phase2_model.py](../../tests/test_phase2_model.py)。

- [`BudgetExceeded`](../../src/model_budget.py#L12)
- [`ModelBudget`](../../src/model_budget.py#L16)
- [`ModelBudget.__init__`](../../src/model_budget.py#L17) · `self, settings, group_id=None`
- [`ModelBudget.connect`](../../src/model_budget.py#L32) · `self`
- [`ModelBudget.reserve`](../../src/model_budget.py#L35) · `self, body`
- [`ModelBudget.finish`](../../src/model_budget.py#L61) · `self, identifier, status, usage=None`
- [`ModelBudget.snapshot`](../../src/model_budget.py#L65) · `self`

### [src/page_analysis.py](../../src/page_analysis.py)

将单页版式还原为表格、图形、公式候选；提供缓存和安全 CSV 序列化。阅读器 API 调用。改动会影响页内框、结构结果和导出。

- 内部依赖 [src/parsing.py](../../src/parsing.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[scripts/evaluate_page_structure.py](../../scripts/evaluate_page_structure.py)、[tests/test_page_analysis.py](../../tests/test_page_analysis.py)。

- [`text_lines`](../../src/page_analysis.py#L20) · `block`
- [`cell_like`](../../src/page_analysis.py#L32) · `block`
- [`table_neighbours`](../../src/page_analysis.py#L43) · `caption, blocks`
- [`layout_rows`](../../src/page_analysis.py#L88) · `blocks`
- [`analyze_page`](../../src/page_analysis.py#L118) · `pdf_path: Path, page_number: int`
- [`cached_analysis`](../../src/page_analysis.py#L167) · `root, paper_id, page_number, refresh=False`
- [`table_csv`](../../src/page_analysis.py#L192) · `table`

### [src/parsing.py](../../src/parsing.py)

接收 PDF 字节和 Settings，输出文献字典、页和块；duplicates 接收候选与已有论文，输出重复候选。上传、arXiv 导入和离线脚本共用。变更切块会影响历史锚点。

- 内部依赖 [src/hierarchy.py](../../src/hierarchy.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[src/page_analysis.py](../../src/page_analysis.py)、[src/retrieval.py](../../src/retrieval.py)、[src/tools.py](../../src/tools.py)、[scripts/evaluate.py](../../scripts/evaluate.py)、[scripts/expand_references.py](../../scripts/expand_references.py)、[scripts/import_papers.py](../../scripts/import_papers.py)、[scripts/phase2_corpus.py](../../scripts/phase2_corpus.py)、[scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py)、[scripts/robustness.py](../../scripts/robustness.py)、[scripts/scan_real_sample.py](../../scripts/scan_real_sample.py)、[tests/test_core.py](../../tests/test_core.py)、[tests/test_page_analysis.py](../../tests/test_page_analysis.py)。

- [`normalize`](../../src/parsing.py#L9) · `text`
- [`tokens`](../../src/parsing.py#L13) · `text`
- [`shingles`](../../src/parsing.py#L21) · `text`
- [`similarity`](../../src/parsing.py#L26) · `a, b`
- [`parse_pdf`](../../src/parsing.py#L31) · `raw, filename, settings`
- [`duplicates`](../../src/parsing.py#L140) · `candidate, papers`

### [src/planner.py](../../src/planner.py)

旧 /api/workflow 的受限计划和兼容编排。输入目标、语料和开关，输出确定性工具结果或委托主 Agent。删除影响兼容调用者。

- 内部依赖 [src/agent.py](../../src/agent.py)、[src/research_agent.py](../../src/research_agent.py)、[src/tools.py](../../src/tools.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[tests/test_native_tools.py](../../tests/test_native_tools.py)、[tests/test_planner.py](../../tests/test_planner.py)。

- [`validate_plan`](../../src/planner.py#L16) · `payload`
- [`workflow`](../../src/planner.py#L28) · `objective, papers, settings, use_model=False`

### [src/qa_metrics.py](../../src/qa_metrics.py)

读取运行记录和人工标签，汇总指标并提供 Wilson 区间；评分脚本调用。分母为零或无标注时避免伪造分数。

- 内部依赖 无显式源码导入。
- 静态调用方 [scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/score_phase2_qa.py](../../scripts/score_phase2_qa.py)、[tests/test_phase2_metrics.py](../../tests/test_phase2_metrics.py)。

- [`wilson`](../../src/qa_metrics.py#L6) · `successes, total, z=1.96`
- [`summarize`](../../src/qa_metrics.py#L14) · `records, annotations=None`

### [src/references.py](../../src/references.py)

从已有参考文献提取 arXiv 候选、计数及页块锚点；API 和扩展脚本调用。输出是检索线索。

- 内部依赖 [src/tools.py](../../src/tools.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[scripts/expand_references.py](../../scripts/expand_references.py)、[tests/test_reference_discovery.py](../../tests/test_reference_discovery.py)。

- [`reference_candidates`](../../src/references.py#L9) · `papers`

### [src/research_agent.py](../../src/research_agent.py)

工具注册、参数模式、白名单执行、有界循环、证据汇总、修复和降级。输入问题、语料、模型与版本选项；输出模式、运行 ID、轨迹、引文和用量。主路由、兼容层和评测调用。

- 内部依赖 [src/evidence_verifier.py](../../src/evidence_verifier.py)、[src/model.py](../../src/model.py)、[src/research_intent.py](../../src/research_intent.py)、[src/retrieval.py](../../src/retrieval.py)、[src/run_state.py](../../src/run_state.py)、[src/tools.py](../../src/tools.py)、[src/versions.py](../../src/versions.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[src/planner.py](../../src/planner.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)、[tests/test_phase2_agent.py](../../tests/test_phase2_agent.py)。

- [`ToolArgs`](../../src/research_agent.py#L18)
- [`RetrieveArgs`](../../src/research_agent.py#L22)
- [`SearchArgs`](../../src/research_agent.py#L28)
- [`VersionArgs`](../../src/research_agent.py#L32)
- [`tool_schemas`](../../src/research_agent.py#L44) · `allow_network=False`
- [`execute_tool`](../../src/research_agent.py#L48) · `name, arguments, objective, papers, all_papers, settings, allow_network=False, facet_rerank=True`
- [`compact_tool_output`](../../src/research_agent.py#L78) · `name, value`
- [`ResearchAgent`](../../src/research_agent.py#L86)
- [`ResearchAgent.__init__`](../../src/research_agent.py#L87) · `self, settings`
- [`ResearchAgent._save`](../../src/research_agent.py#L90) · `self, state, **fields`
- [`ResearchAgent._record_tool`](../../src/research_agent.py#L93) · `self, state, name, arguments, call_id, papers, all_papers`
- [`ResearchAgent._fallback`](../../src/research_agent.py#L118) · `self, state, papers, all_papers, reason`
- [`ResearchAgent.run`](../../src/research_agent.py#L127) · `self, objective, papers, use_model=False, version_policy='latest', explicit_version=None, allow_network=False, run_id=None, facet_rerank=True, verification=True`
- [`ResearchAgent._run`](../../src/research_agent.py#L136) · `self, objective, papers, use_model=False, version_policy='latest', explicit_version=None, allow_network=False, run_id=None, facet_rerank=True, verification=True`
- [`ResearchAgent.result`](../../src/research_agent.py#L221) · `self, state`

### [src/research_intent.py](../../src/research_intent.py)

用关键词提取任务提示，输入问题、输出规则提示对象，由主 Agent 使用；改变会影响模型收到的提示。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/research_agent.py](../../src/research_agent.py)。

- [`intent_hints`](../../src/research_intent.py#L5) · `question`

### [src/research_map.py](../../src/research_map.py)

以本地论文生成主题候选、时间线及研究线索；图谱页调用。改动影响发现视图，不改变原始图边。

- 内部依赖 [src/retrieval.py](../../src/retrieval.py)、[src/tools.py](../../src/tools.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)。

- [`research_map`](../../src/research_map.py#L8) · `papers`

### [src/retrieval.py](../../src/retrieval.py)

把问题和论文块变成带分数的 top-k，校验候选断言的引用。Agent、兼容问答和评测共用。改算法须重跑留出集并记录哈希。

- 内部依赖 [src/parsing.py](../../src/parsing.py)。
- 静态调用方 [src/agent.py](../../src/agent.py)、[src/evidence_verifier.py](../../src/evidence_verifier.py)、[src/research_agent.py](../../src/research_agent.py)、[src/research_map.py](../../src/research_map.py)、[src/versions.py](../../src/versions.py)、[scripts/evaluate.py](../../scripts/evaluate.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)、[tests/test_core.py](../../tests/test_core.py)。

- [`terms`](../../src/retrieval.py#L15) · `query`
- [`chargrams`](../../src/retrieval.py#L20) · `text`
- [`retrieve`](../../src/retrieval.py#L25) · `query, papers, k=8, strategy='fusion', diversify=True, facet_rerank=False`
- [`validate_claims`](../../src/retrieval.py#L74) · `payload, evidence`

### [src/run_state.py](../../src/run_state.py)

计算语料指纹，以运行 ID 保存状态并提供独占租约。主 Agent 读写。改变 schema 或指纹必须考虑旧运行的恢复。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/research_agent.py](../../src/research_agent.py)、[tests/test_phase2_agent.py](../../tests/test_phase2_agent.py)。

- [`corpus_fingerprint`](../../src/run_state.py#L12) · `papers`
- [`RunJournal`](../../src/run_state.py#L16)
- [`RunJournal.__init__`](../../src/run_state.py#L17) · `self, root`
- [`RunJournal.claim`](../../src/run_state.py#L24) · `self, identifier, ttl=600`
- [`RunJournal.save`](../../src/run_state.py#L36) · `self, state`
- [`RunJournal.load`](../../src/run_state.py#L41) · `self, identifier`
- [`RunJournal.create`](../../src/run_state.py#L48) · `self, objective, papers, **options`

### [src/store.py](../../src/store.py)

以目录创建 SQLite，用论文 ID 读写 JSON payload，另存反馈和搜索快照。API、追踪与实验脚本使用；删库会失去索引和历史。

- 内部依赖 无显式源码导入。
- 静态调用方 [src/app.py](../../src/app.py)、[scripts/enrich_metadata.py](../../scripts/enrich_metadata.py)、[scripts/evaluate.py](../../scripts/evaluate.py)、[scripts/evaluate_graph.py](../../scripts/evaluate_graph.py)、[scripts/expand_references.py](../../scripts/expand_references.py)、[scripts/import_papers.py](../../scripts/import_papers.py)、[scripts/phase2_corpus.py](../../scripts/phase2_corpus.py)、[scripts/prepare_graph_review.py](../../scripts/prepare_graph_review.py)、[scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py)、[tests/test_recommendation.py](../../tests/test_recommendation.py)、[tests/test_tracking.py](../../tests/test_tracking.py)。

- [`Store`](../../src/store.py#L7)
- [`Store.__init__`](../../src/store.py#L8) · `self, root: Path`
- [`Store.connect`](../../src/store.py#L18) · `self`
- [`Store.papers`](../../src/store.py#L21) · `self`
- [`Store.get`](../../src/store.py#L25) · `self, paper_id`
- [`Store.put`](../../src/store.py#L32) · `self, paper`
- [`Store.delete`](../../src/store.py#L36) · `self, paper_id`
- [`Store.feedback`](../../src/store.py#L41) · `self, paper_id, vote`
- [`Store.preference_profile`](../../src/store.py#L48) · `self`
- [`Store.record_search`](../../src/store.py#L54) · `self, query, results`

### [src/tools.py](../../src/tools.py)

研究工具集合，含家族代表、图谱、Future Work、差异、CSV、提纲、arXiv 与推荐。被 API、Agent、追踪和评测调用。CSV 和提纲输出有明确边界。

- 内部依赖 [src/citation_graph.py](../../src/citation_graph.py)、[src/parsing.py](../../src/parsing.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[src/planner.py](../../src/planner.py)、[src/references.py](../../src/references.py)、[src/research_agent.py](../../src/research_agent.py)、[src/research_map.py](../../src/research_map.py)、[src/tracking.py](../../src/tracking.py)、[scripts/evaluate_graph.py](../../scripts/evaluate_graph.py)、[scripts/expand_references.py](../../scripts/expand_references.py)、[scripts/live_smoke.py](../../scripts/live_smoke.py)、[scripts/prepare_graph_review.py](../../scripts/prepare_graph_review.py)、[scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py)、[tests/test_citation_graph.py](../../tests/test_citation_graph.py)、[tests/test_core.py](../../tests/test_core.py)、[tests/test_extended_api.py](../../tests/test_extended_api.py)、[tests/test_recommendation.py](../../tests/test_recommendation.py)。

- [`family_representatives`](../../src/tools.py#L14) · `papers`
- [`graph`](../../src/tools.py#L26) · `papers`
- [`future_work`](../../src/tools.py#L30) · `papers`
- [`diff_versions`](../../src/tools.py#L42) · `first, second`
- [`csv_analysis`](../../src/tools.py#L49) · `text`
- [`writing_outline`](../../src/tools.py#L78) · `idea, papers`
- [`search_arxiv`](../../src/tools.py#L94) · `query, limit=5`
- [`download_arxiv_pdf`](../../src/tools.py#L118) · `identifier, max_bytes`
- [`recommend_results`](../../src/tools.py#L137) · `query, results, local_papers, profile`

### [src/tracking.py](../../src/tracking.py)

管理追踪任务、租约、已见条目和刷新历史；WatchService 通过搜索函数更新快照，生命周期调用 watch_loop。默认未启用的任务不会定时联网。

- 内部依赖 [src/tools.py](../../src/tools.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[tests/test_tracking.py](../../tests/test_tracking.py)。

- [`utcnow`](../../src/tracking.py#L13)
- [`stamp`](../../src/tracking.py#L17) · `value`
- [`WatchRepository`](../../src/tracking.py#L21)
- [`WatchRepository.__init__`](../../src/tracking.py#L22) · `self, store`
- [`WatchRepository.connect`](../../src/tracking.py#L38) · `self`
- [`WatchRepository.get`](../../src/tracking.py#L43) · `self, watch_id`
- [`WatchRepository.list`](../../src/tracking.py#L50) · `self`
- [`WatchRepository.create`](../../src/tracking.py#L54) · `self, query, interval_minutes=60, enabled=False, refresh_limit=48, now=None`
- [`WatchRepository.update`](../../src/tracking.py#L70) · `self, watch_id, enabled, interval_minutes=None, refresh_limit=None, now=None`
- [`WatchRepository.claim`](../../src/tracking.py#L83) · `self, watch_id, now, force=False`
- [`WatchRepository.finish`](../../src/tracking.py#L102) · `self, watch, started, finished, results, error=None, trigger_kind='unspecified'`
- [`WatchRepository.runs`](../../src/tracking.py#L123) · `self, watch_id, limit=10`
- [`WatchService`](../../src/tracking.py#L130)
- [`WatchService.__init__`](../../src/tracking.py#L131) · `self, store, search=None, clock=None`
- [`WatchService.refresh`](../../src/tracking.py#L137) · `self, watch_id, force=False`
- [`WatchService.tick`](../../src/tracking.py#L147) · `self`
- [`watch_loop`](../../src/tracking.py#L160) · `service`

### [src/translation.py](../../src/translation.py)

保护和恢复术语等标记，对段数组调用模型并校验段 ID 和标记；页翻译携带源块定位。失败时拒收残缺翻译。

- 内部依赖 [src/model.py](../../src/model.py)。
- 静态调用方 [src/app.py](../../src/app.py)、[tests/test_phase2_translation.py](../../tests/test_phase2_translation.py)。

- [`protect`](../../src/translation.py#L12) · `text, glossary=None`
- [`restore`](../../src/translation.py#L27) · `text, mapping`
- [`translate_segments`](../../src/translation.py#L35) · `segments, settings, target='Chinese', glossary=None`
- [`translate_page`](../../src/translation.py#L61) · `paper, page, settings, target='Chinese', glossary=None`

### [src/versions.py](../../src/versions.py)

基于家族选版本并给证据补来源字段；两个同家族文档输出数值变化候选。Agent 与版本 API 调用；改变身份策略会改变引用范围。

- 内部依赖 [src/evidence_verifier.py](../../src/evidence_verifier.py)、[src/retrieval.py](../../src/retrieval.py)。
- 静态调用方 [src/agent.py](../../src/agent.py)、[src/app.py](../../src/app.py)、[src/research_agent.py](../../src/research_agent.py)、[scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py)、[scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py)、[tests/test_phase2_evidence.py](../../tests/test_phase2_evidence.py)。

- [`family`](../../src/versions.py#L7) · `paper`
- [`select_versions`](../../src/versions.py#L11) · `papers, policy='latest', explicit_version=None`
- [`annotate_evidence`](../../src/versions.py#L26) · `evidence, papers`
- [`compare_version_facts`](../../src/versions.py#L32) · `first, second, query='', limit=30`

## Web 资源

| 文件 | 输入、输出、关联和影响 |
|---|---|
| [src/web/index.html](../../src/web/index.html#L3) | 定义五个页面的 DOM 与控件，依次载入 app.js、graph.js、research.js。改 ID 要同步 JS。 |
| [src/web/style.css](../../src/web/style.css) | 响应式布局、按钮、阅读器和高亮。影响可读性与交互呈现。 |
| [src/web/app.js](../../src/web/app.js#L8) | api、busy、show、refresh、read。处理 JSON、FormData、页面导航、文库、引用回跳、追踪、提纲和 CSV。依赖页面 DOM，供后载脚本共用。 |
| [src/web/graph.js](../../src/web/graph.js#L5) | renderCitationGraph 从图 JSON 生成 SVG、排名与原文按钮，导出图谱。缺失会使图谱交互失效。 |
| [src/web/research.js](../../src/web/research.js#L12) | researchBody 采集文献与策略，renderResearch 输出证据和运行状态。覆盖旧问答、版本比较和翻译事件，另挂模型与主题图入口。 |

## 测试逐文件

测试输入主要是 tmp_path 隔离库、真实公开 PDF、合成 PDF 或 Mock HTTP。输出为断言结果；去掉任一组会丢失表中对应回归。测试不作为真实推理效果证据。

| 文件 | 责任 | 示例函数 |
|---|---|---|
| [tests/conftest.py](../../tests/conftest.py) | 隔离模型环境并准备临时目录 | 收集前执行 |
| [tests/test_citation_graph.py](../../tests/test_citation_graph.py) | 引用锚点、方向与家族图 | [test_title_prefix_does_not_create_book_edge](../../tests/test_citation_graph.py#L5) |
| [tests/test_core.py](../../tests/test_core.py) | 上传、解析、版本、RAG、CSV 和页图 | [test_invalid_pdf](../../tests/test_core.py#L34) |
| [tests/test_extended_api.py](../../tests/test_extended_api.py) | 扩展接口和输入边界 | [test_download_does_not_accept_arbitrary_urls](../../tests/test_extended_api.py#L15) |
| [tests/test_model_contract.py](../../tests/test_model_contract.py) | Mock HTTP 协议、用量和故障 | [test_real_api_contract_and_usage_parsing](../../tests/test_model_contract.py#L15) |
| [tests/test_native_tools.py](../../tests/test_native_tools.py) | Mock 原生工具协议与权限 | [test_native_tool_round_trip](../../tests/test_native_tools.py#L11) |
| [tests/test_page_analysis.py](../../tests/test_page_analysis.py) | 布局、表格、缓存与 CSV 防公式 | [test_caption_number_not_prose_reference](../../tests/test_page_analysis.py#L13) |
| [tests/test_phase2_agent.py](../../tests/test_phase2_agent.py) | 模型替身、工具修复和恢复 | [test_result_driven_retrieval_then_repair_unsupported_claim](../../tests/test_phase2_agent.py#L18) |
| [tests/test_phase2_api.py](../../tests/test_phase2_api.py) | 研究入口、版本与主题图 | [test_research_fallback_status_and_resume_keep_source_and_zero_model_budget](../../tests/test_phase2_api.py#L7) |
| [tests/test_phase2_demo.py](../../tests/test_phase2_demo.py) | 真实 PDF 端到端，不使用付费模型 | [test_actual_public_pdfs_version_agent_sources_and_reader_demo](../../tests/test_phase2_demo.py#L6) |
| [tests/test_phase2_evidence.py](../../tests/test_phase2_evidence.py) | 引文、冲突与保守发布规则 | [test_five_support_states_without_model_self_rating](../../tests/test_phase2_evidence.py#L15) |
| [tests/test_phase2_metrics.py](../../tests/test_phase2_metrics.py) | 人工标签及指标 | [test_no_real_model_or_human_labels_never_become_zero_accuracy](../../tests/test_phase2_metrics.py#L6) |
| [tests/test_phase2_model.py](../../tests/test_phase2_model.py) | Mock 模型、限额、代理与预算 | [test_shared_global_call_limit_across_clients_and_no_refund_on_timeout](../../tests/test_phase2_model.py#L23) |
| [tests/test_phase2_translation.py](../../tests/test_phase2_translation.py) | Mock 段落对齐和占位符 | [test_protected_formula_citations_numbers_and_glossary](../../tests/test_phase2_translation.py#L7) |
| [tests/test_planner.py](../../tests/test_planner.py) | 受限计划与工具筛选 | [test_invalid_plan](../../tests/test_planner.py#L7) |
| [tests/test_publication_privacy.py](../../tests/test_publication_privacy.py) | 脱敏、可解析格式与日志 | [test_public_json_preserves_metrics_and_escapes](../../tests/test_publication_privacy.py#L8) |
| [tests/test_recommendation.py](../../tests/test_recommendation.py) | 反馈、偏好和排序 | [test_reproducible_code_signal_and_feedback](../../tests/test_recommendation.py#L5) |
| [tests/test_reference_discovery.py](../../tests/test_reference_discovery.py) | 引文候选身份及锚点 | [test_reference_identity_anchor_and_family_dedup](../../tests/test_reference_discovery.py#L6) |
| [tests/test_source_replay.py](../../tests/test_source_replay.py) | 公开来源和版本校验 | [test_invalid_replay_record_rejected_before_network](../../tests/test_source_replay.py#L10) |
| [tests/test_tracking.py](../../tests/test_tracking.py) | 持久任务、刷新、限额和租约 | [test_empty_and_disabled_watches_never_contact_network](../../tests/test_tracking.py#L16) |

## 脚本逐文件

运行型脚本由维护者或其他脚本调用，移除会影响对应工作流程。其输入取自本地文献、配置、参数或实验记录；下载、导入、报告与评测有写入副作用，具体命令见[维护手册](07_DEPLOYMENT_AND_MAINTENANCE.md)。

| 文件 | 职责 / 主要产物 | 入口 |
|---|---|---|
| [scripts/build_pdf_report.py](../../scripts/build_pdf_report.py) | 从已存证据生成第一版工程报告 PDF | [para](../../scripts/build_pdf_report.py#L35) 或模块入口 |
| [scripts/build_phase2_dataset.py](../../scripts/build_phase2_dataset.py) | 冻结题目草案与证据锚点 | [main](../../scripts/build_phase2_dataset.py#L10) 或模块入口 |
| [scripts/build_phase2_pdf.py](../../scripts/build_phase2_pdf.py) | 构建第二阶段工程报告 PDF | [paragraph](../../scripts/build_phase2_pdf.py#L26) 或模块入口 |
| [scripts/build_reports.py](../../scripts/build_reports.py) | 读取实验指针，生成报告与对比图 | [main](../../scripts/build_reports.py#L23) 或模块入口 |
| [scripts/checkpoint.py](../../scripts/checkpoint.py) | 创建源码和结果备份 | [main](../../scripts/checkpoint.py#L13) 或模块入口 |
| [scripts/enrich_metadata.py](../../scripts/enrich_metadata.py) | 批量获取并匹配指定版本元数据 | 模块入口 |
| [scripts/evaluate.py](../../scripts/evaluate.py) | 运行词法检索对照与来源校验 | [run](../../scripts/evaluate.py#L20) 或模块入口 |
| [scripts/evaluate_graph.py](../../scripts/evaluate_graph.py) | 检查图谱边和锚点 | [main](../../scripts/evaluate_graph.py#L30) 或模块入口 |
| [scripts/evaluate_page_structure.py](../../scripts/evaluate_page_structure.py) | 保存真实样本的结构候选对照 | [compact](../../scripts/evaluate_page_structure.py#L15) 或模块入口 |
| [scripts/evaluate_phase2_qa.py](../../scripts/evaluate_phase2_qa.py) | 运行或规划四方案和消融，保存 JSONL | [main](../../scripts/evaluate_phase2_qa.py#L48) 或模块入口 |
| [scripts/expand_references.py](../../scripts/expand_references.py) | 从真实引用拓展文献候选 | 模块入口 |
| [scripts/fetch_book.py](../../scripts/fetch_book.py) | 下载作者链接的教材版本 | 模块入口 |
| [scripts/fetch_ocr_data.py](../../scripts/fetch_ocr_data.py) | 下载英语 OCR 语言数据 | 模块入口 |
| [scripts/fetch_papers.py](../../scripts/fetch_papers.py) | 下载固定的公开论文样本 | [main](../../scripts/fetch_papers.py#L16) 或模块入口 |
| [scripts/fetch_phase2_papers.py](../../scripts/fetch_phase2_papers.py) | 下载应用领域评测 PDF | 模块入口 |
| [scripts/freeze_environment.py](../../scripts/freeze_environment.py) | 记录依赖锁定版本 | 模块入口 |
| [scripts/import_papers.py](../../scripts/import_papers.py) | 导入本地样本并保留版本 | [main](../../scripts/import_papers.py#L13) 或模块入口 |
| [scripts/inspect_book_source.py](../../scripts/inspect_book_source.py) | 列出作者页面中的下载链接 | [Links](../../scripts/inspect_book_source.py#L8) 或模块入口 |
| [scripts/live_smoke.py](../../scripts/live_smoke.py) | 探测本地与公开 arXiv 功能 | 模块入口 |
| [scripts/live_structure_probe.py](../../scripts/live_structure_probe.py) | 探测页结构 API 和 CSV | 模块入口 |
| [scripts/morning_report.py](../../scripts/morning_report.py) | 从已存证据生成进度报告 | [main](../../scripts/morning_report.py#L11) 或模块入口 |
| [scripts/phase2_corpus.py](../../scripts/phase2_corpus.py) | 组合原库与独立评测论文 | [load_corpus](../../scripts/phase2_corpus.py#L14) 或模块入口 |
| [scripts/phase2_demo_probe.py](../../scripts/phase2_demo_probe.py) | 用隔离库运行真实 PDF 演示 | [run_demo](../../scripts/phase2_demo_probe.py#L15) 或模块入口 |
| [scripts/phase2_live_probe.py](../../scripts/phase2_live_probe.py) | 本地服务与模型列表检查 | 模块入口 |
| [scripts/phase2_offline_experiments.py](../../scripts/phase2_offline_experiments.py) | 真实 PDF 上运行离线策略 | [main](../../scripts/phase2_offline_experiments.py#L20) 或模块入口 |
| [scripts/phase2_reports.py](../../scripts/phase2_reports.py) | 从证据构建第二阶段报告材料 | [context](../../scripts/phase2_reports.py#L13) 或模块入口 |
| [scripts/phase3_live_probe.py](../../scripts/phase3_live_probe.py) | 检查图谱等现有服务响应 | 模块入口 |
| [scripts/prepare_graph_review.py](../../scripts/prepare_graph_review.py) | 生成空白人工图谱审核模板 | 模块入口 |
| [scripts/publication_privacy.py](../../scripts/publication_privacy.py) | 生成脱敏发布材料 | [main](../../scripts/publication_privacy.py#L92) 或模块入口 |
| [scripts/rebuild_library_probe.py](../../scripts/rebuild_library_probe.py) | 在隔离目录重建文库 | [main](../../scripts/rebuild_library_probe.py#L19) 或模块入口 |
| [scripts/replay_library_sources.py](../../scripts/replay_library_sources.py) | 核对来源与哈希，可选下载 | [main](../../scripts/replay_library_sources.py#L25) 或模块入口 |
| [scripts/robustness.py](../../scripts/robustness.py) | 运行合成异常场景 | [main](../../scripts/robustness.py#L16) 或模块入口 |
| [scripts/run_tests.py](../../scripts/run_tests.py) | 执行全套测试并保存实验指针 | 模块入口 |
| [scripts/scan_real_sample.py](../../scripts/scan_real_sample.py) | 对真实论文派生扫描做 OCR 实验 | [words](../../scripts/scan_real_sample.py#L15) 或模块入口 |
| [scripts/score_phase2_qa.py](../../scripts/score_phase2_qa.py) | 校验人工标注并另存评分 | [validate_reviews](../../scripts/score_phase2_qa.py#L14) 或模块入口 |
| [scripts/tracking_probe.py](../../scripts/tracking_probe.py) | 验证真实追踪，创建需要明确选项 | 模块入口 |
| [scripts/run.ps1](../../scripts/run.ps1#L1) | 切换到项目根目录并启动本机 Uvicorn | PowerShell |
