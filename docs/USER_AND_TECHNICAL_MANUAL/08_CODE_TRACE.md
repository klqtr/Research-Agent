# 08 · 功能与调用链

接口完整参数以运行实例的 OpenAPI 为准。表中 L 为源码行号。

| 用户功能 | 前端入口 | 后端接口 | 核心函数 | 输入 → 输出 |
|---|---|---|---|---|
| 文库状态与列表 | [refresh](../../src/web/app.js#L12) | GET /api/health、/api/papers | Store.papers | 现有库 → 模式、论文卡 |
| PDF 上传和去重 | [upload](../../src/web/app.js#L18) | POST /api/papers | parse_pdf、duplicates | multipart、decision → 记录或 409 |
| 阅读和引文 | [read](../../src/web/app.js#L23) | GET /api/papers/{id}、/{id}/pdf、/{id}/pages/{n}/image | Store.get、page_image | ID、页、块或表格 → 元数据、PDF、PNG |
| 页结构及表格 | [analyze-page](../../src/web/app.js#L59) | GET /api/papers/{id}/pages/{n}/analysis、同页 /tables/{table_id}/csv | cached_analysis、table_csv | 物理页 → 候选和 CSV |
| 双版本比较 | [diff-button](../../src/web/research.js#L43) | GET /api/diff、/api/version-facts | diff_versions、compare_version_facts | first、second、可选 q → diff 与候选 |
| 证据问答 | [问答按钮](../../src/web/research.js#L24) | POST /api/research | ResearchAgent.run | 目标、论文、模型、版本、联网 → 引文、运行轨迹 |
| 读取与恢复 | [resume-research](../../src/web/research.js#L22) | GET /api/research/{run_id}、POST 同路径 /resume | RunJournal.load、ResearchAgent.run | ID → 现有/恢复结果 |
| 模型诊断 | [模型按钮](../../src/web/research.js#L26) | GET /api/model/status、POST /api/model/probe | ModelClient.health、probe_capabilities | inference 开关 → 健康与能力 |
| 翻译 | [translate-page](../../src/web/research.js#L29) | POST /api/papers/{id}/pages/{n}/translation；文本兼容 /api/translate | translate_page、translate_segments | 页、目标语言、术语 → 对齐段落 |
| 图谱和未来方向 | [refresh-graph](../../src/web/graph.js#L22) | GET /api/graph、/api/future-work | build_graph、future_work | 库 → 节点、边、排名及来源 |
| 主题与时间线 | [load-research-map](../../src/web/research.js#L49) | GET /api/research-map | research_map | 库 → 主题、时间线 |
| arXiv 搜索和反馈 | [search-button](../../src/web/app.js#L46)、[论文反馈](../../src/web/app.js#L16) | GET /api/search、POST /api/feedback | search_arxiv、recommend_results、Store.feedback | 关键词、投票 → 推荐、历史快照 |
| 保存与刷新追踪 | [loadWatches](../../src/web/app.js#L67) | GET/POST /api/watchlist、PATCH /api/watchlist/{id}、POST 同路径 /refresh、GET 同路径 /runs | WatchRepository、WatchService | 词、间隔、次数、启停 → 快照历史 |
| arXiv 导入与引用发现 | API 文档 | POST /api/arxiv/import、GET /api/reference-candidates | download_arxiv_pdf、reference_candidates | identifier 或 limit → 原件导入、来源候选 |
| 写作与数据 | [outline 与 CSV](../../src/web/app.js#L47) | POST /api/outline、/api/csv | writing_outline、csv_analysis | text → 提纲/描述统计 |
| 兼容 API、移出文库 | API 文档 | POST /api/ask、/api/workflow；DELETE /api/papers/{id} | answer、workflow、Store.delete | 请求 → 兼容响应；删除文库记录 |

## 八条端到端调用链

1. **导入。** onchange 把每个文件装入 FormData。upload 读上限加 1 字节判断超限，调用线程内 parse_pdf，生成块和内容 ID，再对现有库计算 duplicates。默认 preview 遇候选返回 409。用户同意 keep_both 后再提交。成功写原件与文库记录，refresh 重画列表。 [前端](../../src/web/app.js#L18) · [后端](../../src/app.py#L70) · [解析](../../src/parsing.py#L31)
2. **来源回跳。** renderResearch 生成带论文/页/块数据属性的按钮。read 拉取论文详情并更新阅读器，页图接口用同一物理页与块 ID 找 bbox，渲染框。正文侧同一块高亮，原件链接保留 PDF 页码。找不到锚点时要用原件核查。 [研究结果](../../src/web/research.js#L12) · [阅读器](../../src/web/app.js#L23) · [页图](../../src/app.py#L104)
3. **离线检索与真实 Agent。** researchBody 从复选框取范围。研究接口装入论文，Agent 写状态并选版本。离线执行搜索、版本、检索与抽取；真实模式把工具 schema 发给模型，宿主校验并执行后回传，可能继续一轮。最后 JSON 经引用关卡，前端呈现模式、证据和拒答。模型状态、历史实测和实时供应商能力分别解释。 [请求](../../src/web/research.js#L7) · [API](../../src/app.py#L173) · [循环](../../src/research_agent.py#L136)
4. **恢复。** API 按运行 ID 查快照，重新读取原 paper_ids，核对目标、权限、语料指纹和策略。已完成直接返回。未完成取得租约，按 pending_calls 和 completed_call_ids 避免重复已登记工具。恢复语义不是跨外部请求的严格一次执行。 [恢复接口](../../src/app.py#L183) · [租约与状态](../../src/run_state.py#L24)
5. **版本对照。** 两个下拉框给出本地 ID，先请求正文 diff，再请求同家族数值候选。比较器按版本排顺序，按词交集/并集对齐相似正文块，仅抽取受支持量值。正文差异始终应回原件核对，当前摘要语义对照属规划。 [页面](../../src/web/research.js#L43) · [比较](../../src/versions.py#L32)
6. **arXiv 检索与追踪。** 手动搜索请求 API，工具查询 Atom，上游结果与本地反馈合成推荐，并持久化查询。定时追踪走应用生命周期，每次认领任务、请求元数据、去重并保存快照。外部错误会返回 502 或保留为刷新失败记录。 [搜索](../../src/app.py#L260) · [追踪](../../src/tracking.py#L130)
7. **页翻译和结构导出。** 术语表经页面转成键值，按页发送请求。服务端保护标记，逐段核对后返回；前端检查阅读器请求标识，避免旧页译文覆盖新页。结构分析是单独入口，输出候选表格，CSV 对公式型单元格做保护。 [翻译按钮](../../src/web/research.js#L29) · [翻译服务](../../src/translation.py#L35) · [CSV 导出](../../src/page_analysis.py#L192)
8. **图谱与描述统计。** 图谱端按家族汇合、匹配参考文献并算 PageRank，客户端按节点和边生成 SVG，可回跳和导出。CSV 页读文件到浏览器文本框，发 JSON，后端验证有限数值，前端选列绘制柱图。两者走确定性算法。 [图谱](../../src/citation_graph.py#L53) · [SVG](../../src/web/graph.js#L5) · [统计](../../src/tools.py#L49)
