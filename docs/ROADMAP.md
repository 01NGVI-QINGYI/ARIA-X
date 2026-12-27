# ARIA-X 路线图

本文件区分三件事：**已经能用的**、**下一步要做的**、**明确不做的**。
未实现的内容不会出现在 README 的"特性"里。

## 已实现（截至 v0.9.0）

### 引擎与状态

- [x] SQLite 持久化：项目、运行、节点、边、资产、锚点、todo、任务、轨迹、证据、消息、
      审计、审批、kv（`store/schema.py`）。
- [x] 双图模型：探索图（nodes/edges）+ 资产图（assets/anchors）。
- [x] planner 唯一意图生成；intent 去重/上限；todo 依赖调度。
- [x] bootstrap → reason → dispatch → explore → persist → report 主循环。
- [x] 预算：时间、LLM 调用、token、工具调用、intent 总数、并发、专家深度。
- [x] 运行状态 `completed/budget/cancelled/failed`；预算耗尽仍出报告。
- [x] **审批门强制**：`high`/`critical` 工具在 `safety.approval=ask` 时阻塞等待人工批准，
      `deny` 直接拒绝，`auto` 放行；决定写审批表与审计。
- [x] 后台运行、停止、状态查询；进程内 Run 注册表。
- [x] 事件总线 + JSONL + SSE 重放；secret redaction。
- [x] 项目导出 JSON。

### 模型

- [x] OpenAI 兼容 provider（DeepSeek/vLLM/Ollama 等），原生 tool calling。
- [x] Anthropic provider。
- [x] `mock` provider（列表/policy）。
- [x] `scenario` provider（JSON 脚本、角色队列、子串匹配、循环/内联 JSON）。
- [x] JSON 契约解析与重试；分角色模型；token 用量估算。

### 工具

- [x] 35 个工具：终端/文件、HTTP/DNS/端口/TLS/Web 探测、外部搜索、黑板、资产、
      计划、轨迹、记忆、专家委派、目标证明、scope 诊断。
- [x] 工具注册/参数校验/取消检查/异常边界。
- [x] `Scope`：主机/通配/CIDR/URL 前缀/deny/回环/私网/限速。
- [x] 沙箱：`local`、`docker`（一次性容器）、`mock`；破坏性命令策略。
- [x] workdir jail、输出截断、证据与轨迹记录。

### Agent

- [x] planner / bootstrap / worker / specialist（researcher/coder/adviser/memorist）/
      reporter 规格与 worker 运行时。
- [x] 专家委派深度限制。
- [x] 角色提示词与 JSON 契约。

### 报告与界面

- [x] `report.md`、自包含 `report.html`、`findings.json`。
- [x] 零依赖 TF-IDF 记忆检索。
- [x] HTTP API（项目/图/轨迹/审计/报告/运行/停止/hint/审批/导出/SSE）。
- [x] 无框架、无 CDN 的 Web 控制台（随 server 落地；截图待界面定稿后补充）。
- [x] 可选 Bearer token；默认绑定 `127.0.0.1`。

### 工程与合规

- [x] 标准库零依赖；Python 3.11+。
- [x] `unittest` 测试套件 + 离线 E2E（真实目标 + 真实引擎 + 脚本策略）。
- [x] `scripts/bootstrap.sh`、`dev.sh`、`verify.sh`（无 pip、无网络）。
- [x] Dockerfile / compose / Kali 沙箱文档。
- [x] AGPL-3.0 LICENSE、NOTICE、THIRD_PARTY、FUSION 映射。
- [x] 中文 README + English README；架构/工具/安全/部署文档。

### v0.2.0 – v0.9.0 新增

- [x] 三语 Web 控制台与报告（en / zh-CN / ja），语言切换持久化。
- [x] SSE 迁移到 Header 认证（`Authorization: Bearer` / `X-ARIA-X-Token`）+ `Last-Event-ID` 续传。
- [x] 配置导出脱敏：`save()` 只写不可加载的公开快照；`save_private()` 才是可重载本地配置（0o600）。
- [x] PTY 会话加固：base env、cwd jail、mock 后端禁用交互会话。
- [x] scope 覆盖非 HTTP 目标：`ssh user@host`、UNC、`--host` 等命令形态的主机提取与授权。
- [x] DNS 钉扎：连接使用本次授权判定的地址，未解析主机拒绝连接（按请求绑定，交错授权已修）。
- [x] `docker rm -f $(docker ps -aq)` 等批量删除与 prune 家族被破坏性策略拦截。
- [x] 报告攻击路径图（Mermaid + 内联 SVG，按严重度着色，三语本地化）。
- [x] 断点续跑：`aria-x run --resume`（保留 run id，预算/用量/未完成 intent 续计）。
- [x] OpenAI/Anthropic 无工具调用的流式输出（截断/非 SSE 按可重试错误处理）。
- [x] 状态化 HTTP 会话：`http_request(session=...)` 命名 CookieJar（值全程脱敏）、
      `follow_redirects` 首跳控制、越界重定向优雅截停取证（0.4.0）。
- [x] `import_scan`：nmap/nuclei/ffuf 结构化回流（工具 #28，零网络流量）（0.4.0）。
- [x] `web_probe` 软 404 基线（正文哈希 + 标记归一化）与同源端点候选入库；
      可选 `session` 探测认证后端点（0.4.0/0.4.1）。
- [x] 黑板上下文覆盖率感知：未探测资产优先占用展示位（0.4.1）。
- [x] 重定向凭证剥离按 (scheme, netloc) 比较（https→http 降级不带出凭证）；
      中间 3xx 跳的 Set-Cookie 汇总入结果（0.4.1）。
- [x] CI（GitHub Actions，Python 3.11/3.12 双矩阵）。
- [x] **Loot 管道（v0.5.0）**：工具输出命中高精度凭据形态自动生成事实+提示；只扫输出侧（自触发防护）、值永不入库、逐证据去重、操作者提示优先。
- [x] **AD/内网探测（v0.5.0）**：`ad_scan`（netexec smb）：CIDR 逐地址授权（fail-closed，修复终端启发式的范围绕过）、JSON 回流 host/share/user 资产、零解析响亮失败。
- [x] **覆盖度视图（v0.5.0）**：planner 上下文展示从未探测过的资产（审计聚合单查询）；打包一致性测试自动校验徽章/版本/工具数与仓库实态。
- [x] **终端区间授权与 Loot 扩充（v0.5.1）**：terminal CIDR/横杠区间级授权、doctor netexec 检查、JWT/GitLab/Slack/Google 凭据形态与脱敏超集。
- [x] **AD 套件延续、攻击链组合器与凭据验证（v0.6.0）**：`ad_scan` LDAP/Kerberos、`import_impacket`、三重门控 `credential_test`、报告多跳攻击链组合、黑板分级压缩与 Prompt Injection 标记（phase 1）。
- [x] **Web 控制台全面重构与控制面补齐（v0.7.0）**：浅/深双主题三栏离线控制台、Coverage & 攻击链视图、大字号直缩放探索图谱、SSE 动效实时指挥抽屉、左侧栏导入 AI 模型弹窗（支持 DeepSeek/GLM/MiniMax/Kimi/Qwen/OpenAI/Anthropic/Ollama/Mock）以及 `/api/projects/<id>/coverage`、`/resume`、`/api/config/llm` 接口。
- [x] **可靠性与控制面加固（v0.8.0）**：噪声控制器（`scope.noise_profile = quiet|balanced|aggressive`）、多 Profile LLM 故障转移链与 400 安全拒答自动切换、3 次同参失败循环熔断、细粒度 `safety.approval_rules`（`tool:`/`regex:`/`argv:`，含包装器剥离与 `critical` 不可放行）、Scope 非标 IPv4 归一化与 `curl -d` 正文剥离。
- [x] **Worker Debrief、双会话 IDOR 比对与并发收口（v0.8.5）**：Worker Debrief 结构化字段全链路持久化到 planner `## DEBRIEF` 段（跨轮不消费）、零流量双会话越权比对工具 `diff_identity`（#32）、`http_request` 复用 `Scope.slot()` 启用 `max_in_flight` 并发上限、`curl -H` 引号边界保留。
- [x] **竞态探测、证据重放与告警通知（v0.9.0）**：`race_http`（#33，`threading.Barrier` 并发同步、响应骨架分组、禁重定向与代理隔离）、`notify_findings`（#34，飞书/钉钉/企微/Slack/Telegram/通用 Webhook，脱敏与 SSRF 防护）、`http_replay`（#35，委托安全传输栈重放证据、`[REDACTED]` 凭据剥离、可选命名会话 CookieJar）。

## 下一步（v0.9.x / v1.0 规划）

### 安全与正确性

- [ ] **审批超时与自动拒绝**：在现有 `safety.approval_rules` 之上补齐审批等待超时策略。
- [ ] **高风险动作二次确认与专用分类器**：在现有 phase-1 `safety.injection_markers` 之上增强不可信数据隔离。
- [ ] **per-run 网络策略文档化**：Docker 网络与 scope 的组合矩阵、隔离 lab 参考拓扑。
- [ ] **`race_http` 增强**：补齐 `dnspin.pin_resolution` 与可选 `session=`/`headers=` 认证态竞态探测。

### 能力

- [ ] **更多工具**：OpenAPI/GraphQL 探测、JWT 解析、截图证据
      （需要可选的 headless 浏览器，保持标准库默认路径不受影响）。
      （有界目录/端点发现已由 v0.4.x 的 `web_probe` 升级与 `import_scan` 覆盖。）
- [ ] **多目标项目**：一个项目内按资产分组并行，当前并发是全局 intent 级。
- [ ] **报告 PDF**：在零依赖前提下不引入重库；优先提供"用浏览器打印"的说明。
- [ ] **更细的预算**：按角色/工具类别配额，当前是全局维度。

### 体验

- [ ] Web 控制台截图、GIF、演示视频；
- [ ] `aria-x import`：从 JSON 导出恢复只读项目视图；
- [ ] 更友好的 `doctor` 输出（依赖图、端口占用、模型延迟）。

### 工程

- [ ] 覆盖率门槛与核心路径的 property-based 测试（仍用标准库）；
- [ ] 发布流程：版本号、CHANGELOG、容器镜像签名/SBOM；
- [ ] 性能：大图（>10k 节点）下的 `graph_overview` 分页与索引调优。

### 后续能力候选

- [ ] **覆盖度前沿完整版**：资产 × 探针 × 认证态矩阵视图（目前已有未探测资产聚合与 `diff_identity`）。
- [ ] **AD 深度枚举与黄金夹具**：扩展更多 AD 只读模块与回归夹具。

## 明确不做

- **自动化武器化/大规模利用**：不提供蠕虫化传播、批量 0day 利用、持久化后门、
  凭据大规模窃取等功能。ARIA-X 的定位是授权评估与证据生产。
- **规避检测/反取证**：不做 stealth、日志清除、EDR 绕过、C2 隐藏。
- **未授权目标发现**：不做互联网资产测绘、随机 IP 扫描、Shodan 式发现。
- **多租户 SaaS**：当前是单机单团队工具；不做公网多租户控制面。
- **内置漏洞库/exploit 数据库**：模型可以生成 payload，但 ARIA-X 不分发 exploit 集合。
- **替代人工授权判断**：`scope.authorized=true` 是人的声明，工具不会替你获得授权。

## 如何贡献

1. 先读 [CONTRACTS.md](CONTRACTS.md) 与 [ARCHITECTURE.md](ARCHITECTURE.md)；
2. 一个 PR 只做一件事；新增工具必须带 schema、风险标注与测试；
3. 网络相关代码必须先 scope 后 I/O；不得引入第三方 Python 依赖；
4. 文档改动必须与代码一致；不要写"计划中"的功能到 README 的特性里；
5. 许可证：贡献以 AGPL-3.0 授权；涉及上游代码必须先讨论归属。
