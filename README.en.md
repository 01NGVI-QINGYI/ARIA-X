<p align="right">
  <a href="README.md">简体中文</a> · <strong>English</strong> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <img src="assets/console-shield-logo.svg" width="96" alt="ARIA-X unified console shield logo">
</p>

<h1 align="center">ARIA-X</h1>

<p align="center">
  <strong>Autonomous Reasoning &amp; Investigation Agent, eXtended</strong><br>
  Evidence-driven security research, from autonomous planning to auditable findings and reports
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
  <strong>▶ Live Interactive Demo (GitHub Pages): <a href="https://01ngvi-qingyi.github.io/ARIA-X/">Launch ARIA-X v0.9.0 Web Console →</a></strong><br>
  <sub>Browser-only sandbox · synthetic lab data · live simulated run, zoomable graph, approvals, Import AI, Light/Dark &amp; en/zh/ja</sub>
</p>

<p align="center">
  <a href="https://01ngvi-qingyi.github.io/ARIA-X/">
    <img src="assets/console-overview.png" alt="ARIA-X v0.9.0 local Web Console overview (Light theme) — click to launch live interactive demo" width="100%">
  </a>
</p>
<p align="center">
  <sub>Click screenshot to launch the live browser demo · zero-CDN three-column console · full release notes in <a href="CHANGELOG.md">CHANGELOG.md</a></sub>
</p>

---

## What ARIA-X Is

**ARIA-X brings autonomous reasoning, controlled tool execution, and evidence management together in a traceable security-research workflow.** Built for local and isolated labs, it runs on the Python standard library and persists each investigation step as structured state and inspectable evidence.

Each verification engagement follows an auditable **directed state-space search**:
- **Origin**: local test assets explicitly permitted by the configured `Scope`;
- **Goal**: reproducible findings backed by verifiable evidence;
- **Path**: hypotheses (`Intent`) proposed by the `Planner` and investigated by `Worker` agents via controlled tools, recorded step by step in a persistent graph.

**Core principle: every investigation step has a purpose, a boundary, and an evidence trail.**

> The Planner defines investigation intent while Workers perform scoped validation and evidence collection. The `Fact / Intent / Finding` blackboard and persistent graph capture the process; execution budgets, `Scope` allowlists, command policies, and approval gates govern tool use. The result is an inspectable chain of findings, traces, and reports.

---

## Architectural Lineage & Fusion

<p align="center">
  <img src="assets/lineage.svg" alt="ARIA-X architectural lineage and fusion" width="100%">
</p>

| Layer | Source | Fusion &amp; Added Safeguards | Path |
| :--- | :--- | :--- | :--- |
| **State &amp; Search** | **Cairn** | `Fact/Intent/Hint` blackboard &amp; OODA → SQLite WAL &amp; asset anchors | `store/` `engine/` |
| **Orchestration** | **ARTEX** | Planner intents, dual graph &amp; Todos → 15-table schema &amp; 4D budgets | `engine/` `report/` |
| **Execution &amp; LLM** | **PentAGI** | Specialists, router &amp; sandbox → stdlib clients, CJK TF-IDF &amp; Scope gate | `agents/` `tools/` `llm/` |
| **Control &amp; UI** | **Native** | Offline demo, Light/Dark zero-CDN SPA → loopback default, redaction &amp; audit | `server/` `web/` |

See [docs/FUSION.md](docs/FUSION.md) for the full comparison.

---

## Core Features & State-Space Reasoning

ARIA-X combines context-aware agent reasoning with explicit state, execution policies, and auditability. It forms investigation intents, validates hypotheses through guarded tools, records facts, and builds reports directly from persisted evidence. **Autonomy drives exploration; structured evidence explains the results.**

| Design Mechanism | Problem Solved |
| :--- | :--- |
| **Planner as the intent authority** | Centralizes investigation direction in traceable `Intent` nodes and gives Workers clear validation objectives |
| **Dual graphs (exploration vs. assets)** | Separates unverified hypotheses ("what we think") from confirmed environment state ("what exists") |
| **Fact / Intent / Hint blackboard** | Every decision records its inputs, evidence hashes, and provenance, with tiered compaction and coverage awareness |
| **Cross-wakeup Todo chain & traces** | Preserves task dependencies and investigation history for multi-step validation, resume, and subsequent Workers |
| **Four-dimensional budgets** | Reaching any ceiling (wall time, LLM calls, tokens, or tool calls) triggers a clean wrap-up and report |
| **Scope + command policy + approval** | Out-of-scope targets, risky tools, and destructive commands are intercepted and audited at `ToolRegistry.execute` |
| **Graph-driven reports & attack chains** | Renders reports directly from persisted nodes and evidence, composing multi-hop verification paths |

**Key capabilities**:
- **Zero-Dependency & Offline Verifiable**: Pure CPython 3.11+ standard library (no `pip install` needed). `./aria-x demo` launches a local teaching target on `127.0.0.1` with zero API key or internet access and completes the full `Planner → Worker → Finding → Report` loop deterministically.
- **Multi-Provider LLM Routing & Deterministic Doubles**: Native OpenAI-compatible (DeepSeek, GLM, MiniMax, vLLM, Ollama, OpenRouter) and Anthropic clients, per-role model overrides (`[llm.role_models]`), plus `mock` and `scenario` test doubles.
- **Enforced Scope, Sandboxes & Approval Gate**: Network tools call `Scope.require_url/require_host` before sending packets (exact hosts, wildcards, CIDRs, dash ranges, `host:port`, URL prefixes, `deny` precedence, per-host rate limits, hop-by-hop redirect re-auth, per-request DNS pinning); supports `local` / `docker` / `mock` sandboxes and `auto` / `ask` / `deny` approval modes.
- **Race Testing, Evidence Replay & Alert Notifications (v0.9.0)**: `race_http` dispatches 2–20 `threading.Barrier`-synchronized requests and groups response skeletons to detect TOCTOU races; `http_replay` delegates to the guarded HTTP transport stack to replay saved evidence (stripping `[REDACTED]` credentials with optional named session cookies); `notify_findings` sends redacted alerts to Feishu/DingTalk/WeCom/Slack/Telegram/generic webhooks (stdlib-only, blocking internal/metadata SSRF).
- **Reliability Control Plane, Worker Debrief & Dual-Session IDOR Diff (v0.8.0–v0.8.5)**: Noise governor (`scope.noise_profile = quiet|balanced|aggressive` with burst/jitter/429-503 backoff and `http_request` in-flight capping), multi-profile LLM failover chain with 400 safety-refusal switching, 3-strike identical-args fail-loop circuit breaker, fine-grained `safety.approval_rules` (`tool:`/`regex:`/`argv:`), non-standard IPv4 normalization with `curl -d`/`-H` false-positive fixes, persistent Worker Debrief across planner rounds, and offline dual-session `diff_identity`.
- **Redesigned Light & Dark Three-Column Offline Console (v0.7.0)**: Native HTML/CSS/JS SPA (zero CDN, bound to `127.0.0.1:8787` by default with optional Bearer auth), featuring browser language auto-detection (`zh-CN` / `ja` / `en`) and bottom-left language/theme switches, left-sidebar `Import AI` runtime modal (DeepSeek / GLM / MiniMax / Kimi / Qwen / OpenAI / Anthropic / Ollama / Mock presets with memory-only API keys), Coverage & Attack Chains view, direct-zoom Exploration Graph, live SSE tactical drawer (Approval Queue + Human Hint), and web checkpoint resume.
- **AD Suite Continuation, Attack Chains & Opt-in Credential Testing (v0.6.0)**: `ad_scan` adds LDAP anonymous bind and Kerberos port 88 probing; `import_impacket` ingests `secretsdump`/`getuserspns` with zero network traffic and redacted hashes; `credential_test` enforces triple gating (config flag + `ask` approval + 5-failure lockout); reports compose multi-hop attack chains; tiered blackboard compaction and phase-1 prompt-injection markers (`safety.injection_markers`).
- **AD Probing, Loot Pipeline & Terminal Range Auth (v0.5.0–v0.5.1)**: `ad_scan` runs netexec SMB enumeration with fail-closed per-address CIDR authorization; the Loot pipeline detects high-precision credential shapes (JWT / GitLab / Slack / Google / API keys) in tool OUTPUT and emits a fact + hint (values never stored; operator hints outrank automated ones); coverage-aware planning and terminal CIDR/dash-range scope checks.
- **Scan Ingestion & Stateful HTTP Sessions (v0.4.0–v0.4.1)**: `import_scan` ingests nmap / nuclei / ffuf output with zero network traffic; `http_request` and `web_probe` support named cookie sessions (values redacted end-to-end, dual-account differential testing), soft-404 normalization, `follow_redirects` first-hop control, and out-of-scope redirect evidence.
- **Trilingual Evidence Report Templates (v0.2.0)**: Every run writes `report.md`, `report.html`, and `findings.json` under `runs/<run_id>/`; `aria_x.report.render` supports explicit `en` / `zh-CN` / `ja` templates while CLI and Demo entry points default to English.
- **Interactive PTY Sessions (v0.1.1)**: Guarded `session_open`, `session_send`, `session_read`, `session_close`, and `session_list` sessions (high risk; enforced by Scope, command policy, and approvals; capped at 4 concurrent per run); see [CHANGELOG.md](CHANGELOG.md).

---

## Architecture & Main Loop

<p align="center">
  <img src="assets/architecture.svg" alt="ARIA-X v0.9.0 architecture and main loop" width="100%">
</p>

Each run follows the `bootstrap → reason → dispatch → worker → persist → report` main loop ([orchestrator.py](src/aria_x/engine/orchestrator.py)), bounded by budgets, timeouts, and idle guards, with audit logs and JSONL events written on `persist`.

**Architectural invariants**:
1. **Single LLM entry point**: All model calls route through `ModelRouter` with per-role overrides (`[llm.role_models]`).
2. **Single tool entry point**: All tools execute via `ToolRegistry.execute` for schema validation, Scope authorization, approvals, and auditing.
3. **Traffic isolation & single-writer WAL**: Target I/O is gated by `Scope`, while `web_search` queries public sources only; one thread-safe SQLite WAL connection persists state while SSE streams use in-memory queues without holding DB locks. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Quick Start

Requires **CPython 3.11+** (3.12 recommended); no `pip install` needed.

### 1. Offline End-to-End Demo (Zero API Key, Zero Network)

```bash
git clone https://github.com/01NGVI-QINGYI/ARIA-X.git
cd ARIA-X
./aria-x --version
./aria-x demo                 # starts local 127.0.0.1 teaching target and runs Planner→Worker→Finding→Report
./aria-x demo --serve         # opens local Web Console (127.0.0.1:8787) afterward; also supports --keep / --quiet
```

### 2. Configure a Model, Run & Launch the Web Console

```bash
./aria-x init                 # creates configs/aria-x.toml (set scope.authorized=true, targets, and [llm])
export ARIA_X_API_KEY="your-api-key"
./aria-x doctor --llm         # verifies config, directories, sandbox, and live model call

# Run a scoped verification inside your isolated local lab
./aria-x -c configs/aria-x.toml run --name "Local lab" --goal "Verify config boundaries and path handling, with reproducible evidence."

# Launch the local Web Console (127.0.0.1:8787 · Light/Dark themes · sidebar Import AI · checkpoint resume)
export ARIA_X_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
./aria-x serve --open
```

### 3. CLI Quick Reference

| Command | Description |
| :--- | :--- |
| `aria-x init` / `demo` | Write starter `configs/aria-x.toml` / run offline localhost demo (`--keep`, `--serve`, `--quiet`) |
| `aria-x run --goal ...` | Run a headless verification session with the configured scope and goal |
| `aria-x run --resume [RUN_ID]` | Resume an interrupted/budget-exhausted run (keeps run id and spent budget) |
| `aria-x serve [--open]` | Start the local Web Console (`127.0.0.1:8787` by default) |
| `aria-x doctor [--llm]` / `tools [--json]` | Run diagnostics / list all 35 built-in tools with risk levels and Scope requirements |
| `aria-x projects / graph / report / export` | Inspect projects, graph summaries, reports (`report <run_id>`, `report --project-id <id>`, read-only SQLite), or JSON exports |

Global flags: `-c/--config <path>`, `--version`. Exit codes: `0` success, `1` incomplete, `2` config/argument error, `130` interrupted.

---

## Configuration Example

Full template in [configs/aria-x.example.toml](configs/aria-x.example.toml). Environment overrides: `ARIA_X_PROVIDER`, `ARIA_X_BASE_URL`, `ARIA_X_API_KEY`, `ARIA_X_MODEL`, `ARIA_X_DATA_DIR`, `ARIA_X_AUTH_TOKEN`, `ARIA_X_SANDBOX`, `ARIA_X_APPROVAL`.

<details>
<summary>Expand full core configuration example (TOML)</summary>

```toml
name = "Local lab engagement"
data_dir = "data"
runs_dir = "runs"

[scope]
authorized = true
targets = ["127.0.0.1"]       # exact hosts, wildcards (*.example.test), CIDR (10.0.0.0/24), host:port, URL prefixes
deny = []                     # deny rules take precedence over targets
allow_private = true
allow_loopback = true
max_rps = 3.0
# noise_profile = "balanced"  # optional: quiet | balanced | aggressive (burst/in-flight/jitter/429-503 backoff)

[llm]
provider = "openai"           # mock | scenario | openai | anthropic | ollama
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
temperature = 0.2
max_tokens = 4096
max_retries = 2
tool_mode = "auto"            # auto | native | prompt

# Other providers (or switch live via sidebar "Import AI" in the Web Console):
# DeepSeek:   provider = "openai", base_url = "https://api.deepseek.com/v1", model = "deepseek-v4-pro"
# GLM:        provider = "openai", base_url = "https://open.bigmodel.cn/api/paas/v4", model = "glm-5.4"
# MiniMax:    provider = "openai", base_url = "https://api.minimaxi.com/v1", model = "MiniMax-M4"
# Anthropic:  provider = "anthropic", base_url = "https://api.anthropic.com", model = "claude-sonnet-5-5"
# OpenAI:     provider = "openai", base_url = "https://api.openai.com/v1", model = "gpt-6.3-astra"
# Ollama:     provider = "ollama", base_url = "http://127.0.0.1:11434/v1", model = "qwen4" (local, no API key)
# Multi-profile failover chain (v0.8.0, optional):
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
network = "none"              # disabled in templates (SandboxConfig in-code default is "bridge")
timeout = 120
max_output = 20000

[safety]
approval = "auto"             # auto | ask | deny
block_destructive = true
redact_secrets = true
loot_hints = true             # high-precision credential shapes emit a fact + hint (values never stored)
injection_markers = true      # phase-1 prompt-injection heuristic markers on tool output
credential_testing = false    # requires BOTH this flag and approval = "ask" to enable credential_test
allow_public_targets = true   # false refuses public targets (fail-closed)
max_command_seconds = 120
# approval_rules = [{ match = "argv:nmap", action = "allow", name = "allow-recon" }]
# notify_provider = "feishu"    # feishu | dingtalk | wecom | slack | telegram | generic
# notify_webhook_url = ""       # https:// only (or localhost http://); payloads redacted before send

[server]
host = "127.0.0.1"
port = 8787
auth_token = ""               # prefer ARIA_X_AUTH_TOKEN

[engine]
language = "en"
bootstrap = true
max_idle_rounds = 2
retry_failed_tasks = 1
```

</details>

---

## Built-in Tool Catalog (35 Tools)

| Category | Tools | Risk & Safeguards |
| :--- | :--- | :--- |
| **Terminal & Files** | `terminal_exec` (high), `file_read` (medium), `file_write` (high), `file_list` (low) | Sandbox isolation + workdir path jail + command-policy & CIDR/range checks |
| **Interactive Sessions (PTY)** | `session_open` (high), `session_send` (high), `session_read`, `session_close`, `session_list` | Guarded interactive terminal under Scope & command policy (max 4 concurrent) |
| **Scoped Network** | `http_request`, `dns_lookup`, `port_scan` (high), `tls_probe`, `web_probe`, `race_http` (medium), `http_replay` (medium) | Mandatory per-call `Scope` allowlist, rate limit, redirect re-auth & DNS pin |
| **Scan & Offline Ingestion** | `import_scan` (medium), `import_impacket` (medium), `diff_identity` (low) | Parses nmap/nuclei/ffuf & Impacket output, dual-session IDOR diff; zero network traffic, hashes redacted |
| **AD / Internal & Credentials** | `ad_scan` (high), `credential_test` (critical, opt-in) | `ad_scan` (SMB/LDAP/Kerberos) per-address fail-closed; `credential_test` triple-gated |
| **External Research** | `web_search` | Public documentation only; never contacts target hosts |
| **Blackboard & Graph** | `add_fact`, `add_finding`, `add_asset`, `anchor_node`, `graph_query` | Writes structured nodes, edges, asset anchors, and evidence |
| **Planning & Memory** | `todo_update`, `search_traces`, `memory_store`, `memory_search` | Cross-wakeup plan tracking and zero-dependency CJK TF-IDF retrieval |
| **Collaboration & Notify** | `delegate_specialist`, `prove_goal`, `scope_check`, `notify_findings` (low) | Specialist delegation, goal verification, Scope diagnostics & redacted webhooks |

Full parameter schemas and examples are in [docs/TOOLS.md](docs/TOOLS.md).

---

## Console Previews & Report Artifacts

The v0.9.0 local web console uses native HTML/CSS/JS (zero CDN, DOM-safe) with **Light & Dark themes** and **automatic `en` / `zh-CN` / `ja` detection** (screenshots use synthetic `10.10.0.0/28` / `*.lab.test` lab data; see the top hero for Overview):

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-graph.png" alt="ARIA-X v0.9.0 exploration graph (Dark theme)" width="100%"><br>
      <sub><strong>Exploration Graph (Dark Theme)</strong>: enlarged layered nodes, direct wheel zoom, lineage highlight &amp; inspector</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-coverage.png" alt="ARIA-X v0.9.0 coverage and attack chains view" width="100%"><br>
      <sub><strong>Coverage &amp; Attack Chains</strong>: live coverage ring, unprobed-first filters &amp; clickable multi-hop chain cards</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-findings.png" alt="ARIA-X v0.9.0 findings and evidence anchors" width="100%"><br>
      <sub><strong>Findings &amp; Evidence Anchors</strong>: severity-ranked table, CVSS/confidence metadata &amp; Graph link</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-ai-import.png" alt="ARIA-X v0.9.0 Import AI modal" width="100%"><br>
      <sub><strong>Import AI Model Modal</strong>: 9 official vendor presets, model chips &amp; runtime-memory API keys</sub>
    </td>
  </tr>
</table>

Every run writes three artifacts under `runs/<run_id>/`: `report.md` (summary, findings, verification paths & multi-hop chains), `report.html` (standalone zero-CDN dark report), and `findings.json`.

---

## State Graph, Execution Controls & Verification

- **Unified 15-Table State Graph**: SQLite WAL unifies the exploration graph (`nodes/edges`) and shared asset graph (`assets/anchors`); a `Finding` simultaneously represents a verified fact, a conclusion node, and an anchored asset artifact.
- **Execution Controls & Scope**: Startup enforces `scope.authorized = true` with non-empty `targets`; tools enforce Scope, command filtering, and `auto/ask/deny` approval gates; use the Docker backend for OS isolation (templates set `network = "none"`, code default is `"bridge"`); v0.9.0 targets local research (not distributed clusters), ships phase-1 `safety.injection_markers`, and supports CLI/Web resume. See [docs/SECURITY.md](docs/SECURITY.md) & [docs/ROADMAP.md](docs/ROADMAP.md).

<details>
<summary>Expand 15-table SQLite state-graph schema</summary>

```text
projects ── runs ── tasks
   ├── nodes (goal / intent / fact / finding / hint / note / guide)
   │     └── edges (spawns / yields / derived_from / proves / supports / depends_on)
   │           └── anchors ── assets (root_domain / subdomain / host / ip / service / endpoint / app / share / user / credential / artifact)
   ├── todos / traces / evidence (SHA-256) / approvals / audit
```

</details>

**Docker & Verification Suite** (image packages stdlib core only; Compose requires non-empty `ARIA_X_AUTH_TOKEN`, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)):

```bash
docker build -f docker/Dockerfile -t aria-x:0.9.0 .
mkdir -p data runs
docker run --rm -p 127.0.0.1:8787:8787 --user "$(id -u):$(id -g)" \
  -e ARIA_X_AUTH_TOKEN="$(openssl rand -hex 16)" \
  -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" aria-x:0.9.0

bash scripts/verify.sh          # runs all 554 unit tests + offline end-to-end demo (no network or API key)
bash scripts/dev.sh test        # unit tests only · bash scripts/dev.sh doctor (environment diagnostics)
```

---

## Documentation Index & Repository Layout

| Document | Contents |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/FUSION.md](docs/FUSION.md) | Module design, 15-table schema, HTTP API · Upstream mapping vs. ARTEX / Cairn / PentAGI |
| [docs/TOOLS.md](docs/TOOLS.md) · [docs/SECURITY.md](docs/SECURITY.md) | All 35 built-in tools & risk ratings · Threat model, redaction & disclosure policy |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/ROADMAP.md](docs/ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md) | Local/Docker deployment · Roadmap · Full version history |

<details>
<summary>Expand repository layout</summary>

```text
ARIA-X/
├── aria-x                     # no-install launcher (locates Python and sets PYTHONPATH)
├── pyproject.toml             # package metadata (zero runtime dependencies)
├── src/aria_x/                # cli / config / models / events / store / engine / agents / tools (35 built-in tools) / llm / memory / report / server / web
├── tests/                     # 554 unit and integration tests
├── examples/                  # local offline demo target, config, and scenario script
├── configs/                   # example configuration files
└── docs/                      # architecture, fusion mapping, tools, security, deployment, roadmap
```

</details>

---

## Acknowledgements & License

- **Upstream Lineage**: Built with gratitude to **ARTEX** ([Autumn-27](https://github.com/Autumn-27), `0.3.15` / AGPL-3.0, incl. [Norma](https://github.com/Autumn-27/Norma), [ScopeSentry](https://github.com/Autumn-27/ScopeSentry)), **Cairn** ([oritera/Cairn](https://github.com/oritera/Cairn), `0.2.1` / AGPL-3.0), and **PentAGI** ([vxcontrol/pentagi](https://github.com/vxcontrol/pentagi), `v2.2.0` / MIT). ARIA-X independently implements the fused architecture on the Python standard library; attribution and license notices are in [NOTICE.md](NOTICE.md) and [THIRD_PARTY.md](THIRD_PARTY.md).
- **Open-Source License (`AGPL-3.0-or-later`)**: Full text in [LICENSE](LICENSE). Under AGPL-3.0 Section 13, network-accessible deployments must provide corresponding source code, and distributed binaries/images must include `LICENSE` and `NOTICE.md`.
- **Usage Boundaries & Disclaimer (Supplementary Author Terms)**:
  - **Permitted**: Source reading, architecture study, teaching, academic research, and principle-level verification inside a **fully isolated local environment** plus non-offensive improvements to this repository.
  - **Prohibited**: **Do not** scan, probe, exploit, or attack any website, online service, or networked system (**regardless of ownership or authorization**); **do not** use for real-world penetration testing, red-team exercises, production systems, or any unlawful/destructive activity.
  - **Compliance & AS-IS**: Users bear sole legal compliance responsibility in their jurisdiction (including applicable cybersecurity and data-protection laws). Provided **"AS IS"** without warranty of any kind; downloading or running this project constitutes acceptance of all terms.

---

<p align="center">
  <sub>ARIA-X v0.9.0 · AGPL-3.0-or-later · Project by 01NGVI-QINGYI · Local, isolated study and research only</sub>
</p>
