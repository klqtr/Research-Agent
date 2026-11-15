# 02 · 系统架构

当前基线为本地工作区。Web 由 FastAPI 同源提供。数据库和 PDF 在本机，外部依赖主要是配置的大模型和 arXiv。应用入口在 [app.py](../../src/app.py#L32)，模块级 app 在 [第 334 行](../../src/app.py#L334)。

## 部署视角

```mermaid
flowchart LR
  U["浏览器：HTML / CSS / JS"] -->|同源 HTTP| A["FastAPI / Uvicorn"]
  A --> F["原始 PDF / 按页结构缓存"]
  A --> D["SQLite 文库 / 追踪"]
  A --> R["ResearchAgent"]
  R --> J["SQLite 运行快照"]
  R --> M["ModelClient"]
  M --> B["SQLite 预算账本"]
  M --> L["OpenAI 兼容模型端点"]
  A --> X["arXiv 元数据与 PDF"]
  R -->|显式允许时| X
```

## 模块关系

```mermaid
flowchart TD
  W["index.html / app.js / graph.js / research.js"] --> A["app.py"]
  A --> P["parsing / hierarchy / page_analysis"]
  A --> S["store / tracking"]
  A --> G["tools / citation_graph / references / research_map"]
  A --> T["translation"]
  A --> L["兼容入口 agent / planner"]
  A --> R["research_agent / research_intent"]
  R --> V["versions"]
  R --> E["retrieval / evidence_verifier"]
  R --> G
  R --> J["run_state"]
  R --> M["model / model_budget"]
  T --> M
  L --> E
```

## 数据流

```mermaid
flowchart LR
  P["PDF 字节"] --> Q["解析文本、页、坐标和版本"]
  Q --> L["原件与文库记录"]
  U["问题、文献集合、版本策略"] --> S["选定语料"]
  L --> S
  S --> C["带锚点的候选块"]
  C --> M["模型候选断言或本地摘录"]
  C --> V["来源校验"]
  M --> V
  V --> O["引文、证据状态、拒答原因"]
  O --> R["读原页和对应框"]
  L --> R
```

原件由 PDF 字节哈希前 20 位命名。块 ID 形如 paper_id:p7:c86。PDF 物理页从 1 数，和书刊印刷页码可能不同。修改 PDF 字节会得到不同的文献 ID，解析器变更也可能改变块序号。外部来源标识与本机内容 ID 分开保存。 [解析入口](../../src/parsing.py#L31) · [原件与页图](../../src/app.py#L99)

## Agent 运行状态

```mermaid
flowchart TD
  I["校验任务，创建快照并取租约"] --> S["选版本、生成规则意图提示"]
  S --> Q{"请求且配置模型？"}
  Q -->|否| F["确定性流程或抽取降级"]
  Q -->|是| M["发送消息和工具 schema"]
  M --> D{"返回工具调用？"}
  D -->|是| T["校验并执行，保存结果"]
  T --> B{"剩余轮次？"}
  B -->|有| M
  B -->|无| F
  D -->|否| E["验证最终 JSON 和引用"]
  E --> H{"可尝试修复？"}
  H -->|是| M
  H -->|否| O["保存结果并返回"]
  M -->|端点不支持或失败| F
  F --> O
```

原生工具被拒绝时可能再走一次兼容 JSON 完成；是否执行取决于剩余轮数。应用当前请求通常等待 Agent 执行完，状态表是可恢复快照；后台定时运行主要用于文献追踪。 [Agent 主循环](../../src/research_agent.py#L136) · [工作流日志](../../src/run_state.py#L16) · [追踪循环](../../src/tracking.py#L160)
