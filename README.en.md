<p align="right">
  <a href="README.md">简体中文</a> · <strong>English</strong> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <img src="assets/console-shield-logo.svg" width="110" alt="ARIA-X unified console shield logo">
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
  <sub>Developed with assistance from DeepSeek Harness (DeepSeek-V4.1-Flash-1017, DeepSeek-V4.1-Flash-1214, GLM-5.3) and Antigravity (gemini-4-neon).</sub>
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776AB">
  <img alt="dependencies" src="https://img.shields.io/badge/dependencies-standard%20library%20only-2ea44f">
  <img alt="tests" src="https://img.shields.io/badge/tests-480%20passing-brightgreen">
  <img alt="version" src="https://img.shields.io/badge/version-v0.7.0-orange">
</p>

---

## What's New in v0.7.0

**v0.7.0** is a major upgrade to ARIA-X's local Web Console and HTTP control plane (full history in [CHANGELOG.md](CHANGELOG.md)):

- **Redesigned Light & Dark Three-Column Offline Console**: Fixed three-column desktop shell (pixel-centered collapsible sidebar, Container-Query responsive workspace, and live right command drawer), with browser language auto-detection (`zh-CN` / `ja` / `en`), bottom-left language & theme switches, zero CDN, and pure DOM rendering.
- **Left-Sidebar Import AI Runtime Configuration**: Built-in official provider presets (`DeepSeek`, `GLM`, `MiniMax`, `Kimi`, `Qwen`, `OpenAI`, `Anthropic`, `Ollama`, `Mock`) with clickable model chips, per-role overrides, and TOML/JSON/`.env` quick-paste parsing; API keys stay strictly in server runtime memory (`POST /api/config/llm`).
- **Coverage & Attack Chains View (`Coverage & Chains`)**: New `GET /api/projects/{id}/coverage` endpoint powers a live asset-probing coverage ring, unprobed-first asset filters, and clickable multi-hop attack chain cards that jump straight to Graph nodes.
- **Enlarged Direct-Zoom Exploration Graph & Live SSE Command Drawer**: Cursor-anchored wheel zoom, drag-to-pan, and flicker-free in-place lineage highlighting in the graph; pinned approval queue, animated SSE live stream, orbiting-border Human Hint command dock, and background resume APIs (`POST /api/projects|runs/{id}/resume`).
- **Builds on v0.6.0 Capabilities**: `ad_scan` LDAP/Kerberos modules, `import_impacket`, triple-gated `credential_test`, report attack-chain composition, tiered blackboard compaction, and phase-1 prompt-injection markers (`safety.injection_markers`).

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

### Compact Lineage Diagram

```mermaid
flowchart LR
    subgraph UP["Upstream Lineage"]
        C["Cairn (AGPL-3.0)<br/>Fact/Intent Board<br/>OODA Reasoning<br/>State-Space Search"]
        A["ARTEX (AGPL-3.0)<br/>Dual Graph + Traces<br/>Planner Intents<br/>Todos + Approvals"]
        P["PentAGI (MIT)<br/>Specialist Team<br/>Provider Router<br/>Sandbox + Memory"]
    end

    subgraph CORE["ARIA-X Core"]
        ST["Unified State<br/>store/ (SQLite)<br/>15-Table WAL Store<br/>Exploration + Assets"]
        OR["Orchestration<br/>engine/ Loop<br/>4D Budgets + Todos<br/>Lock + Resume"]
        EX["Guarded Execution<br/>agents · tools · llm<br/>31 Tools + Sandbox<br/>Scope + DNS Pin"]
    end

    OUT["Outputs<br/>report · server · web<br/>Evidence Reports<br/>Audit + SSE Console"]

    C --> ST
    C --> OR
    A --> ST
    A --> OR
    P --> EX
    ST --> OUT
    OR --> OUT
    EX --> OUT
```

### Capability Fusion Matrix

| Layer | Inspiration | Adopted Mechanism | Added by ARIA-X | Package Path |
| :--- | :--- | :--- | :--- | :--- |
| **State & Search** | **Cairn** | `Fact / Intent / Hint` blackboard; `bootstrap → reason → explore` OODA loop; fact-centric state | SQLite WAL persistence, asset anchors (`anchors`), durable state across runs | `src/aria_x/store/`<br/>`src/aria_x/engine/` |
| **Orchestration & Graph** | **ARTEX** | Planner as sole intent generator; exploration vs. asset graph separation; cross-wakeup Todo chain; cross-worker trace search; graph-driven reports | Unified 15-table schema, four-dimensional budget ceilings (time / tokens / LLM calls / tool calls) | `src/aria_x/engine/`<br/>`src/aria_x/report/` |
| **Execution & Models** | **PentAGI** | Narrow delegation (`researcher / coder / adviser / memorist`); multi-provider routing; sandboxed terminal; layered memory | Zero-dependency LLM clients, CJK-aware TF-IDF retrieval, mandatory Scope and command-policy gates | `src/aria_x/agents/`<br/>`src/aria_x/tools/`<br/>`src/aria_x/llm/` |
| **Glue & Verification** | **ARIA-X Native** | Single `ToolRegistry` enforcement point, deterministic offline demo (`./aria-x demo`) requiring no API key, zero-CDN local SSE console | Loopback-only binding (`127.0.0.1`), automatic secret redaction, end-to-end JSONL and SQLite auditing | `src/aria_x/server/`<br/>`src/aria_x/web/` |

For an item-by-item comparison with upstream systems, see [docs/FUSION.md](docs/FUSION.md).

---

## Evidence-Driven State-Space Reasoning

ARIA-X combines context-aware agent reasoning with explicit state, execution policies, and auditability. It forms investigation intents, tests hypotheses through controlled tools, captures facts, and builds reports from persisted evidence. **Autonomy drives exploration; structured evidence explains the results.**

| Design Mechanism | Problem Solved |
| :--- | :--- |
| **Planner as the intent authority** | Centralizes investigation direction in traceable Intents and gives Workers clear validation objectives |
| **Dual graphs (exploration vs. assets)** | Separates unverified hypotheses ("what we think") from confirmed environment state ("what exists") |
| **Fact / Intent / Hint blackboard** | Every decision records its inputs, evidence hashes, and provenance |
| **Cross-wakeup Todo chain & traces** | Preserves task dependencies and investigation history as searchable context for subsequent Workers |
| **Four-dimensional budgets** | Reaching any ceiling (wall time, LLM calls, tokens, or tool calls) triggers a clean wrap-up and report |
| **Scope + command policy + approval** | Out-of-scope targets, risky tools, and destructive commands are intercepted at `ToolRegistry.execute` |
| **Graph-driven reports** | Builds reports from persisted state and evidence, linking findings to their verification paths |

---

## Core Features

- **Offline End-to-End Verification**: `./aria-x demo` requires no API key and no internet access. It launches a local teaching target on an ephemeral `127.0.0.1` port and runs the full `Planner → Worker → Finding → Report` loop deterministically.
- **Python Standard Library Only**: Runs on CPython 3.11+ with zero third-party runtime dependencies (`pip install` is completely optional).
- **Multi-Provider LLM Routing**: Supports OpenAI-compatible APIs (DeepSeek, vLLM, Ollama, OpenRouter), Anthropic, and deterministic `mock` and `scenario` test providers.
- **Enforced Target Scope**: Network tools call `Scope.require_url/require_host` before sending a single packet. Supports exact hosts, wildcard domains, CIDRs, `host:port`, URL prefixes, `deny` rules, and per-host rate limits. HTTP redirects are re-authorized hop by hop; unresolved hostnames fail closed when `safety.allow_public_targets = false`.
- **Isolated Terminal Backends**: Supports `local`, `docker`, and `mock` sandboxes; the example config and `aria-x init` template set `sandbox.network = "none"` (while the in-code `SandboxConfig` default is `"bridge"`).
- **Configurable Approval Gate**: With `safety.approval = "ask"`, `high` and `critical` tools record an approval request and block for human confirmation; `deny` rejects them outright; `auto` executes them within Scope and command-policy boundaries.
- **Evidence-Backed Reports**: Each run writes `report.md`, `report.html`, and `findings.json` under `runs/<run_id>/`, backed by SQLite state, a JSONL event stream, and an audit table.
- **Redesigned Light/Dark Zero-CDN Local Web Console (v0.7.0)**: Native HTML/CSS/JS three-column SPA bound to `127.0.0.1:8787` by default with optional Bearer token auth, browser auto-language (`zh-CN` / `ja` / `en`) and bottom-left language/theme controls, left-sidebar Import AI modal, Coverage & Attack Chains tab, direct-zoom Exploration Graph, live SSE tactical drawer (Approval Queue + Human Hint), and web checkpoint resume; `aria_x.report.render` also supports `en` / `zh-CN` / `ja` report templates (CLI/Demo default to English).
- **AD Suite Continuation, Attack Chains & Opt-in Credential Testing (v0.6.0)**: `ad_scan` adds LDAP anonymous bind and Kerberos port 88 probing; `import_impacket` ingests secretsdump/getuserspns with zero network traffic and redacted hashes; `credential_test` enforces triple gating (config flag + `ask` approval + 5-failure lockout); reports compose multi-hop attack chains; tiered blackboard compaction and phase-1 prompt-injection markers (`safety.injection_markers`).
- **AD Probing & Loot Pipeline (v0.5.0–v0.5.1)**: `ad_scan` expands CIDRs into per-address authorization (fail-closed) and runs netexec SMB enumeration in the container, flowing host/share/user assets into the graph; the loot pipeline turns high-precision credential shapes (including JWT / GitLab / Slack / Google) in tool OUTPUT into a fact plus a hint (values never persisted; operator hints outrank automated ones); terminal commands also enforce CIDR/dash-range scope checks.
- **Scan Ingestion (v0.4.0)**: `import_scan` parses nmap / nuclei / ffuf structured output into assets, low-confidence findings and a summary fact; scanning itself stays with mature tools inside the sandbox container, and the tool performs zero network traffic.
- **Stateful HTTP Sessions & Authenticated Probing (v0.4.0–v0.4.1)**: `http_request` and `web_probe` support named cookie sessions (values redacted end-to-end, dual-account authorization differentials), soft-404 normalization, `follow_redirects` first-hop control, and graceful out-of-scope redirect evidence.
- **Interactive PTY Sessions (v0.1.1)**: `session_open`, `session_send`, `session_read`, `session_close`, and `session_list` support programs requiring persistent terminal interaction inside isolated local labs. Starting a session and sending input are high-risk actions subject to command policy, Scope checks, and approval gates. Sessions are capped at four concurrent instances per run, with idle cleanup; see the [changelog](CHANGELOG.md).

---

## Architecture & Main Loop

<p align="center">
  <img src="assets/architecture.svg" alt="ARIA-X architecture" width="100%">
</p>

Main execution loop ([src/aria_x/engine/orchestrator.py](src/aria_x/engine/orchestrator.py)):

```mermaid
flowchart LR
    BOOT["bootstrap<br/>Baseline probe"]
    RSN["reason<br/>Emit Intents"]
    DSP["dispatch<br/>Parallel tasks"]
    WRK["worker<br/>Guarded tools"]
    PST["persist<br/>SQLite + audit"]
    RPT["report<br/>MD / HTML / JSON"]

    BOOT --> RSN
    RSN --> DSP
    DSP --> WRK
    WRK --> PST
    PST -->|"next round"| RSN
    PST -->|"done / limit"| RPT
```

Budget, timeout and idle checks decide whether the loop continues; `persist` also writes the JSONL event archive and the audit trail.

**Architectural invariants**:
1. **Single LLM entry point**: All model calls route through `ModelRouter`, with per-role model overrides (`[llm.role_models]`).
2. **Single tool entry point**: All tools execute via `ToolRegistry.execute`, which enforces schema validation, Scope authorization, approval gates, and cancellation checks.
3. **Target vs. research traffic separation**: Target network I/O is gated by `Scope`; `web_search` queries public documentation without touching target hosts.
4. **Single-writer SQLite concurrency**: State persists through one thread-safe SQLite connection in WAL mode; SSE streams subscribe via in-memory queues and never hold database locks.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full module, schema, and HTTP API specifications.

---

## Quick Start

### 0. Prerequisites

Only **CPython 3.11+** (3.12 recommended) is required. No `pip install` step is needed.

```bash
git clone https://github.com/01NGVI-QINGYI/ARIA-X.git
cd ARIA-X

# Option 1: use the bundled launcher (locates Python and sets PYTHONPATH automatically)
./aria-x --version

# Option 2: set PYTHONPATH manually
export PYTHONPATH="$PWD/src"
python3.12 -m aria_x --version
```

### 1. Run the Offline End-to-End Demo (Recommended First Step)

```bash
./aria-x demo
```

This command runs entirely offline:
1. Starts `examples/demo_target.py` on an ephemeral `127.0.0.1` port—a local teaching service with intentional path-boundary issues, missing security headers, and a `/debug` disclosure endpoint;
2. Executes the full `Planner → Worker → Finding → Report` pipeline using the deterministic `DemoPolicy`;
3. Prints the finding summary and generated report path (`runs/demo-<timestamp>/<run_id>/report.md`).

Useful flags:
```bash
./aria-x demo --keep          # keep the local demo target running and print its URL
./aria-x demo --serve         # launch the local web console (127.0.0.1:8787) after the run
./aria-x demo --quiet         # print only the final status and report path
```

### 2. Initialize Configuration & Connect a Model

```bash
./aria-x init                 # creates configs/aria-x.toml
```

Edit `configs/aria-x.toml` to configure your local lab scope and model endpoint:

```toml
[scope]
authorized = true                   # set true only for your isolated local test environment
targets = ["127.0.0.1"]             # restrict to loopback or isolated lab subnets

[llm]
provider = "openai"                 # openai | anthropic | ollama | scenario | mock
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
```

Supply your API key via the environment and run the self-check:

```bash
export ARIA_X_API_KEY="your-api-key"
./aria-x doctor --llm               # verifies config, directories, sandbox, and live model call
```

### 3. Run a Local Verification Task & Inspect Results

```bash
./aria-x -c configs/aria-x.toml run \
  --name "Local lab verification" \
  --goal "Verify configuration boundaries and path handling on the local test service, with reproducible evidence and remediation notes."
```

Inspect persisted results after completion:

```bash
./aria-x projects                               # list projects
./aria-x graph                                  # inspect the blackboard summary of the latest project
./aria-x report                                 # print the latest report path (--open to view)
./aria-x report "$RUN_ID"                       # set RUN_ID first to look up a report by exact run ID
./aria-x report --project-id "$PROJECT_ID"      # set PROJECT_ID first to look up the latest report for a project
./aria-x export -o out.json                     # export full project graph and evidence as JSON
```

> `aria-x report` queries SQLite strictly read-only (never initializing empty DB files) and validates directory/metadata attribution; see [CHANGELOG.md](CHANGELOG.md) for legacy archive layout compatibility.

### 4. Launch the Local Web Console

```bash
export ARIA_X_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
./aria-x serve --open
```

Binds to `http://127.0.0.1:8787` by default, providing interactive views for projects, exploration graphs, findings, assets, execution traces, pending approvals, and live SSE events.

---

## CLI Reference

| Command | Description |
| :--- | :--- |
| `aria-x init` | Write a starter `configs/aria-x.toml` configuration file |
| `aria-x demo` | Run the offline end-to-end localhost demo (`--keep`, `--serve`, `--quiet`) |
| `aria-x run --goal ...` | Run a headless verification session with the configured scope and goal |
| `aria-x run --resume [RUN_ID]` | Resume an interrupted/budget-exhausted run (keeps run id and spent budget) |
| `aria-x serve` | Start the local web console (`127.0.0.1:8787` by default) |
| `aria-x doctor [--llm]` | Verify Python, config, directories, tools, engine, server, sandbox, and LLM connectivity |
| `aria-x tools [--json]` | List all 31 built-in tools with their risk levels and Scope requirements |
| `aria-x projects / graph / report / export` | Inspect persisted projects, graph summaries, reports (`report <run_id>`, `report --project-id <project_id>`; see [CHANGELOG.md](CHANGELOG.md) for legacy archive compatibility), or full JSON exports |

- **Global flags**: `-c/--config <path>` (before or after the subcommand), `--version`.
- **Exit codes**: `0` success, `1` incomplete run, `2` configuration/argument error, `130` interrupted.

---

## Configuration Example

See [configs/aria-x.example.toml](configs/aria-x.example.toml) for all options. Core excerpt:

```toml
name = "Local lab engagement"
data_dir = "data"
runs_dir = "runs"

[scope]
authorized = true
targets = ["127.0.0.1"]       # supports exact hosts, wildcard domains (*.example.test), CIDR (10.0.0.0/24), host:port, URL prefixes
deny = []                    # deny rules take precedence over targets
allow_private = true
allow_loopback = true
max_rps = 3.0

[llm]
provider = "openai"            # mock | scenario | openai | anthropic | ollama
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
temperature = 0.2
max_tokens = 4096
max_retries = 2
tool_mode = "auto"             # auto | native | prompt

# Other providers (uncomment and adjust):
# Anthropic:  provider = "anthropic", base_url = "https://api.anthropic.com",
#             model = "claude-sonnet-4-5" (set ARIA_X_API_KEY)
# OpenAI:     provider = "openai", base_url = "https://api.openai.com/v1",
#             model = "gpt-4o" (set ARIA_X_API_KEY)
# Ollama:     provider = "ollama", base_url = "http://127.0.0.1:11434/v1",
#             model = "llama3" (local, no API key needed)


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
backend = "local"              # local | docker | mock
image = "kalilinux/kali-rolling"  # Kali rolling ships nmap/nuclei/ffuf/netexec etc.
network = "none"               # disabled in example & init templates (SandboxConfig code default is "bridge")
timeout = 120
max_output = 20000

[safety]
approval = "auto"              # auto | ask | deny
block_destructive = true
redact_secrets = true
loot_hints = true             # v0.5.0: credential shapes in tool output auto-generate a fact + hint
allow_public_targets = true   # false refuses public targets (fail-closed)
max_command_seconds = 120     # per terminal-command timeout cap

[server]
host = "127.0.0.1"
port = 8787
auth_token = ""                # or set via ARIA_X_AUTH_TOKEN

[engine]
language = "en"
bootstrap = true
max_idle_rounds = 2
retry_failed_tasks = 1
```

Supported environment variable overrides: `ARIA_X_PROVIDER`, `ARIA_X_BASE_URL`, `ARIA_X_API_KEY`, `ARIA_X_MODEL`, `ARIA_X_DATA_DIR`, `ARIA_X_AUTH_TOKEN`, `ARIA_X_SANDBOX`, `ARIA_X_APPROVAL`.

---

## Built-in Tool Catalog (31 Tools)

| Category | Tools | Risk & Safeguards |
| :--- | :--- | :--- |
| **Terminal & Files** | `terminal_exec` (high), `file_read` (medium), `file_write` (high), `file_list` (low) | Sandbox isolation + workdir path jail + command-policy filter |
| **Interactive Sessions (PTY)** | `session_open` (high), `session_send` (high), `session_read`, `session_close`, `session_list` | Drives msfconsole / ssh / database REPLs / reverse shells under the same scope and command policy |
| **Scoped Network** | `http_request`, `dns_lookup`, `port_scan` (high), `tls_probe`, `web_probe` | Mandatory per-call `Scope` allowlist and rate-limit enforcement |
| **External Research** | `web_search` | Queries public documentation only; never contacts target hosts |
| **Scan Ingestion** | `import_scan` (medium) | Parses nmap / nuclei / ffuf structured output into the graph; zero network traffic, files must live in the workdir |
| **AD / Internal Probing** | `ad_scan` (high) | netexec SMB enumeration in the container; CIDR expanded and authorized per address (fail-closed), JSON output flows into the asset graph |
| **Blackboard & Graph** | `add_fact`, `add_finding`, `add_asset`, `anchor_node`, `graph_query` | Writes structured nodes, edges, asset anchors, and evidence |
| **Planning & Memory** | `todo_update`, `search_traces`, `memory_store`, `memory_search` | Cross-wakeup plan tracking and zero-dependency TF-IDF retrieval |
| **Collaboration** | `delegate_specialist`, `prove_goal`, `scope_check` | Specialist sub-agent delegation, completion verification, and Scope diagnostics |

Full parameter schemas, risk ratings, and examples are documented in [docs/TOOLS.md](docs/TOOLS.md).

---

## Data Model: One Unified State Graph

A 15-table SQLite schema unifies all three upstream lineages into a single directed graph:

```text
projects ── runs ── tasks
   │
   ├── nodes (goal / intent / fact / finding / hint / note / guide)
   │     └── edges (spawns / yields / derived_from / proves / supports / depends_on)
   │           └── anchors ── assets (root_domain / subdomain / host / ip / service / endpoint / app / credential / artifact)
   │
   ├── todos        (cross-wakeup plan dependency chain)
   ├── traces       (worker execution traces, searchable across workers)
   ├── evidence     (raw finding evidence, SHA-256 hashes, excerpts)
   ├── approvals    (human approval records for high-risk tools)
   └── audit        (scope, approval, and policy enforcement log)
```

In ARIA-X, a `Finding` simultaneously represents a verified fact (Cairn), a conclusion node in the exploration graph (ARTEX), and an evidence-backed artifact anchored to a concrete asset (PentAGI). Reports, coverage summaries, and verification paths are rendered directly from this graph rather than stitched together from conversation logs.

---

## Execution Controls & Operating Scope

ARIA-X integrates target scoping, risk-based approvals, and execution auditing into its runtime. For permitted uses and compliance requirements, see [License & Usage Boundaries](#license--usage-boundaries).

### 1. Built-In Execution Controls
- **Mandatory Authorization Gate**: Both `scope.authorized = true` and a non-empty `scope.targets` list are required before a run can be created; omitting either raises `ConfigError`.
- **Target-Level Scope Enforcement**: Supports exact hosts, wildcard domains, CIDRs, `host:port`, and URL prefixes. `deny` rules take precedence over `allow`; HTTP redirects are re-verified hop by hop; unresolved hostnames fail closed when `safety.allow_public_targets = false`.
- **High-Risk Tool Approval Gate**: Supports `auto` (executes within Scope, path jail, and command policy), `ask` (creates an approval record and blocks for human confirmation up to 300 s), and `deny` (refuses immediately and logs an audit entry).

### 2. Current Design Scope
- **Model reasoning backed by evidence**: LLMs guide exploration, while inspectable tool outputs and recorded evidence support findings. Researchers should verify complex conclusions.
- **Layered execution controls**: `CommandPolicy` applies heuristic command filtering. For process isolation, use the Docker backend (example config and `aria-x init` template set `network = "none"`; the in-code `SandboxConfig` default is `"bridge"`); command filtering alone is not an OS-level sandbox.
- **Focused on local research**: SQLite WAL persistence supports local experiments and small-team workflows. Distributed scheduling is outside the v0.7.0 feature set.
- **Purpose-built orchestration**: The built-in toolkit focuses on scoped validation, state management, and reporting rather than bundling exploit payloads or third-party scanners.
- **Clear development roadmap**: Prompt-injection marker detection (phase 1) ships via `safety.injection_markers`; interrupted engagements can be continued via `aria-x run --resume` or the Web Console; see [Roadmap](docs/ROADMAP.md).

See [docs/SECURITY.md](docs/SECURITY.md) for the full threat model and vulnerability disclosure policy, and [docs/ROADMAP.md](docs/ROADMAP.md) for planned work.

---

## Console Previews & Report Artifacts

The redesigned v0.7.0 local web console is built with native HTML/CSS/JS (zero CDN, DOM-safe), binds to `127.0.0.1:8787` by default, and supports **Light & Dark themes**, **automatic `en` / `zh-CN` / `ja` detection**, and live SSE streaming. All screenshots below were captured from an isolated local lab using synthetic data (`10.10.0.0/28`, `*.lab.test` — no real targets or secrets):

**1. Overview Workspace (Light Theme)** — Fixed three-column shell with left-sidebar `Import AI`, live KPIs, Run Control & Resume, five-dimension Budget bars, and right Live Command drawer (pinned Approval Queue, SSE Live Stream, and Human Hint dock):

<p align="center">
  <img src="assets/console-overview.png" alt="ARIA-X v0.7.0 console overview (Light theme): three-column workspace, Import AI, run control, budgets, and live SSE command drawer" width="100%">
</p>

**2. Exploration Graph (Dark Theme)** — Enlarged layered cards (`goal → intent → fact → finding`) with cursor-anchored wheel zoom, drag-to-pan, in-place lineage highlighting, and populated Node Inspector:

<p align="center">
  <img src="assets/console-graph.png" alt="ARIA-X v0.7.0 exploration graph (Dark theme): enlarged layered nodes, direct zoom, and active lineage inspector" width="100%">
</p>

**3. Coverage & Attack Chains View** — Live asset-probing coverage ring, unprobed-first asset filters, and clickable multi-hop attack chain cards linked directly to Graph nodes:

<p align="center">
  <img src="assets/console-coverage.png" alt="ARIA-X v0.7.0 coverage and attack chains view: coverage ring, unprobed filters, and multi-hop chain" width="100%">
</p>

**4. Findings & Evidence Anchors** — Severity-ranked findings table, CVSS/confidence metadata, and one-click `Locate in Graph →` navigation:

<p align="center">
  <img src="assets/console-findings.png" alt="ARIA-X v0.7.0 findings view: severity filter, detail inspector, and graph link" width="100%">
</p>

**5. Runtime AI Model Import Modal** — Official presets for DeepSeek, GLM, MiniMax, Kimi, Qwen, OpenAI, Anthropic, Ollama, and Mock with clickable model chips, per-role overrides, TOML export, and memory-only API keys:

<p align="center">
  <img src="assets/console-ai-import.png" alt="ARIA-X v0.7.0 Import AI modal: vendor presets, model chips, and runtime-memory API key config" width="100%">
</p>

Every run writes three self-contained artifacts to `runs/<run_id>/`:
- `report.md`: human-readable Markdown report (executive summary, scope, findings, reasoning and verification path, and coverage metrics);
- `report.html`: standalone dark-theme HTML report (zero external CDN requests);
- `findings.json`: structured findings and evidence export.

---

## Container Usage & Verification Suite

### Docker

```bash
docker build -f docker/Dockerfile -t aria-x:0.7.0 .
mkdir -p data runs
docker run --rm -p 127.0.0.1:8787:8787 \
  --user "$(id -u):$(id -g)" \
  -e ARIA_X_AUTH_TOKEN="$(openssl rand -hex 16)" \
  -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" \
  aria-x:0.7.0
```

The container image packages only ARIA-X's Python standard-library core without third-party scanners. Deploying with `docker/docker-compose.yml` requires an explicit non-empty `ARIA_X_AUTH_TOKEN` (Compose fails fast if unset or empty). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for details.

### Verification & Self-Check Scripts

```bash
bash scripts/verify.sh          # runs all 480 unit tests + offline end-to-end demo (no network or API key)
bash scripts/dev.sh test        # runs the unit test suite only
bash scripts/dev.sh doctor      # runs environment diagnostics
```

---

## Project Layout & Documentation Index

```text
ARIA-X/
├── aria-x                     # no-install launcher (locates Python and sets PYTHONPATH)
├── pyproject.toml             # package metadata (zero runtime dependencies)
├── src/aria_x/
│   ├── cli.py                 # CLI entry point
│   ├── config.py              # TOML/JSON parser, environment overrides, validation
│   ├── models.py              # dataclasses for nodes, assets, todos, traces, and evidence
│   ├── events.py              # event bus, JSONL persistence, and SSE replay
│   ├── store/                 # 15-table SQLite schema and DAO
│   ├── engine/                # budgets, scheduler, context builder, orchestrator loop
│   ├── agents/                # agent loop, role boundaries, prompt contracts, workers
│   ├── tools/                 # 31 built-in tools, Scope gate, sandbox, approval gate
│   ├── llm/                   # providers, router, mock/scenario doubles, JSON repair
│   ├── memory/                # zero-dependency TF-IDF retrieval (CJK-aware)
│   ├── report/                # Markdown / HTML / findings.json renderers
│   ├── server/                # ThreadingHTTPServer REST API and SSE stream
│   └── web/                   # zero-CDN local web console (HTML/CSS/JS)
├── tests/                     # 480 unit and integration tests
├── examples/                  # local offline demo target, config, and scenario script
├── configs/                   # example configuration files
└── docs/                      # architecture, fusion mapping, tools, security, deployment, roadmap
```

| Document | Contents |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module responsibilities, data flow, SQLite schema, HTTP API, and event types |
| [docs/FUSION.md](docs/FUSION.md) | Item-by-item architectural mapping and trade-offs vs. ARTEX, Cairn, and PentAGI |
| [docs/TOOLS.md](docs/TOOLS.md) | Parameter schemas, risk levels, and Scope behavior for all 31 built-in tools |
| [docs/SECURITY.md](docs/SECURITY.md) | Technical safeguards, threat model, secret redaction, and disclosure policy |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Local and container deployment, model configuration, sandboxing, and troubleshooting |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Current capabilities, development priorities, and version scope |

---

## Acknowledgements & Lineage

ARIA-X brings ideas from **ARTEX, Cairn, and PentAGI** into one independently implemented Python runtime, with unified persistent state, execution controls, and integrated auditing. We acknowledge the original authors and teams whose work helped shape this approach:

| Upstream Project | Original Author / Team | Core Concepts Adopted by ARIA-X | License |
| :--- | :--- | :--- | :--- |
| **ARTEX** | [Autumn-27](https://github.com/Autumn-27) (original repo `Autumn-27/ARTEX` removed by author in Oct 2026) | Dual-graph separation (exploration graph + shared asset graph); Planner as the sole intent generator; cross-wakeup Todo chain; cross-worker process traces; approval gate; graph-driven reports | **AGPL-3.0** |
| **Cairn** | [起零衍迹 / oritera](https://github.com/oritera) | `Fact / Intent / Hint` blackboard; `bootstrap → reason → explore` state-space search; role-less OODA workers; centering state on verified facts rather than static task queues | **AGPL-3.0** |
| **PentAGI** | [VXControl](https://github.com/vxcontrol) | `researcher / coder / adviser / memorist` specialist delegation; LLM provider abstraction; sandboxed terminal execution; layered memory | **MIT** |

Related repositories by the upstream authors:
- [Norma](https://github.com/Autumn-27/Norma) (agent SDK used by ARTEX) · [ScopeSentry](https://github.com/Autumn-27/ScopeSentry) (asset and scope mapping system)
- [oritera/Cairn](https://github.com/oritera/Cairn) (Cairn repository) · [vxcontrol/pentagi](https://github.com/vxcontrol/pentagi) (PentAGI repository)

> **Sources and implementation**: These links lead to original authors or official repositories. The versions studied were `ARTEX 0.3.15`, `Cairn 0.2.1`, and `PentAGI v2.2.0`. ARIA-X independently implements the resulting architecture using Python's standard library. Readers are encouraged to explore and support the original projects.

### AI Development Assistance

The **architectural consolidation, code implementation, unit test suite, offline verification pipeline, and trilingual documentation** of ARIA-X were developed with assistance from **DeepSeek Harness** (models: DeepSeek-V4.1-Flash-1017, DeepSeek-V4.1-Flash-1214, GLM-5.3); independent read-only review rounds were performed by **Antigravity (gemini-4-neon)**:
- Distilling three heterogeneous stacks (Go / Python / Go+TS) into a single Python state machine and unified SQLite schema;
- Implementing and refactoring the orchestration engine, tool registry, LLM router, HTTP API, and local web console;
- Authoring the 480 unit tests, deterministic offline demo (`./aria-x demo`), and verification scripts.

All architectural trade-offs, safety boundaries, and final code were reviewed and validated by the maintainer.

---

## License & Usage Boundaries

### 1. Open-Source License (`AGPL-3.0-or-later`)

This repository is released under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)**; see [LICENSE](LICENSE) for the full text.
- Upstream inspirations **ARTEX** and **Cairn** are licensed under **AGPL-3.0**, and **PentAGI** is licensed under the AGPL-compatible **MIT** license. ARIA-X adopts `AGPL-3.0-or-later` to maintain license consistency across the lineage.
- Upstream attribution and the independent-implementation statement are in [NOTICE.md](NOTICE.md); PentAGI's MIT license text and copyright notice are preserved in [THIRD_PARTY.md](THIRD_PARTY.md).
- **AGPL-3.0 Section 13 Notice**: If you run ARIA-X (or a modified version) as a network-accessible service, you must make the complete corresponding source code available to users of that service. Any distributed binary or container image must include both `LICENSE` and `NOTICE.md`.

### 2. Usage Boundaries (Supplementary Author Terms)

An open-source license does not by itself regulate field of use. The following supplementary boundaries are established by the author—please read them carefully before downloading, installing, or running this software (this section is not legal advice and does not replace your organization's compliance review):

- **Permitted Uses**:
  - Reading source code, studying architecture, teaching, academic discussion, and code review;
  - Conducting principle-level reasoning and verification experiments inside a **fully isolated local environment**;
  - Non-offensive development, testing, and improvement of the project itself.
- **Prohibited Uses**:
  - **Do not** scan, probe, exploit, or attack any website, online service, or networked system—**regardless of whether you own the target or hold authorization**;
  - **Do not** use this project for real-world penetration testing, red-team exercises, or production environments;
  - **Do not** use this project for unauthorized intrusion, data exfiltration, extortion, denial of service, or any destructive or unlawful activity;
  - **Do not** use this project in violation of any applicable laws or regulations in your jurisdiction.

### 3. Compliance Obligations & Disclaimer

You are solely responsible for ensuring that your use of this software complies with all applicable cybersecurity, data-protection, and computer-crime laws and regulations in your jurisdiction (including, in mainland China, the Cybersecurity Law, Data Security Law, Personal Information Protection Law, and related judicial interpretations), and you bear all legal liability arising from your use.

This software is provided **"AS IS"**, without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and non-infringement. In no event shall the author or contributors be liable for any direct or indirect damages, data loss, system damage, business interruption, or legal disputes arising out of the use of or inability to use this software. By downloading, installing, copying, or running this project, you agree to be bound by all terms in this section; if you do not agree, cease use immediately and delete all copies.

---

<p align="center">
  <sub>ARIA-X v0.7.0 · AGPL-3.0-or-later · Project by 01NGVI-QINGYI · Local, isolated study and research only</sub>
</p>
