# 07 · 部署与维护

以下 PowerShell 命令从项目根目录运行。先查看真实环境；已有 .venv 时可直接用它。项目 Docker 基线 Python 3.12，最近隔离审计实测 3.12.14。前端为原生静态文件，运行不需 Node/npm；Node 可用来做 JS 语法检查。

## 检查、安装与运行

~~~powershell
.\.venv\Scripts\python.exe --version
Get-Content requirements.txt, requirements-dev.txt
node --version
~~~

新环境才执行下面的创建和安装命令。现有项目环境若缺 pip，优先用独立新环境，避免覆盖当前依赖。

~~~powershell
py -3.12 -m venv .venv-manual
.\.venv-manual\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv-manual\Scripts\python.exe -m pip check
~~~

运行依赖为 PyMuPDF 1.26.7、FastAPI 0.119.0、Uvicorn 0.37.0、python-multipart 0.0.20、httpx 0.28.1。pytest 8.4.2 用于开发。ReportLab 与 Pillow 在 requirements-report.txt 中独立声明，报告构建还可能依赖脚本要求的字体。requirements-lock.txt 是锁定记录，默认运行脚本不自动使用它。

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn src.app:app --host 127.0.0.1 --port 8000
# 或使用现有脚本
.\scripts\run.ps1
~~~

只选一种启动方式。若使用新环境，把命令中的解释器路径换成 .venv-manual。保持终端运行，浏览器打开 http://127.0.0.1:8000/。停止服务在该终端按 Ctrl+C。日志出现在启动终端，应用入口配置 INFO。追踪历史、运行快照与账本应在各自界面或数据库查询，避免将敏感路径、内容和凭据复制到外部。

~~~powershell
curl.exe --fail --max-time 5 http://127.0.0.1:8000/api/health
curl.exe --fail --max-time 5 http://127.0.0.1:8000/openapi.json
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
~~~

健康字段 model_enabled 只表示模型配置条件满足。端口占用时检查对应进程，或把启动端口改为 8001 并访问新地址。页面 502 通常来自 arXiv 或模型相关外部请求，请读响应详情。2026-11-10 曾观测本地服务恢复后应用 arXiv 搜索仍返回 502；此次编写手册的健康读取没有连接上 8000，未启动服务或重试联网。

## 配置、模型与存储

以下键均以 RESEARCHTRACE_ 开头。配置由 Settings 在导入时读取。更新后重启并核对本地状态。只在自己的 .env 中设置密钥。

| 变量后缀 | 含义 |
|---|---|
| DATA_DIR | 文库根目录，默认 data/library；相对路径依赖启动目录。 |
| MAX_UPLOAD_MB | 默认 32；另有 1200 页与 6000 字符等代码限制。 |
| OCR_LANGUAGE、TESSDATA_DIR | 默认 eng、data/tessdata。Windows 含中文的绝对路径曾导致加载失败，使用仓库相对路径。 |
| MODEL_ENABLED、MODEL_BASE_URL、MODEL_NAME、MODEL_API_KEY | 默认关闭；兼容服务根地址、供应商模型 ID、仅本机保存的密钥。 |
| MODEL_PROXY_URL | 显式本机代理，模型客户端不继承环境代理；该变量不会改变 arXiv 的联网方式。 |
| MODEL_DEEPSEEK_NON_THINKING | 官方 DeepSeek 主机默认显式关闭思考，匹配当前工具协议。 |
| MODEL_TIMEOUT、MODEL_MAX_CONTEXT_CHARS、MODEL_MAX_OUTPUT_TOKENS | 请求超时、上下文字数安全线、生成上限。 |
| MODEL_MAX_CALLS、MODEL_MAX_RESERVED_TOKENS | 累计调用与预算预留，失败和重试也可能计入。 |
| MODEL_MAX_COST_USD、MODEL_INPUT_USD_PER_MILLION、MODEL_OUTPUT_USD_PER_MILLION | 累计估算限额与已核对的输入输出单价；美元限额为正时要求两项单价，0 表示无美元限额。 |

换模型时核对供应商兼容端点与模型名，重启后先看 GET /api/model/status，再按需用页面连接检查。能力探测会实际发推理，应确认额度。arXiv 是独立外部依赖，搜索走公开 Atom API。请审慎处理准备发送给模型的私有文献与问题。

生成历史格式的工程 PDF 时，可用报告依赖文件安装可选工具，并按脚本要求在进程环境设置 `RESEARCHTRACE_REPORT_FONT` 指向可用的中文 TrueType 字体。构建脚本有固定输出路径，保存或复现历史结果时在独立副本中操作。 [字体与输出路径](../../scripts/build_phase2_pdf.py#L14)

默认库目录有原始哈希命名 PDF、library.sqlite3、research_runs.sqlite3、model_budget.sqlite3 和页面分析缓存。追踪表和反馈在文库 DB。搬迁前停服务或使用 SQLite 一致性备份方式，连同 PDF、账本和配置安全迁移。避免只拷走活跃 WAL 模式的单一文件或通过换目录重置预算。 [配置源码](../../src/config.py#L23) · [配置样例](../../.env.example) · [存储](../../src/store.py#L7)

## 测试与维护脚本

下面创建独立测试目录，并在导入应用前设置隔离库。使用不含现有数据的路径。关闭 pytest 缓存并显式覆盖 pytest.ini 的固定 basetemp。

~~~powershell
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('researchtrace-test-' + [guid]::NewGuid().ToString('N'))
$env:RESEARCHTRACE_DATA_DIR = Join-Path $testRoot 'library'
$env:RESEARCHTRACE_MODEL_ENABLED = 'false'
$env:RESEARCHTRACE_MODEL_API_KEY = ''
.\.venv\Scripts\python.exe -B -m pytest -q -ra -p no:cacheprovider --basetemp (Join-Path $testRoot 'pytest')
~~~

测试后关闭测试终端，避免继续沿用临时 DATA_DIR。只跑核心模块时，可在 pytest 参数后追加 tests/test_core.py 或 tests/test_phase2_agent.py。真实 PDF 样本缺失时有些用例会跳过。隔离审计曾见 Windows 沙箱拒绝临时路径；当出现 WinError 5 时检查该路径的写权限，使用新的获准目录。近期离线回归结果见[功能验收报告](../../reports/evidence_rollout_20261115.md)。

维护脚本有不同副作用。scripts/fetch_ocr_data.py 下载语言包并写来源信息。scripts/import_papers.py 会写文库。scripts/run_tests.py 会写实验文件。scripts/evaluate_phase2_qa.py 默认不推理但会写新目录与 LATEST 指针，--execute-models 才尝试真实推理。scripts/score_phase2_qa.py 接收运行目录和人工审核 JSON，另存评分。运行前阅读脚本并选用隔离数据与结果目录。 [脚本索引](03_CODEBASE_GUIDE.md#脚本逐文件)

Dockerfile 提供 Python 镜像入口，容器监听 0.0.0.0:8000，语言包与可持久化数据需要准备。现有 API 缺登录和租户隔离，当前说明优先面向本机使用。

## 扩展入口

新增工具时先编写只读业务函数，定义 Pydantic 参数，将名称加入 TOOL_MODELS 和 DESCRIPTIONS，在 execute_tool 处理白名单与权限，在 compact_tool_output 控制体积。再用 Mock 测参数、失败与恢复，有真实授权才验收供应商。新增科研模块可先以纯函数和独立 API 接入，再评估是否成为 Agent 工具。若要加入独立 Agent，须另外定义角色权限、结构化交接、状态与预算归属及可测收益，目前没有多 Agent 注册入口。 [工具注册](../../src/research_agent.py#L44)
