# ResearchTrace 研证

面向科研工作流的版本感知、证据约束型 Research Agent。

## 运行环境与启动

推荐 Python 3.12。在本目录打开终端：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m uvicorn src.app:app --host 127.0.0.1 --port 8000
```

Linux或macOS将 `.venv/Scripts/python.exe` 改为 `.venv/bin/python`。浏览器打开 http://127.0.0.1:8000/ 。服务端入口为 `src.app:app`，前端静态文件位于 `src/web/`。

## 配置模型

复制 `.env.example` 为自己的 `.env`。模板中的API Key、邮箱与邮件密码均为空。默认关闭模型与邮件发送，可以先使用文献解析、检索、引用图谱和CSV功能。

### 2.0 实验评测

使用 [评测协议](docs/phase2_evaluation_protocol.md) 生成题目审阅表并预检预算。新版批次在评分前自动核对配置、原始记录、汇总和人工模板。完整审阅中的支持类别与引用标签必须符合规范。将评分 JSON 导入「06 评测报告」可查看各方案的审阅进度及指标分母。缺少样本的指标显示横线。

### 云端个人科研订阅

部署时请将 Nginx 样例中的 `demo.example.com` 统一替换为实际主机名，配置站点认证、证书和私有 SMTP 凭据。请勿将私有配置提交到仓库。

登录 研证站点 后进入「07 科研订阅」，填入自己的接收邮箱、一个研究方向和北京时间，点击「发送验证码」。在原页面输入邮件中的 8 位验证码并确认。验证码 10 分钟内有效。再次验证可更新设置，选择「退订」后验证即可取消。用户无需提供邮箱密码或授权码。

建议使用英文检索短语。云端每天检索 arXiv 近 24 小时更新，推送最多 5 篇，未匹配时发送提醒。关闭个人电脑不影响云端运行。检索或邮件服务故障可能影响发送。

### 本机每日论文提醒

1. 将 [邮件模板](scripts/local_mail.env.example) 复制到 `data/local_web/.env`。已有配置时只合并邮件字段。按邮箱服务商要求填写 SMTP 主机、端口、加密方式（ssl 或 starttls）、账号、授权码、发件地址和单个收件地址。私有配置不要提交或发给他人。
2. 停止原有 8010 本机实例后，在项目根目录运行 `.\.venv\Scripts\python.exe -B scripts/serve_local.py --mail`。不带此参数时该启动脚本禁用邮件。电脑与服务需要保持运行。
3. 打开 [检索与追踪](http://127.0.0.1:8010/)，输入研究方向并保存追踪配置。勾选「启用邮件推送」，选择「每日定时提醒」，设定北京时间并保存。站内自动追踪开关独立。每个启用主题单独发送，所有主题共用配置的收件邮箱。
4. 到点后按分钟轮询，检索 arXiv 近期更新，最多推荐 5 篇并附原文链接和推荐理由。无匹配时仍发提醒。检索失败不发邮件，记录可在「预览简报与发送记录」查看。SMTP 已接收不代表已到达收件箱。取消勾选并保存即可退订。

如需真实DeepSeek调用，在自己的私有配置中设置模型开关、HTTPS端点、模型名称和API Key，并按实际授权设置调用次数及预算。密钥只由服务端读取，不写入前端或源码；自己的 `.env` 不应再上传提交。具体变量和默认限额见 `.env.example` 与 `src/config.py`。

## 文献与OCR

本包不包含个人文献、现有数据库、历史任务或上传文件。启动后可以通过“＋导入PDF”导入有权使用的文献。服务自动创建 `data/library/`，保存原始PDF、SQLite索引、运行状态、模型用量和页面缓存。

公开样本可自行下载：

```powershell
.venv/Scripts/python.exe scripts/fetch_papers.py
.venv/Scripts/python.exe scripts/fetch_phase2_papers.py
.venv/Scripts/python.exe scripts/fetch_ocr_data.py
.venv/Scripts/python.exe scripts/import_papers.py
```

这些命令会显式联网。原始论文和OCR语言数据按各自上游许可使用；本包仅提供来源、下载工具与公开评测JSON。OCR语言数据下载到 `data/tessdata/`，当前配置为英语。

## 核心实现

| 目录或文件 | 内容 |
|---|---|
| src/app.py | FastAPI、文献/检索/版本/任务等接口 |
| src/parsing.py、page_analysis.py | PDF解析、OCR、页码/坐标、结构候选 |
| src/versions.py | 文献家族、修订策略、正文与摘要对照 |
| src/retrieval.py | BM25、字符三元组与RRF融合 |
| src/evidence_verifier.py、evidence_review.py | 引用约束、支持关卡与证据复核 |
| src/research_agent.py、model.py | 结果驱动工具循环、真实模型适配 |
| src/run_state.py、model_budget.py、store.py | 状态恢复、预算账本与SQLite存储 |
| src/citation_graph.py、references.py | 引用匹配与图谱 |
| src/tools.py、tracking.py、mail_digest.py | 科研工具、追踪及可选邮件简报 |
| src/web/ | 五个工作入口的前端源码 |
| scripts/ | 下载、导入、评测、验收与报告生成脚本 |
| tests/ | 自动化边界、接口与工具契约测试 |
| data/*.json | 公开评测数据与来源锁定清单 |
| deployment/ | 去除实例信息的部署代码与Nginx模板 |

## 测试与复现

```powershell
.venv/Scripts/python.exe -m pytest -q
```

## Docker

本包根目录提供可直接构建的Dockerfile和本地Compose入口：

```sh
docker compose up -d --build
```

默认仅监听主机回环 `127.0.0.1:8000`，文库使用命名卷持久化。Compose默认使用不含凭据的 `.env.example`；使用自己的配置时，将 `RESEARCHTRACE_ENV_FILE` 指向私有环境文件。公网访问应另行配置TLS、鉴权和路由边界。

`deployment/` 保留云端发布实现与模板，Nginx域名均改为示例域名，不含真实实例地址、证书、认证文件或运行环境。其离线Docker构建需要另行准备Linux wheelhouse与带哈希锁文件，见 deployment/README.md；本地复现使用根目录Docker入口即可。

## 版权与AI协作

保留原MIT许可证及其版权声明。第三方依赖、PDF与OCR语言数据适用各自许可证。模型提示词、工具schema和约束可直接在源码中审查；项目使用AI辅助开发，

