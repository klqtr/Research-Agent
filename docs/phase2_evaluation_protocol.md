# 第二阶段回答评测协议 v1

新版 `scored_*.json` 在每个方案下提供 `review_coverage`。待审数 `pending` 等于真实端点已完成回答数减去已人工审阅回答数。覆盖率 `rate` 为已审数除以已完成数，无已完成回答时为 null。各指标的 `denominators` 按实际参与统计的回答、任务、引文、必要证据单元或可判定事实计数。分母为零时得分为 null。可在网页「06 评测报告」中本地查看，不上传文件。

## 数据、泄漏与来源
data/phase2_qa_tasks.json共18任务：6开发、12冻结新应用领域草案。精确SHA在同名lock文件；运行器拒绝不匹配文件。开发任务复用已调试NLP来源，不当作泛化数据。新增FNO v1/v3与MoleculeNet v3来自原始arXiv，覆盖科学计算/分子性质；仍属机器学习交叉应用，不宣称全学科覆盖。

任务由AI辅助选择并按实际页/块/子串核对，**没有外部人工金标，也不是第三方盲测**。这些PDF曾用于解析/工程检查；不得把它们对整个系统称为完全未见数据。词汇检索器沿用原冻结实现；没有使用旧holdout失败题调参，没有训练/微调模型或用真实测试回答调Prompt。未来真实模型调优仅限development，冻结任务只在冻结Prompt/代码/模型/预算后运行，若看过失败并改代码必须另建最终测试集。

## 对照与消融
|方案|证据与处理|不能隐去的差异|
|---|---|---|
|direct_llm|无RAG上下文，允许知识回答或拒答|无来源时引用精确率分母可为0，记NA|
|conventional_rag|相同BM25+字符检索6块+基础模型|无发布校验，保留原输出|
|citation_integrity_rag|常规RAG+原有quote/ID完整性校验|不能证明蕴含|
|proposed_agent|版本策略+结果驱动工具+独立保守发布关卡|最多4模型轮/6工具，额外计算须报告|
|without_version|新Agent中改为all版本|显式旧版任务的版本意图仍须人工评分|
|without_verifier|新Agent关闭独立支持关卡，仍保留基本引用完整性|无任意无来源发布接口，消融仅在运行器内部|
|without_facet_rerank|新Agent关闭现有硬件事实重排|非神经Reranker消融|
|without_agent_planning|同版本策略、相同检索/关卡，一次模型回答|不称为等计算量|

相同任务、配置模型、temperature=0、每请求输出1600默认上限；共享账本默认8请求/100000预留单位，Agent最多4回合。实际计算量不相同，必须同时报告请求/Token/延迟/费用，不能声称公平等成本。计划完整对比需要用户确认足够预算，不能自动提高上限。建议按任务配对评价并单独报告成本归一化视角。

## 指标定义
|指标|单位/计算|真值及边界|
|---|---|---|
|Answer Correctness|人工整体正确且覆盖任务必要事实的回答数/已完成整体审阅回答数|不能用source substring或模型自评分替代；缺人工记null|
|Citation Precision|人工认为来源相关且支持所附断言的引文数/已审阅引文数|需同时检查出处及含义，无引文分母0记NA|
|Citation Recall|被答案充分引用覆盖的必要证据单元数/人工确定必要证据单元数|草案targets只是候选，需真实审阅；不是检索Recall@k|
|Evidence Support Rate|fully_supported事实数/已判定支持状态的事实数|unknown排除并另报；partial单列，不视为充分支持|
|Hallucination Rate|evidence_conflict或insufficient_evidence事实数/已判定事实数|partial单列，unknown排除；不得把规则拒绝率当此指标|
|Version Consistency|所有事实正确附着任务所需版本的回答数/适用且审阅回答数|不是“选择最新就是正确”；用户指定旧版应尊重|
|Task Success Rate|全部必要事实+引用+版本+适当拒答均满足的任务数/已审阅任务数|保守空回答不自动成功，回答率须报告|
|Latency|真实端点完整任务墙钟，median/P95/失败分列|计划检查或Mock延迟不当模型性能|
|Token Cost|实际provider prompt/completion usage；按用户给定单价计算|缺usage/单价记null；UTF8预算预留非真实Token和账单保证|

每条事实须原子化。同一句多事实先拆分，再按下表标注，并保存原始回答、源页和块、引用与理由。至少双人抽查一部分并记录分歧。本轮实际人工人数 0，不填一致性系数。`reviewer_type=human` 只是数据字段，不能证明审阅真实，必须由真实选手或审阅者执行。图谱另有 380 对全矩阵空标注，不能拿算法输出作为金标。

### 完整人工评分的嵌套标签

对 `complete=true` 的人工审阅，下面三组字段均使用对象数组。每个对象必须提供对应标签，可保留理由和来源等附加字段。

| 字段 | 合法 JSON 值 | 统计规则 |
|---|---|---|
| `claims[].support` | `"fully_supported"`、`"partially_supported"`、`"evidence_conflict"`、`"insufficient_evidence"`、`"cannot_judge"` | 按原拼写填写。无法判断用 `"cannot_judge"`，单独计数并排除在支持率和幻觉率分母外。部分支持进入分母，单列计数 |
| `citations[].relevant_and_supporting` | `true` 或 `false` | 每条均计入引用精确率分母 |
| `required_evidence_units[].covered` | `true` 或 `false` | 每条均计入引用召回率分母。绑定模式还须保留已确认的必要事实和引文 |

没有适用项时填写 `[]`，分母为零的指标保留 `null`。兼容旧版未绑定记录时，省略整个集合按空数组处理。显式填写的集合不能是 `null`。未完成时保留 `complete=false`，草稿可留空且不参与统计。版本不适用仍可填 `version_consistent=null`。

完整审阅中的标签缺失、类别拼错、使用数字 0/1 或字符串代替布尔值，都会使整批评分停止。命令行退出 2，不新增评分文件。直接调用 `qa_metrics.summarize` 时抛出 `ValueError`。例如 `claims[1].support` 指向该记录第二条断言的支持类别，下标从 0 开始。修正审阅副本后重新运行，保留原始模板。

## 统计与失败处理
二元指标可附Wilson95%区间（qa_metrics.wilson），样本少/相同论文内相关性限制推断；不能凭区间宣布显著获胜。真实模型可在固定任务集重复3次，单独报告波动；未运行重复不填标准差。错误、超时、预算停止和抽取降级单列，不伪装成成功真实Agent回答，也不静默删除困难样本。

运行器默认仅计划。未授权模型或未显式--execute-models时生成not_run记录与null指标。外部人工完成后可调用qa_metrics.summarize(records,annotations)汇总；AI标签不进入human指标。保留原始JSONL、config、模型实际返回名、数据/检索代码SHA、时间、温度、限额、工具轨迹和人工审阅文件。

命令行汇总：`scripts/score_phase2_qa.py 运行目录 审阅JSON文件`。拒绝未知/重复记录ID、给未执行记录填完整评分、用AI审阅冒充human，以及缺少整体正确/成功标签的完整审阅；结果另存带时间戳文件，原始回答不改。无需模型时空标注汇总仍为null，不填0准确率。

## 离线预算预检

在项目根目录运行。命令只读题库及配置数据目录中的 `model_budget.sqlite3`，输出 JSON，不启动模型、创建文库、写实验或占用额度。

```powershell
& .\.venv\Scripts\python.exe -B scripts/evaluate_phase2_qa.py --preflight --split frozen_test_proposal --limit 12
& .\.venv\Scripts\python.exe -B scripts/evaluate_phase2_qa.py --preflight --variants direct_llm --limit 1 --message-bytes 4096
```

默认按消息字符上限乘 4 估计字节，另计工具 JSON、128 单位开销和最大输出。第二条命令假定每次序列化后的消息占 4096 个 UTF-8 字节。回合、重试、输入输出美元单价和总限额沿用当前 Settings。每轮最多尝试次数包含首试。每道题按所选方案全套计入，`complete_cases_within_plan` 只统计本批可完整覆盖的题数。

退出 0 表示按假设能覆盖计划，1 表示超限或无法确认，2 表示参数或账本读取等错误。历史费用未知、账本缺失或未配置单价时不认定预算充足。预留单位无法替代供应商 Token 用量，实付保持未知。预检与 `--execute-models` 互斥，执行仍需独立授权及运行时逐次额度校验。

## 离线复核实验配置

预检输出与新版运行目录 `config.json` 中的 `preflight` 使用同一格式 `phase2_plan_v1`。运行器在第一题前写配置，保留当时的账本快照。配置存在本身不代表运行完成。下列 PowerShell 命令生成单独的预检报告并复核，输出目录须已存在。

```powershell
$py = '.\.venv\Scripts\python.exe'
$plan = Join-Path 'tmp' ("plan-" + [guid]::NewGuid().ToString('N') + ".json")
& $py -B scripts/evaluate_phase2_qa.py --preflight --split frozen_test_proposal --limit 2 --variants direct_llm conventional_rag citation_integrity_rag proposed_agent | Set-Content -Encoding utf8 $plan
if ($LASTEXITCODE -in 0,1) { & $py -B scripts/evaluate_phase2_qa.py --verify-plan $plan }
```

也可将 `$plan` 换成新运行的 `config.json`。复核只读原文件、锁定题库、相关代码和当前账本。它恢复原选题、方案顺序及字节假设，用当前设置重算。不要同时传入执行、预检或选题参数。返回值含义如下。

| 退出码 | 复核结果 |
|---|---|
| 0 | 计划配置一致。另查 `current_fits_estimate` 和 `current_blockers` 判断当前预算 |
| 1 | 查看 `changed_plan_fields` 定位计划差异，或查看 `inconsistent_config_fields` 定位运行配置与内嵌预检冲突 |
| 2 | 参数、文件或题库锁无效，或旧配置缺少可复核版本 |

`changed_budget_state` 单列账本及预算判定变化。复核不加载文库，不检查实际 PDF 内容、回答完成度或供应商身份。模型名及行为参数写入计划，密钥、代理、服务地址和文库路径不写入。比较结果用于发现配置偏差，原始文件仍需单独保管。

## 运行记录完整性检查

将 `$run` 指向新版运行目录。检查范围包括 `config.json`、`raw.jsonl`、`summary.json` 与 `human_review_template.json`。

```powershell
& .\.venv\Scripts\python.exe -B scripts/check_phase2_run.py $run
```

检查器只读运行文件、题库及锁，不导入应用、不加载文库、不访问模型或账本。它根据 `phase2_plan_v1` 的分组、题数和方案顺序还原预期记录。逐行核对记录 ID、题号、方案、问题文本、带时区的时间戳以及状态与响应结构。它单列未执行、失败或预算受限、降级和真实端点完成四种记录。计数只纳入每个计划 ID 的首次出现且字段有效的记录，重复行不重复计数。

| 退出码 | 含义 |
|---|---|
| 0 | 原始记录齐全，汇总和空白审阅模板都与记录一致。全为未执行或包含失败的运行也可能通过 |
| 1 | 记录或输出文件有缺陷。查看 `missing` 中的缺失 ID、`issues` 中的物理行号以及 `outputs` 中的逐文件问题。中断导致文件缺失也归入此类 |
| 2 | 无法确定可信计划或读取输入，例如旧配置缺少预检快照、题库锁变化、文件权限不足 |

`records_complete` 只表示原始记录完整，`run_complete` 还要求两个输出均通过。原始记录有缺陷时仍检查输出文件是否存在、JSON 能否解析。可解析文件标为 `skipped_invalid_records`，不以残缺样本重算。原始记录完整时，两个文件分别返回 `verified` 或 `invalid`。

- 汇总按方案重新计算，核对完成数、延迟中位数、估算费用及全部未评分字段。无人工标签的指标保持 `null`。错误定位到方案及字段，未预期的额外字段仅报告数量。
- 原始模板仅收录 `completed_real_endpoint`，行顺序与原始记录一致。检查缺失、重复、乱序、错误纳入和预填标签。只有未执行、失败或降级时模板应为 `[]`。填好的人工审阅须另存副本，检查器不读取评分副本。

末行截断时仍检查之前的记录。保留原始运行目录，单独查明失败原因。输出的 `raw_sha256` 可与评分文件核对批次。该摘要由当前字节计算，无法单独证明文件未被替换。检查器不核验提供商调用真实性、实际引文语义或人工质量指标，也不检查当前代码和预算能否重现实验。后者用 `--verify-plan` 单独复核。

### 评分入口自动检查

`scripts/score_phase2_qa.py` 的普通评分、`--task-reviews` 绑定评分和 `--prepare` 均自动检查新版运行，无需先手动执行检查器。识别到新版配置后，必须通过整批检查。缺少原始文件、记录顺序异常、汇总数值不符、空白模板已有标签或其他缺陷均使评分命令退出 2，不新建评分或待审副本，也不覆盖已有文件。可用上面的独立检查命令查看具体问题。

评分复用核验时解析的原始记录与 SHA-256，生成副本复用已检查的空白模板。写出前还会核对四个输入文件的标识、大小和修改时间，检测到变化时停止。此检查不加文件锁，仍应避免在运行器写入过程中评分。

评分输出中的 `run_integrity` 标明检查范围。`verified_v1` 表示新版四文件一致性已通过，不能证明真实调用、人工身份或结论正确。`legacy_unverified` 表示历史兼容汇总，缺少新版完整性保证。新版缺少预检字段、预检版本未知或校验失败时不会自动转为历史模式。仅有计划的完整批次仍可生成指标为空的汇总，不能生成真实回答审阅副本。

## 冻结题目审阅与回答评分

先由人核定题目要求，再对各方案的回答打分。以下命令只处理本地文件。使用项目根目录、现有 Python 环境和 `data/phase2_papers/` 中的三份 PDF。审阅文件含原文及审阅人代号，应在受控目录单独保管。示例使用已被 Git 忽略的 `tmp/`，正式审阅另做私有备份。

### 生成题目审阅表

```powershell
$py = '.\.venv\Scripts\python.exe'
$tasks = 'tmp/phase2_task_review.json'
New-Item -ItemType Directory -Force tmp | Out-Null
& $py -B scripts/review_phase2_qa.py prepare $tasks
& $py -B scripts/review_phase2_qa.py check $tasks
```

生成命令只新建文件。检查时重新核对冻结 SHA-256、PDF、版本选择、物理页、块和逐字原文。只修改每题的 `review`，保留原顺序和其余字段。候选片段及相邻块供定位，必要时回到 PDF 阅读上下文。候选不充分或题意有误时保留分歧，另建数据版本处理。

1. 主审填写 `reviewer_type="human"`、独立审阅者代号 `reviewer_id`、判断依据 `rationale`。可回答题填 `decision="answer"`。把每个必要事实分别写入 `required_evidence_units[].fact`，在各自的 `citations` 中填 `chunk_id` 和对应块内逐字子串 `quote`。同一事实跨块时追加引文。跨篇题按论文拆分事实，覆盖两侧来源。允许同版本内改选更合适的块。
2. 拒答题核对全文后填 `decision="abstain"`，在 `rationale` 说明查证范围和缺失证据，保留空的 `required_evidence_units`。候选为空本身不足以判定应拒答。
3. 抽查题的 `second_review` 填含 `reviewer_type`、不同的 `reviewer_id`、布尔值 `agrees`、`rationale` 的对象。未解决分歧逐条写入 `unresolved_disagreements`，保持 `complete=false`，保留各轮原始记录。完成且无分歧才填 `complete=true`。
4. `check` 汇总草稿进度，对标为完成的题检查事实和引文。`check $tasks --require-ready` 要求所有题完成且至少一题有双人抽查，未就绪返回 1，输入错误返回 2。通过后仍需人确认身份、语义支持与抽查充分性。保存确认后的原始文件字节。

### 绑定已完成运行的回答模板

有真实回答且题目审阅经人工确认后，指定由 `evaluate_phase2_qa.py` 生成的冻结运行目录 `$run`。下面两次调用之间由人完成回答审阅。

```powershell
$answers = 'tmp/phase2_answer_review.json'
& $py -B scripts/score_phase2_qa.py $run $answers --task-reviews $tasks --prepare
# 人工审阅回答并保存 $answers 后执行下一行
& $py -B scripts/score_phase2_qa.py $run $answers --task-reviews $tasks
```

第一步从该运行的空白 `human_review_template.json` 创建副本。每个实际完成的方案得到同题同序的必要事实及引文，`covered` 初始为 `null`。根据回答及其实际引用逐项填布尔值，同时按上文填写回答审阅者、整体判断、版本、断言支持及引用标签。题目审阅者信息不会自动成为回答审阅身份。未完审的回答保持 `complete=false`。

第二步复核冻结任务、来源 ID、题目审阅文件及 `raw.jsonl` 的 SHA-256，逐条核对已完审回答的必要事实、引用和覆盖标签。换批次或改动原文件须重新绑定。仅有计划记录无法生成绑定模板。旧版未绑定的历史审阅仍可按原命令汇总，缺少上述绑定校验，不能据此证明各方案使用了同一组必要事实。
