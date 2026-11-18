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

