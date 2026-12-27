<p align="right">
  <strong>简体中文</strong> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <img src="assets/console-shield-logo.svg" width="96" alt="ARIA-X 控制台统一盾牌标志">
</p>

<h1 align="center">ARIA-X</h1>

<p align="center">
  <strong>Autonomous Reasoning &amp; Investigation Agent, eXtended</strong><br>
  从自主推理到可核验的发现：安全研究、执行编排与证据报告一体化
</p>

<p align="center">
  By <strong>01NGVI-QINGYI</strong>
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776AB">
  <img alt="dependencies" src="https://img.shields.io/badge/dependencies-standard%20library%20only-2ea44f">
  <img alt="tests" src="https://img.shields.io/badge/tests-554%20passing-brightgreen">
  <img alt="version" src="https://img.shields.io/badge/version-v0.9.0-orange">
  <a href="https://01ngvi-qingyi.github.io/ARIA-X/"><img alt="Live Demo" src="https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-205cc4"></a>
</p>

<p align="center">
  <strong>▶ 在线交互体验（GitHub Pages）：<a href="https://01ngvi-qingyi.github.io/ARIA-X/">立即打开 ARIA-X v0.9.0 Web 控制台 Demo →</a></strong><br>
  <sub>纯浏览器离线沙箱 · 合成实验数据 · 支持实时模拟运行、探索图谱缩放、审批决策、导入 AI 与浅/深三语切换</sub>
</p>

<p align="center">
  <a href="https://01ngvi-qingyi.github.io/ARIA-X/">
    <img src="assets/console-overview.zh.png" alt="ARIA-X v0.9.0 本地 Web 控制台总览（浅色主题）— 点击体验在线交互 Demo" width="100%">
  </a>
</p>
<p align="center">
  <sub>点击上方截图体验在线 Demo · 零 CDN 原生三栏控制台 · 完整变更见 <a href="CHANGELOG.md">CHANGELOG.md</a></sub>
</p>

---

## ARIA-X 是什么

**ARIA-X 将自主推理、受控工具执行与证据管理整合为一套可复盘的安全研究工作流。** 面向本地及隔离实验环境，基于 Python 标准库构建，支持离线运行，并把每一步探索记录为可追溯的状态与证据。

每次验证任务都沿着可审计的**有向状态空间搜索路径**推进：
- **起点**：配置白名单（`Scope`）内的本地测试资产；
- **终点**：具备可复现证据链的调查发现（`Finding`）；
- **路径**：由 `Planner` 提出假设与意图（`Intent`），由 `Worker` 调用工具收集事实（`Fact`），全程记录在持久化图结构中。

**设计核心：让每次探索都有目标、依据和可检查的结果。**

> Planner 负责生成研究意图，Worker 负责验证并收集证据；`Fact / Intent / Finding` 黑板与持久化图谱记录整个过程。`Scope`、执行预算、命令策略与审批门贯穿工具调用，最终形成可追溯的发现、执行轨迹与报告。

---

## 架构融合与演进关系

<p align="center">
  <img src="assets/lineage.zh.svg" alt="ARIA-X 架构融合与谱系图" width="100%">
</p>

| 层次 | 来源 | 融合机制与 ARIA-X 补齐 | 模块 |
| :--- | :--- | :--- | :--- |
| **状态搜索** | **Cairn** | `Fact/Intent/Hint` 黑板与 OODA → SQLite WAL 持久化与资产锚点 | `store/` `engine/` |
| **编排图谱** | **ARTEX** | Planner 单一意图、双图与 Todo → 15 表 Schema 与四维预算上限 | `engine/` `report/` |
| **执行模型** | **PentAGI** | 专家委托、多模型与沙箱 → 纯标准库客户端、CJK TF-IDF 与 Scope 拦截 | `agents/` `tools/` `llm/` |
| **控制验证** | **原创** | 离线靶场演示、浅/深零 CDN 控制台 → 默认回环、自动脱敏与全链路审计 | `server/` `web/` |

详见 [docs/FUSION.md](docs/FUSION.md)。

---

## 核心特性与状态空间推理

ARIA-X 将上下文感知的智能体推理与结构化状态管理、工具执行策略及审计机制合为一体：从目标出发提出意图，通过受控工具验证假设，沉淀事实，再由持久化证据生成报告。**自主性推动探索，结构化证据支撑结论。**

| 核心机制 | 解决的关键问题 |
| :--- | :--- |
| **Planner 统一生成意图** | 将研究方向组织为可追踪的 `Intent`，使 Worker 围绕明确目标开展验证 |
| **双图分离（探索图 / 资产图）** | 将“模型的推理假设”与“目标环境中已确认的客观资产”严格隔离 |
| **Fact / Intent / Hint 黑板** | 每一步决策均有明确的输入依据、证据哈希与来源追溯，支持分级压缩与覆盖率感知 |
| **跨唤醒 Todo 链与过程轨迹** | 保存任务依赖与探索历史，为多步验证、断点续跑和后续 Worker 提供可检索上下文 |
| **四维预算护栏** | 时间、LLM 调用次数、Token 消耗、工具调用次数任一达到阈值即平稳收尾并生成报告 |
| **Scope + 命令策略 + 审批门** | 目标越界、高风险动作与破坏性指令均在 `ToolRegistry` 入口统一拦截并审计 |
| **图驱动报告与攻击链组合** | 从持久化节点与证据渲染报告，自动串联多跳攻击路径并回溯具体验证证据 |

**主要能力一览**：
- **零依赖 & 离线可验证**：纯 CPython 3.11+ 标准库运行（无需 `pip install`）；执行 `./aria-x demo` 无需 API Key 与网络即可在本机 `127.0.0.1` 跑通内置靶场全闭环。
- **多模型路由与确定性测试替身**：原生支持 OpenAI 兼容接口（DeepSeek、GLM、MiniMax、vLLM、Ollama、OpenRouter 等）与 Anthropic，支持按角色覆盖模型（`[llm.role_models]`），并内置 `mock` 与 `scenario` 替身。
- **严格 Scope、多后端沙箱与分级审批**：网络工具发包前强制执行 `Scope.require_url/require_host`（主机/通配/CIDR/区间/`host:port`/URL 前缀/`deny` 优先/单主机限速/重定向逐跳复验/请求级 DNS 钉扎）；支持 `local` / `docker` / `mock` 沙箱与 `auto` / `ask` / `deny` 审批门。
- **竞态探测、证据重放与告警通知（v0.9.0）**：`race_http` 以 `threading.Barrier` 同步 2–20 并发请求并按响应骨架分组检测 TOCTOU 竞态；`http_replay` 委托安全传输栈重放历史证据（自动剥离 `[REDACTED]` 凭据并支持挂接命名会话复测）；`notify_findings` 支持飞书/钉钉/企微/Slack/Telegram/通用 Webhook 脱敏告警（纯标准库，拦截内网/元数据 SSRF）。
- **可靠性控制面、Worker Debrief 与双会话 IDOR 验证（v0.8.0–v0.8.5）**：噪声控制器（`scope.noise_profile = quiet|balanced|aggressive` 含 burst/jitter/429-503 退避与 `http_request` 并发上限）、多 Profile LLM 故障转移与 400 安全拒答自动切换、3 次同参失败循环熔断、细粒度 `safety.approval_rules`（`tool:`/`regex:`/`argv:`）、Scope 非标 IPv4 归一化与 `curl -d`/`-H` 防误杀、Worker Debrief 跨轮防重探，以及零流量双会话越权比对工具 `diff_identity`。
- **全新浅/深双主题三栏离线控制台（v0.7.0）**：原生 HTML/CSS/JS 构建（零 CDN，默认绑定 `127.0.0.1:8787`，支持 Bearer Token 认证）；提供浏览器三语自动识别（`zh-CN` / `ja` / `en`）与左下角语言/主题切换、左侧栏「导入 AI」运行时模型配置（内置 DeepSeek / GLM / MiniMax / Kimi / Qwen / OpenAI / Anthropic / Ollama / Mock 预设，API Key 仅驻留内存）、覆盖度与多跳攻击链视图、大字号直缩放探索图谱、实时 SSE 指挥抽屉（置顶审批队列 + Human Hint）与 Web 断点续跑。
- **AD 套件延续、多跳攻击链与凭据验证（v0.6.0）**：`ad_scan` 扩展 LDAP 匿名绑定与 Kerberos 88 探测；`import_impacket` 零流量解析 secretsdump/getuserspns（哈希值全程脱敏）；`credential_test` 采用三重门控（配置显式开启 + `ask` 审批 + 每主机 5 次锁定）；报告自动组合多跳攻击链；黑板分级压缩与一阶段 Prompt Injection 启发式标记（`safety.injection_markers`）。
- **AD/内网探测、Loot 管道与终端区间授权（v0.5.0–v0.5.1）**：`ad_scan` 将 CIDR 展开为逐地址授权（fail-closed）经容器内 netexec 枚举 SMB 并回流资产图；Loot 管道在工具输出命中高精度凭据形态（含 JWT / GitLab / Slack / Google / API Key）时自动生成事实与提示（值永不入库，操作者提示优先）；终端命令同步支持 CIDR/区间级授权检查与覆盖度视图。
- **扫描结果回流与状态化 HTTP 会话（v0.4.0–v0.4.1）**：`import_scan` 零流量解析 nmap / nuclei / ffuf 结构化输出入库；`http_request` 与 `web_probe` 支持命名 Cookie 会话（值全程脱敏、双账号越权对比）、软 404 归一化、`follow_redirects` 首跳控制与越界重定向截停取证。
- **三语证据报告模板（v0.2.0）**：每次运行在 `runs/<run_id>/` 生成 `report.md`、`report.html` 与 `findings.json`，`aria_x.report.render` 支持显式 `en` / `zh-CN` / `ja` 固定模板（CLI 与 Demo 入口默认英文）。
- **交互式 PTY 会话（v0.1.1）**：支持 `session_open`、`session_send`、`session_read`、`session_close`、`session_list` 受控交互终端会话（高风险，须经 Scope、命令策略与审批门，每次运行上限 4 个并发会话）；详情见 [CHANGELOG.md](CHANGELOG.md)。

---

## 架构与主循环

<p align="center">
  <img src="assets/architecture.zh.svg" alt="ARIA-X v0.9.0 架构与主循环" width="100%">
</p>

单次运行按 `bootstrap → reason → dispatch → worker → persist → report` 主循环推进（详见 [orchestrator.py](src/aria_x/engine/orchestrator.py)），由预算、超时与空转检测控制收敛并在 `persist` 阶段落库审计与 JSONL 事件。

**关键架构边界**：
1. **模型唯一入口**：所有模型请求经 `ModelRouter` 路由，支持按角色覆盖模型（`[llm.role_models]`）。
2. **工具唯一入口**：所有工具调用经 `ToolRegistry.execute` 统一完成 Schema 校验、Scope 鉴权、审批门与审计。
3. **流量隔离与单写并发**：目标探测强制受 `Scope` 约束，`web_search` 仅查公开资料；SQLite WAL 单连接线程安全写入，SSE 通过内存队列订阅不占库锁。详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 快速开始

仅需 **CPython 3.11+**（推荐 3.12），无需 `pip install`。

### 1. 离线演示（零 API Key、零网络）

```bash
git clone https://github.com/01NGVI-QINGYI/ARIA-X.git
cd ARIA-X
./aria-x --version
./aria-x demo                 # 本机 127.0.0.1 启动教学靶场并跑通 Planner→Worker→Finding→Report
./aria-x demo --serve         # 演示结束后启动本地 Web 控制台（127.0.0.1:8787）；另支持 --keep / --quiet
```

### 2. 配置模型、运行与启动 Web 控制台

```bash
./aria-x init                 # 生成 configs/aria-x.toml（至少配置 scope.authorized=true、targets 与 [llm]）
export ARIA_X_API_KEY="your-api-key"
./aria-x doctor --llm         # 校验配置、目录、沙箱与模型连通性

# 在本机隔离实验环境执行验证任务
./aria-x -c configs/aria-x.toml run --name "Local lab" --goal "验证本机靶场配置边界与路径处理，输出证据与建议。"

# 启动本地 Web 控制台（127.0.0.1:8787，支持左侧「导入 AI」运行时切换模型、浅/深双主题与断点续跑）
export ARIA_X_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
./aria-x serve --open
```

### 3. 常用命令速查

| 命令 | 说明 |
| :--- | :--- |
| `aria-x init` / `demo` | 生成 `configs/aria-x.toml` / 运行离线端到端演示（`--keep`、`--serve`、`--quiet`） |
| `aria-x run --goal ...` | 按配置与目标无头运行一次验证任务 |
| `aria-x run --resume [RUN_ID]` | 断点续跑（崩溃/预算耗尽/取消后保留 run id 与已花预算继续） |
| `aria-x serve [--open]` | 启动本地 Web 控制台（默认绑定 `127.0.0.1:8787`） |
| `aria-x doctor [--llm]` / `tools [--json]` | 环境与模型自检 / 列出全部 35 个内置工具、风险与 Scope 要求 |
| `aria-x projects / graph / report / export` | 查询项目、图摘要、报告路径（支持 `report <run_id>`、`report --project-id <id>`，只读 SQLite）或导出 JSON |

全局参数：`-c/--config <path>`、`--version`；退出码：`0` 完成、`1` 未完成、`2` 配置/参数错误、`130` 人工中断。

---

## 配置示例

完整模板见 [configs/aria-x.example.toml](configs/aria-x.example.toml)。环境变量支持覆盖 `ARIA_X_PROVIDER`、`ARIA_X_BASE_URL`、`ARIA_X_API_KEY`、`ARIA_X_MODEL`、`ARIA_X_DATA_DIR`、`ARIA_X_AUTH_TOKEN`、`ARIA_X_SANDBOX`、`ARIA_X_APPROVAL`。

<details>
<summary>展开完整核心配置示例（TOML）</summary>

```toml
name = "Local lab engagement"
data_dir = "data"
runs_dir = "runs"

[scope]
authorized = true
targets = ["127.0.0.1"]       # 支持精确主机、通配域名（*.example.test）、CIDR（10.0.0.0/24）、host:port、URL 前缀
deny = []                     # deny 规则优先于 targets
allow_private = true
allow_loopback = true
max_rps = 3.0
# noise_profile = "balanced"  # 可选：quiet | balanced | aggressive（突发/并发/抖动/429-503 退避）

[llm]
provider = "openai"           # mock | scenario | openai | anthropic | ollama
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
temperature = 0.2
max_tokens = 4096
max_retries = 2
tool_mode = "auto"            # auto | native | prompt

# 其他 Provider（或直接在 Web 控制台左侧「导入 AI」运行时切换）：
# DeepSeek:   provider = "openai", base_url = "https://api.deepseek.com/v1", model = "deepseek-v4-pro"
# GLM:        provider = "openai", base_url = "https://open.bigmodel.cn/api/paas/v4", model = "glm-5.4"
# MiniMax:    provider = "openai", base_url = "https://api.minimaxi.com/v1", model = "MiniMax-M4"
# Anthropic:  provider = "anthropic", base_url = "https://api.anthropic.com", model = "claude-sonnet-5-5"
# OpenAI:     provider = "openai", base_url = "https://api.openai.com/v1", model = "gpt-6.3-astra"
# Ollama:     provider = "ollama", base_url = "http://127.0.0.1:11434/v1", model = "qwen4" (本地无需 API Key)
# 多 Profile 故障转移链（v0.8.0，可选）：
# chain = ["primary", "backup"]
# rotate = false
# [llm.profiles.primary]
# provider = "openai"
# base_url = "https://api.deepseek.com/v1"
# model = "deepseek-flash"

[budget]
max_seconds = 1800
max_llm_calls = 160
max_tokens = 1200000
max_tool_calls = 400
max_steps_per_task = 18
max_intents_per_reason = 3
max_concurrency = 2
max_total_intents = 40
max_specialist_depth = 2

[sandbox]
backend = "local"             # local | docker | mock
image = "kalilinux/kali-rolling"
network = "none"              # 示例与 init 模板预设 "none"（SandboxConfig 代码默认 "bridge"）
timeout = 120
max_output = 20000

[safety]
approval = "auto"             # auto | ask | deny
block_destructive = true
redact_secrets = true
loot_hints = true             # 工具输出命中高精度凭据形态时自动生成事实+提示（值永不入库）
injection_markers = true      # 一阶段 Prompt Injection 启发式标记
credential_testing = false    # 需与 approval = "ask" 同时启用才开放 credential_test
allow_public_targets = true   # false 时拒绝公网目标（fail-closed）
max_command_seconds = 120
# approval_rules = [{ match = "argv:nmap", action = "allow", name = "allow-recon" }]
# notify_provider = "feishu"    # feishu | dingtalk | wecom | slack | telegram | generic
# notify_webhook_url = ""       # 仅允许 https://（或 localhost http://），外发前自动脱敏

[server]
host = "127.0.0.1"
port = 8787
auth_token = ""               # 推荐通过 ARIA_X_AUTH_TOKEN 注入

[engine]
language = "zh"
bootstrap = true
max_idle_rounds = 2
retry_failed_tasks = 1
```

</details>

## 内置工具目录（35 个）

| 类别 | 工具名称 | 风险与安全约束 |
| :--- | :--- | :--- |
| **终端与文件** | `terminal_exec` (high)、`file_read` (medium)、`file_write` (high)、`file_list` (low) | 沙箱隔离 + Path Jail + 命令策略与 CIDR/区间检查 |
| **交互会话（PTY）** | `session_open` (high)、`session_send` (high)、`session_read`、`session_close`、`session_list` | 受控交互终端；同套 Scope 与命令策略，最多 4 并发 |
| **目标网络探测** | `http_request`、`dns_lookup`、`port_scan` (high)、`tls_probe`、`web_probe`、`race_http` (medium)、`http_replay` (medium) | 每次调用前强制 `Scope` 白名单、限速、重定向复验与 DNS 钉扎 |
| **扫描与离线回流** | `import_scan` (medium)、`import_impacket` (medium)、`diff_identity` (low) | 解析 nmap/nuclei/ffuf 与 Impacket 输出、双会话越权比对；零网络流量、哈希脱敏 |
| **AD/内网与凭据验证** | `ad_scan` (high)、`credential_test` (critical, opt-in) | `ad_scan`（SMB/LDAP/Kerberos）逐地址 fail-closed；`credential_test` 三重门控 |
| **外部资料检索** | `web_search` | 仅查公开资料，不接触测试目标 |
| **黑板与图谱** | `add_fact`、`add_finding`、`add_asset`、`anchor_node`、`graph_query` | 状态图节点、边、资产锚点与证据写入 |
| **计划与记忆** | `todo_update`、`search_traces`、`memory_store`、`memory_search` | 跨唤醒计划维护与零依赖 CJK TF-IDF 轨迹检索 |
| **专家协作与通知** | `delegate_specialist`、`prove_goal`、`scope_check`、`notify_findings` (low) | 窄问题子代理委托、目标验证、Scope 自检与脱敏 Webhook 通知 |

各工具参数 Schema 与示例见 [docs/TOOLS.md](docs/TOOLS.md)。

---

## 控制台预览与报告产物

v0.9.0 本地 Web 控制台基于原生 HTML/CSS/JS（零 CDN、纯 DOM），支持**浅/深双主题**与**中/英/日自动识别**（下方为隔离合成数据 `10.10.0.0/28` / `*.lab.test`；总览界面见页首）：

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-graph.zh.png" alt="ARIA-X v0.9.0 探索图谱（深色主题）" width="100%"><br>
      <sub><strong>探索图谱（深色主题）</strong>：大字号分层卡片、滚轮直缩放、节点血缘高亮与详情检查器</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-coverage.zh.png" alt="ARIA-X v0.9.0 覆盖度与攻击链视图" width="100%"><br>
      <sub><strong>覆盖度与攻击链</strong>：实时覆盖率圆环、未探测优先清单与可跳转图谱的多跳攻击链</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-findings.zh.png" alt="ARIA-X v0.9.0 安全发现与证据锚点" width="100%"><br>
      <sub><strong>安全发现与证据锚点</strong>：严重度分级排序、CVSS/置信度与「在血缘图谱定位」跳转</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-ai-import.zh.png" alt="ARIA-X v0.9.0 导入 AI 模型配置弹窗" width="100%"><br>
      <sub><strong>导入 AI 模型配置</strong>：9 厂商官方预设、模型芯片与内存级 API Key 管理</sub>
    </td>
  </tr>
</table>

每次运行在 `runs/<run_id>/` 生成三份结构化产物：`report.md`（含摘要、发现、验证路径与多跳攻击链）、`report.html`（无 CDN 自包含深色报告）与 `findings.json`。

---

## 状态图、执行控制与部署验证

- **统一 15 表状态图**：以 SQLite WAL 将探索图（`nodes/edges`）与共享资产图（`assets/anchors`）合一；一条 `Finding` 同时承载事实、结论节点与资产锚点。
- **执行控制与定位**：强制校验 `scope.authorized = true` 且 `targets` 非空；工具层统一执行 Scope、命令策略与 `auto/ask/deny` 审批门；进程级隔离使用 Docker 后端（模板默认 `network = "none"`，代码默认 `"bridge"`）；聚焦单机研究（非分布式集群），已支持一阶段 `safety.injection_markers` 与 CLI/Web 断点续跑。详见 [docs/SECURITY.md](docs/SECURITY.md) 与 [docs/ROADMAP.md](docs/ROADMAP.md)。

<details>
<summary>展开 15 表 SQLite 状态图结构</summary>

```text
projects ── runs ── tasks
   ├── nodes (goal / intent / fact / finding / hint / note / guide)
   │     └── edges (spawns / yields / derived_from / proves / supports / depends_on)
   │           └── anchors ── assets (root_domain / subdomain / host / ip / service / endpoint / app / share / user / credential / artifact)
   ├── todos / traces / evidence (SHA-256) / approvals / audit
```

</details>

**Docker 运行与测试验证门**（镜像仅含标准库核心；Compose 启动强制要求非空 `ARIA_X_AUTH_TOKEN`，详见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)）：

```bash
docker build -f docker/Dockerfile -t aria-x:0.9.0 .
mkdir -p data runs
docker run --rm -p 127.0.0.1:8787:8787 --user "$(id -u):$(id -g)" \
  -e ARIA_X_AUTH_TOKEN="$(openssl rand -hex 16)" \
  -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" aria-x:0.9.0

bash scripts/verify.sh          # 运行全部 554 个单元测试 + 离线端到端 demo（无需网络与 API Key）
bash scripts/dev.sh test        # 仅运行单元测试 · bash scripts/dev.sh doctor（环境自检）
```

---

## 文档导航与项目结构

| 文档路径 | 内容说明 |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/FUSION.md](docs/FUSION.md) | 模块职责、15 表 Schema、HTTP API · 与上游三项目的逐项架构映射 |
| [docs/TOOLS.md](docs/TOOLS.md) · [docs/SECURITY.md](docs/SECURITY.md) | 35 个内置工具 Schema 与风险 · 威胁模型、脱敏与漏洞披露 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/ROADMAP.md](docs/ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md) | 部署与排障 · 路线图 · 版本变更记录 |

<details>
<summary>展开项目目录结构</summary>

```text
ARIA-X/
├── aria-x                     # 免安装启动器（自动定位 Python 并设置 PYTHONPATH）
├── pyproject.toml             # 包元数据配置（无第三方运行时依赖）
├── src/aria_x/                # cli / config / models / events / store / engine / agents / tools (35 个内置工具) / llm / memory / report / server / web
├── tests/                     # 554 个单元与集成测试
├── examples/                  # 本机离线教学靶场、演示配置与确定性剧本
├── configs/                   # 配置文件模板
└── docs/                      # 架构、融合映射、工具手册、安全模型、部署与路线图
```

</details>

---

## 致谢与许可证声明

- **上游思想来源**：致谢 **ARTEX**（[Autumn-27](https://github.com/Autumn-27)，`0.3.15` / AGPL-3.0，含 [Norma](https://github.com/Autumn-27/Norma)、[ScopeSentry](https://github.com/Autumn-27/ScopeSentry)）、**Cairn**（[起零衍迹 / oritera](https://github.com/oritera/Cairn)，`0.2.1` / AGPL-3.0）与 **PentAGI**（[VXControl](https://github.com/vxcontrol/pentagi)，`v2.2.0` / MIT）。ARIA-X 以 Python 标准库独立实现其融合架构，归属与许可文本见 [NOTICE.md](NOTICE.md) 与 [THIRD_PARTY.md](THIRD_PARTY.md)。
- **开源许可证（AGPL-3.0-or-later）**：完整条款见 [LICENSE](LICENSE)。依据 AGPL-3.0 第 13 条，若作为网络服务提供须提供对应完整源码，分发镜像/二进制须附带 `LICENSE` 与 `NOTICE.md`。
- **使用边界与免责声明（作者补充约定）**：
  - **允许**：源码阅读、架构学习、安全教学、学术研究，以及在**完全隔离的本地实验环境**中进行原理验证与项目自身改进。
  - **严禁**：**严禁**对任何网站、在线服务或联网系统进行扫描、探测、利用或攻击（**无论是否归你所有或获授权**）；**严禁**用于真实渗透测试、红蓝演练、生产系统或任何违法/破坏性活动。
  - **合规与免责**：使用者自行承担所在法域合规责任（含中国大陆《网络安全法》《数据安全法》《个人信息保护法》等）。软件按“原样（AS IS）”提供，不作任何担保，作者不对使用产生的任何损失或法律后果负责；下载或运行即视为同意全部条款。

---

<p align="center">
  <sub>ARIA-X v0.9.0 · AGPL-3.0-or-later · Project by 01NGVI-QINGYI · 仅限本地隔离环境学习与研究</sub>
</p>
