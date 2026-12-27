# Changelog

All notable changes to ARIA-X are documented here. ARIA-X is pre-1.0; interfaces may
change, but persisted schema changes will include a migration note.

## [0.9.0] — 2026-12-27

### Added

- **`race_http` tool (#33)**: concurrent race condition testing. Fires N
  simultaneous requests (2-20, synchronized via threading.Barrier) and groups
  responses by (status, body skeleton, content-type, cookie count). Minority
  response groups indicate TOCTOU/race vulnerabilities. Creates a medium-
  severity finding when a race is detected.
- **`notify_findings` tool (#34)**: webhook notifications for high/critical
  findings. Supports 飞书/Lark, 钉钉/DingTalk, 企业微信/WeCom, Slack, Telegram,
  and generic JSON webhooks — all via pure standard-library urllib.request.
  Configure with `safety.notify_webhook_url + safety.notify_provider`.
- **`http_replay` tool (#35)**: replays a captured HTTP request from an evidence
  file. [REDACTED] credentials are stripped and never replayed; optionally
  hooks into a named session's CookieJar for fresh authentication. Compares
  original vs new response (status + JSON body skeleton). Verdicts: identical,
  status_changed, body_changed. Use for vulnerability retests or detecting
  target behavior changes.

- Tool catalog 32 → 35. Test count: 538 → 554.

## [0.8.5] — 2026-12-27

### Added

- **Worker debrief contract** (full wiring): the worker's final JSON now includes
  `falsified_claims` (disproved hypotheses), `observed_deltas` (non-exploitable
  anomalies), and `adjacent_pivots` (promising untested directions). The
  orchestrator extracts these fields and creates `hint` nodes (source=debrief)
  that appear in the planner context as a `## DEBRIEF` section — so the planner
  does not re-verify dead ends.
- **`diff_identity` tool (#32)**: dual-session identity comparison for IDOR/BOLA
  verification. Compares two saved evidence files (from different named sessions
  on the same URL) — ZERO network traffic. Reports request equivalence, credential
  difference (yes/no, never values), status code match, body identity (JSON
  key-insensitive), and changed top-level field names. Creates a high-severity
  finding when escalation is confirmed. Verdicts: `confirmed_escalation`,
  `potential_idor` (baseline denied, comparison succeeded),
  `identical_responses`, `differences_not_exploitable`.
- **http_request in-flight concurrency capping**: the noise governor's
  `max_in_flight` semaphore is now acquired and released by http_request
  (try/finally), enabling per-host concurrent request limits when a
  `noise_profile` is active.

### Changed

- `test_critical_cannot_be_allowed_by_rule` now has real `_enforce_approval`
  assertions (previously a 0-assertion shell test).
- `curl -H 'Accept-Version: 1.2'` no longer false-positives as a public IP
  (shlex.quote preserves token boundaries in `_strip_curl_body_values`).

- Tool catalog 31 → 32. Test count: 525 → 538.

## [0.8.0] — 2026-12-22

### Added

- **Noise governor** (`scope.noise_profile = quiet|balanced|aggressive`):
  per-host rate limiting upgraded from a flat token bucket to a multi-parameter
  controller — `max_burst` (allow N requests before interval kicks in),
  `max_in_flight` (per-host semaphore capping concurrent requests),
  `jitter_ms` (random delay to smooth traffic patterns), and
  `backoff_429_ms` (automatic cooldown when the target returns 429/503).
  Empty string (default) keeps the classic max_rps-only behavior.
- **Multi-profile LLM failover chain** (`[llm.profiles.<name>]` + `llm.chain`):
  named provider profiles with independent base_url/api_key/model, ordered
  failover on 429/5xx/timeout, and 400 safety-refusal auto-switch (content_filter
  / cyber_policy rejections fall to the next profile without counting as a
  health failure). `llm.rotate = true` enables round-robin across the chain.
- **Fail-loop circuit breaker** (in `ToolRegistry.execute`): the same tool with
  the same (normalized) argument names failing 3 consecutive times triggers a
  circuit breaker that returns a guidance message ("change your approach")
  instead of letting the worker burn budget on a dead end. Success resets the
  counter.
- **Fine-grained approval rules** (`safety.approval_rules`): an ordered list of
  `{match: "tool:<name>"|"regex:<pattern>"|"argv:<prefix>", action: "allow"|"ask"|"deny", name: "<audit>"}`.
  First match wins; "allow" cannot override a critical-risk tool; all decisions
  record `decided_by: rule:<name>` in the audit trail.
- **Scope IPv4 normalization**: non-standard IPv4 forms — `127.1` (short),
  `0177.0.0.1` (octal), `2130706433` (decimal), `0x7f000001` (hex),
  `64:ff9b::127.0.0.1` (NAT64), `::ffff:127.0.0.1` (IPv4-mapped) — are decoded
  to canonical dotted-quad BEFORE the scope check, preventing bypass of
  `allow_loopback=False` / `allow_private=False` rules.
- **`curl -d` body URL false-positive fix**: URLs inside `curl -d` / `--data` /
  `--json` request bodies are stripped before scope URL matching — a callback
  parameter in the body is not a target the command contacts.

### Changed

- `RateLimiter` upgraded: burst token bucket, per-host semaphore, jitter,
  429/503 backoff reporting (`report_error(host, status_code)` and
  `release(host)` lifecycle methods added).

- Test count: 525 (was 481).

## [0.7.0] — 2026-12-20

### Added

- **Control-plane API extensions (Scheme A + runtime AI model import)**:
  - `GET /api/projects/{project_id}/coverage` — exposes per-asset probe coverage (`summarize_coverage()`, matching the planner's exact granularity) alongside structured multi-hop attack chains (`extract_attack_chains()`).
  - `POST /api/runs/{run_id}/resume` & `POST /api/projects/{project_id}/resume` — background checkpoint resume via `Engagement.resume_background()`.
  - `POST /api/config/llm` — authenticated runtime LLM provider/model/base_url/role_models update; API keys are held only in server runtime memory, never echoed back or logged, and non-`http`/`https` `base_url` schemes are rejected.
- **Redesigned offline Web Console (Light & Dark themes, zero CDN, DOM-safe)**:
  - Fixed 3-column desktop shell (`246px ↔ 72px` pixel-centered collapsible left sidebar, CSS Container-Query center workspace, `320px ↔ 0px` collapsible right Live Command drawer) with browser language auto-detection (`zh* → zh-CN`, `ja* → ja`, default `en`) and persisted Light/Dark theme switching.
  - **Left-sidebar Import AI entry & modal**: compact 2-line active-model card (`导入 AI` / active model) opening a clean modal with provider presets (`DeepSeek`, `GLM`, `MiniMax`, `Kimi`, `Qwen`, `OpenAI`, `Anthropic`, `Ollama`, `Mock`), clickable model chips, show/hide API key toggle, collapsible per-role models & TOML/JSON/`.env` quick-paste parser, and one-click TOML copy.
  - **Coverage & Attack Chains view (`#panel-coverage`)**: live coverage progress ring, probed/unprobed asset filter list, and clickable multi-hop Attack Chain steps jumping directly to Graph nodes.
  - **Enlarged-font Direct-Zoom Exploration Graph**: larger card typography (`15.5px` headers, `17.5px` wrapped titles) and inspector readout, cursor-anchored wheel zoom (`0.45×–2.4×`), drag-to-pan, double-click zoom, and in-place lineage highlighting without bounce or DOM flicker.
  - **Live Tactical Drawer**: pinned approval queue, filterable SSE live stream with entrance animation for newly arriving events, and bottom-right orbiting-border Human Hint command dock with Send confirmation pulse.

### Changed

- Updated `configs/aria-x.example.toml` provider comments to current flagship models (`deepseek-flash`, `deepseek-v4-pro`, `glm-5.4`, `MiniMax-M4`, `claude-sonnet-5-5`, `gpt-6.3-astra`, `qwen4`).
- Refreshed all console screenshots in `assets/` from the redesigned v0.7.0 Web Console (Light & Dark themes, Overview, Exploration Graph, Coverage & Attack Chains, Findings, and Import AI modal) and added an interactive GitHub Pages browser demo (`scripts/build_pages_demo.py`, `demo/demo-api.js`, `.github/workflows/pages.yml`) linked from `README.md`, `README.en.md`, and `README.ja.md`.
- Test count: 481 (was 472).

## [0.6.0] — 2026-12-19

### Added

- **`ad_scan` LDAP and Kerberos modules (tool catalog 29 → 31)**: the
  `ad_scan` tool now supports `module = "ldap"` (ldapsearch with anonymous
  bind, LDIF parsing into user/service assets) and `module = "kerberos"`
  (KDC port 88 probe, reachable/closed result). Both use the same
  per-address CIDR authorization as the SMB module.
- **`import_impacket` tool**: ingests impacket tool output into the asset
  graph — secretsdump (NTLM hashes → credential assets, values REDACTED,
  never stored or logged) and getuserspns (SPNs → service/user assets).
  Zero network traffic, same workdir-jail as import_scan.
- **`credential_test` tool (opt-in, critical risk)**: tests a credential
  against ssh/smb/ldap/ftp on authorized hosts. Requires BOTH
  `safety.credential_testing = true` AND `safety.approval = "ask"` to
  activate. Per-host lockout counters (max 5 failures); CIDR per-address
  fail-closed (max /28); password never on the command line.
- **Attack chain composition in reports**: a new `## 6. Attack Chain
  Composition` section composes multi-hop chains from finding→asset
  anchors and intent lineage, rendered as `asset1 → finding1 → asset2 →
  finding2 → …` narratives (trilingual).
- **Blackboard tiered compaction**: facts anchored to assets or producing
  findings rank FIRST in the context; unanchored older facts are
  compressed into a single summary line. Long-running engagements no
  longer lose their investment trail to the flat 24-fact cap.
- **Prompt injection markers (phase 1, `safety.injection_markers`)**:
  heuristic detection of instruction-override, identity-rewrite,
  remote-execution-embedded and role-hijack patterns in tool OUTPUT
  creates a caution fact reminding the planner the content is untrusted
  data. Detection only — the planner's system prompt already mandates
  treating output as data; this adds a visible reminder.

### Changed

- `safety.credential_testing` (default `false`) and `safety.injection_markers`
  (default `true`) added to the config allowlist.
- Report section 5 (attack path narrative) is followed by section 6
  (attack chain composition); the existing mermaid/SVG graph is unchanged.

### Security

- **`credential_test` is deliberately hard to use accidentally**: three
  gates (config flag + approval mode + per-host lockout), fail-closed
  scope expansion, and `risk = "critical"` means the approval gate fires
  on EVERY call even after the config opt-in.

- Test count: 472 (was 435).

## [0.5.1] — 2026-12-19

### Security

- **Terminal CIDR / dash-range scope authorization (`check_command`)**: the
  heuristic that guards `terminal_exec` and the PTY sessions only matched literal
  IPs — `nmap 10.10.0.0/24` authorized the single address `10.10.0.0` while the
  tool scanned all 254. CIDR tokens and nmap-style dash ranges
  (`10.10.0.1-254`, full `a.b.c.d-a.b.c.d` form) are now authorized as RANGES,
  fail-closed: deny-network overlap, loopback/private/public address-class flags
  and full coverage by the authorized targets are checked with O(1) interval
  arithmetic (`subnet_of`; no expansion of large networks — anything past the
  small-range expand limit that is not a subnet of a declared network is
  refused). Recognized URLs are stripped before range matching, so an
  authorized `curl http://10.10.0.5/24` (path) is never mistaken for a network.
  Ranges that straddle address classes (e.g. global→private) are refused
  outright. This closes the same bypass class the `ad_scan` wrapper already
  fixed, on the terminal entry point.

### Added

- **`aria-x doctor`: netexec availability check (non-fatal WARN)** — probes
  `netexec`/`nxc` on the local PATH for the `local` backend; for `docker` it
  only `image inspect`s the configured image (never pulls) and, when the image
  exists locally, probes for netexec inside it. A missing netexec never fails
  the doctor gate; it warns that `ad_scan` will fail at scan time.
- **Loot detection shapes**: strict three-part JWT
  (`eyJ…\.eyJ…\.<signature>` — never a bare `eyJ` prefix, which would misfire
  on any Base64 JSON fragment), GitLab `glpat-`, Slack `xoxb-` and Google
  `AIza` keys.

### Fixed

- **Redaction superset invariant enforced and extended**: every shape the loot
  detector fires on is now provably redacted by the global `util.redact` before
  reaching logs or context. Gaps closed in this pass: bare `Bearer <token>`
  outside an `Authorization:` header, private-key headers, JWTs, and the new
  token families. A regression test walks all loot kinds and asserts
  detection ⇒ redaction for each.

- Test count: 435 (was 407).

## [0.5.0] — 2026-12-19

### Added

- **Loot pipeline (`safety.loot_hints`, default on)**: when a tool RESULT contains
  high-precision credential shapes (`sk-`/`AKIA`/`gh[pousr]_`/Bearer tokens/PRIVATE
  KEY headers — deliberately a strict subset of the redaction patterns), the pipeline
  records one fact and files one hint so the planner can decide to follow up. Three
  hard rules: **outputs only** (a result whose own tool arguments already matched is
  skipped — a login test the model just performed is never "discovered" as fresh
  loot), **no values** (the fact/hint carry the pattern kind and a content hash; the
  secret value never enters node text or the event log), and **hint channel, not
  intent injection** (the planner keeps its intent monopoly; automated hints rank
  after operator hints in the rendered context, capped at 16 per run, deduped per
  evidence hash).
- **`ad_scan` tool (tool catalog 28 → 29)**: structured orchestration of netexec SMB
  enumeration inside the sandbox container. **CIDR arguments are expanded inside the
  tool and every address must pass `require_host` (fail-closed, culprits named)** —
  closing the scope bypass where the terminal heuristic authorized only the literal
  IP of `netexec smb 10.0.0.0/24` while the tool scanned all 254 addresses. Parses
  `--json` JSONL into host/endpoint/share/user assets plus a summary fact; zero
  parseable events (missing tool, format drift) is a loud failure, never an empty
  "all fine"; 64-host cap per call; commands are built by the wrapper, no
  free-form argument passthrough.
- **Coverage view in the planner context**: a `## COVERAGE` section lists assets
  that have no recorded probe attempt in the audit trail (one grouped SQL query per
  render, no N+1; targets normalized across URL / host / host:port spellings), so
  blind spots receive intents instead of repeat scans of what is already done.
- **Packaging consistency tests**: README test badges/prose counts, version
  coherence (pyproject / `__version__` / CITATION / README badges / footers), the
  tool-catalog count in TOOLS.md/README, and SHA256SUMS coverage are now asserted
  against the repo's actual state — the manual count drift classes of the 0.4.x
  releases fail CI from now on. (The pre-existing packaging asset tests are kept
  intact alongside.)

### Changed

- Hint rendering ranks operator hints before automated (loot) hints for the
  limited `_MAX_HINTS` slots.
- `configs/aria-x.example.toml` documents `safety.loot_hints`.
- Asset kinds gained `share` and `user` (AD enumeration results), ordered between
  `service` and `endpoint` in rendered contexts.
- `public_dict()` exposes `safety.loot_hints` in the config allowlist.

### Security

- **Scope bypass fixed by design**: the `10.0.0.0/24`-style CIDR heuristic gap in
  terminal-based scanning is closed for AD enumeration by wrapper-level, per-address
  authorization before any command is built.
- **`ad_scan` injection defense (review fix)**: every host must be a literal IP or a
  strict RFC-1123 DNS hostname — shell metacharacters, whitespace and leading `-`
  option injection are refused fail-closed BEFORE any scope work or command
  construction (a wildcard scope may authorize a name that is still refused here);
  command lines `shlex.quote` every host as defense in depth. IPv6 zone-ID
  forms (`fe80::1%eth0…`, which stdlib `ipaddress` accepts with arbitrary text
  after `%`) are refused whole.
- Loot pipeline values never persist: facts/hints carry kind + hash + evidence
  pointer only; the redaction pipeline applies unchanged.

### Fixed

- **`ad_scan` invalid CIDR fails the whole call (review fix)**: a malformed CIDR
  in a mixed host list used to be silently swallowed, scanning the hosts that
  parsed fine; it now refuses with the culprit named and zero execution. An
  in-scope but oversize range reports the real reason (`too many hosts … split
  the range`) instead of a misleading scope refusal.
- **Coverage granularity per asset kind (review fix)**: a bare-host probe no
  longer marks every URL/port endpoint on that host as covered — a single
  request to `http://h/` used to hide `http://h/admin` and `h:3306` forever.
  URL endpoints match only the same URL (query/trailing slash stripped);
  `host:port` endpoints match that exact endpoint; bare-host matching applies
  only to `host`/`ip`/`subdomain`/`root_domain` assets. `probe_coverage`
  filters to probe-class actions (file reads/imports no longer count) and
  splits comma-joined `ad_scan` audit targets per address.
- **Operator hints render FIRST and survive the character cap (review fix)**:
  `## HINTS` moved before `## FACTS` so the hard 12000-character clip can never
  drop an operator instruction — under a full blackboard the hints section
  (and the operator's steering) used to be truncated away entirely while the
  orchestrator still consumed the hints as seen.
- **Loot self-trigger is per value, not per call (review fix)**: a request
  authenticated with one credential whose response leaks a DIFFERENT
  credential now records the new one; only the credential value actually
  present in the tool arguments is treated as already-known.
- Packaging manifest test parses `SHA256SUMS.txt` into an exact path set
  (no substring match, no `.github/` exemption); sdist runs without `.git`
  skip cleanly.

- Test count: 407 (was 378).

## [0.4.1] — 2026-12-07

### Added

- **`web_probe(session=...)`**: the probe can now carry a named authenticated
  session (the same in-memory cookie jar as `http_request`), including the
  soft-404 baseline request, so protected endpoints and post-login links are
  discoverable without leaving the stateless default behind.

### Changed

- **Coverage-aware blackboard context**: assets with no anchored observation
  (no fact/finding ever recorded against them) now take the limited `## ASSETS`
  slots first, marked `*` with a legend; already-probed assets sort behind them
  and into the `(+N more)` fold. v0.4.0's `web_probe`/`import_scan` can create
  dozens of endpoints per run — the old first-ten cut hid exactly the unprobed
  ones from the planner.

### Fixed

- **Cross-origin credential stripping compares `(scheme, netloc)`**: an
  `https -> http` downgrade on the same host is an origin change and no longer
  forwards `Authorization`/`Cookie` in cleartext.
- **`Set-Cookie` from intermediate redirect hops is collected**: real login
  flows are `POST -> 302 (Set-Cookie) -> 200`; cookies set on the 3xx hop are
  now merged into `set_cookies` (values redacted, last occurrence per name
  wins) instead of being lost when the final response carries none.
- `docs/ROADMAP.md` recalibrated to the v0.4.1 state: shipped items (resume,
  DNS pinning, attack-path graph, CI, console i18n, …) moved out of the
  backlog, v0.5 planning (loot pipeline, AD wrappers, coverage queue,
  opt-in credential module) made explicit.
- Test count: 378 (was 374).

## [0.4.0] — 2026-12-07

### Added

- **Stateful HTTP sessions (`http_request(session=...)`)**: named, in-memory,
  lock-guarded cookie jars unlock authenticated, multi-step web/API testing —
  login flows, or two named sessions (`user_a` / `admin`) for authorization-
  differential checks. Cookie VALUES are redacted in every output, evidence and
  trace; only the cookie name and its flags (`HttpOnly`/`Secure`/`SameSite`/
  `Path`) stay visible, and `WWW-Authenticate` keeps its scheme+realm, so the
  model reasons about session mechanics without plaintext credentials ever
  entering its context or the on-disk logs. Sessions are cleared when the run ends.
- **`follow_redirects` parameter on `http_request`**: `false` returns the raw
  first 3xx (status, headers, body), enabling open-redirect and login-hop
  differential testing.
- **`import_scan` tool (tool catalog 27 → 28)**: parses `nmap -oX`, `nuclei
  -jsonl` and `ffuf -of json` into assets, findings (nuclei only,
  `confidence=low` with source metadata, verify before promoting) and a summary
  fact. Heavy scanning stays in the sandbox container; this tool performs NO
  network traffic — external scanner results now flow into the blackboard
  instead of being re-read from truncated terminal output. Added to the worker
  recon set; contracts and tool docs updated.
- **`web_probe` soft-404 baseline + endpoint discovery**: each probe fetches
  one random path as a soft-404 baseline and flags responses matching it by
  body hash (`soft404_suspect`), and parses `robots.txt` / `sitemap.xml` / HTML
  href/src/action into same-origin `endpoint` assets (deduplicated, capped at
  25 per call, scope-authorized before persistence) so the planner sees
  discovered endpoints without a manual `add_asset`.

### Changed

- **Out-of-scope redirects now stop gracefully and keep the evidence**: a
  redirect whose next hop leaves the authorized scope used to collapse the
  whole call into a bare `scope violation` failure, losing the status code,
  `Location` and the audit trail. The hop is now recorded with
  `scope: "refused"`, audited, and the captured 30x observation
  (open-redirect evidence) is returned as a normal result with an evidence
  file. Cross-origin hops never carry cookies or `Authorization`.
- `http_request` response data now includes `set_cookies` (name/attributes
  only, values redacted) and echoes the `session` name when one is used.

### Fixed

- **`import_scan` ingestion hardening** (nuclei): a host-less record no longer
  anchors its finding to the previous record's asset — assets are resolved per
  record, falling back to the `matched-at` origin, and records without either
  stay unanchored; the real nuclei v3 field `extracted-results` (list) is read
  alongside the legacy `extract`. (nmap): ipv4/ipv6 addresses are preferred
  over MAC elements; the asset cap is global per import; scan files are read
  with a streamed hard cap; inline `text=` is size-checked; ingested bodies and
  URLs pass through `redact()`.
- **Soft-404 normalization**: echoed-path custom 404 templates compare equal
  to the baseline (markers normalized in both slashed and unslashed forms,
  longest first; a degenerate `/` marker is skipped), replacing the brittle
  status+length±4 heuristic. The baseline probe is skipped — not fatal — when
  a URL-prefix scope excludes it.
- `_LockedCookieJar.extract_cookies` now uses the stdlib parameter order
  `(response, request)`; the graceful out-of-scope redirect result now carries
  its evidence file via `artifacts` like the normal response path.
- `SHA256SUMS.txt` is regenerated after staging so files added in the same
  release can never be missed again (was 128 entries, now 130).

- Test count: 374 (was 354).

## [0.3.0] — 2026-11-25

### Added

- **Attack-path diagram in reports**: section 5 renders the asset chain and its
  findings as a Mermaid flowchart in `report.md` and an inline SVG in
  `report.html` (no JavaScript, no CDN), colour-coded by severity and localized.
- **Resume**: `aria-x run --resume [RUN_ID]` (or `Engagement.resume()`) re-enters a
  run left in `running`, `failed`, `interrupted` or `budget`; a run the operator
  cancelled needs its explicit id. The run keeps its id, bootstrap is skipped
  because its nodes exist, and traces/usage stay in one place.
- **Streaming model output**: OpenAI and Anthropic providers stream plain-text
  responses; the console shows a live character count on a TTY. Deltas are emitted
  as transient events, so per-token progress never reaches SQLite or the JSONL log.
  Tool-calling calls stay non-streaming by design, and because the planner/worker
  roles always carry tools, streaming currently applies to tool-free calls only
  (final answer synthesis, the doctor probe, JSON repair).

### Changed

- **Non-HTTP targets now reach the scope engine**: `terminal_exec` only matched
  literal IPv4 addresses and URLs, so `ssh root@evil.example`,
  `smbclient -L //evil.example/share` and `mysql -h evil.example` executed with no
  scope decision. UNC paths, `user@host`, `-h/--host` flags, `host:port` and the
  trailing positional argument of network clients are now extracted and
  authorized. `user@host` is gated on network clients so e-mail addresses in
  payloads are not mistaken for targets, and `git` is only checked for remote
  subcommands.
- **DNS pinning**: the address authorized by scope is the address contacted, and a
  host that produced no address during authorization is refused at connect time
  rather than resolved later (a late resolution would bypass the
  deny/private/public checks). `Scope` derives the address each decision approves
  (a declared CIDR wins over the first A record) and every request binds that
  address locally, so a concurrent authorization for the same host cannot move a
  connection. HTTP requests route lookups through a thread-local resolver pin,
  closing the rebinding window between check and connect. TLS SNI and the `Host`
  header keep the hostname.
- **Unimplemented config keys removed**: `skills_dir`, `prompts_dir`,
  `planner_role`, `worker_role`, `specialist_role` and `reason_on_change` had no
  effect. They are gone, and any unknown key (including typos) is now reported by
  `aria-x doctor` instead of being dropped silently. The example config also had
  `max_concurrency` under `[engine]` instead of `[budget]`.

### Fixed

- Report graphs now derive `asset -> finding` edges from `anchors` (findings hold
  an intent id in `parent_id`, so every finding was previously drawn from the
  first asset), SVG labels no longer leak the truncate marker, and no edge is
  invented when an asset is missing.
- Shell host extraction handles chained commands, wrappers, positional hosts and
  `--host=`/`-hHOST` forms, and no longer treats local file names as targets.
- Resume carries recorded usage into the budget, reopens abandoned `active`
  intents, clears `ended_at`, validates run/project ownership, restores the
  persisted time and intent allowance, and takes no-argument selection from the
  involuntary stops only.
- DNS pinning covers redirect hops and `tls_probe`/`port_scan`, binds every
  request to its own decision's address, and refuses to connect when
  authorization produced no address at all.
- Streaming raises a retryable error on truncated/non-SSE responses instead of
  returning them as success; tool-free calls stream, tool-carrying calls do not.
- Docker teardown rules cover backticks, `xargs`, `container/image` subcommands
  and `buildx prune`; internal config fields can no longer be set from a file.

### Security

- **Mass docker teardown blocked**: `docker rm -f $(docker ps -aq)`,
  `docker system prune` and the volume/prune family previously passed the
  destructive policy, deleting unrelated containers on the operator's machine.

### Notes

- `save()`/`export_public()` write only new files; `save_private("<path>.json")`
  remains the reloadable, `0o600` path (unchanged from 0.2.1).
- Test count: 354 (was 269).

## [0.2.1] — 2026-11-23

### Breaking Changes & Migration

- **SSE authentication migration (`?token=` query-string auth removed)**:
  When `server.auth_token` / `ARIA_X_AUTH_TOKEN` is configured, requests passing only
  `?token=<token>` on `GET /api/projects/{id}/events` are now **rejected with
  `401 Unauthorized`** so long-lived credentials are no longer sent in SSE request URLs
  (avoiding query-string token exposure in HTTP server and proxy access logs). External
  SSE consumers must migrate to `Authorization: Bearer <token>` or
  `X-ARIA-X-Token: <token>` request headers; the built-in Web Console
  (`src/aria_x/web/app.js`) has been migrated from `EventSource` to streaming `fetch`
  with `Authorization: Bearer` and `Last-Event-ID`.
- **`AriaXConfig.save()` is now a non-reloadable redacted export (`save_private()` added)**:
  `AriaXConfig.save()` now delegates to `AriaXConfig.export_public()` and writes a
  shareable `_redacted_export: true` JSON snapshot to a new `.json` file (`open("x")`,
  refusing to overwrite existing files) that `AriaXConfig.from_dict()` and
  `AriaXConfig.load()` reject with `ConfigError` (literal `"***"` placeholders are also
  rejected as runtime credentials). Callers needing reloadable local persistence must
  explicitly call `AriaXConfig.save_private("<path>.json")` (`.json` suffix required;
  atomic write with owner-only `0o600` permissions).

### Security

- **Explicit `/api/config` public allowlist & full credential masking**:
  `AriaXConfig.public_dict()` constructs an explicit allowlist of non-sensitive fields
  instead of cloning `to_dict()`, masks non-empty `llm.api_key` and `server.auth_token`
  uniformly as `"***"` (removing partial prefix/suffix key fragments), strips userinfo,
  query parameters, and fragments from `llm.base_url`, `scope.targets`, and `scope.deny`
  (including `scope_summary`), and excludes `llm.extra_headers`, `llm.extra_body`,
  `llm.scenario`, `sandbox.env`, `sandbox.extra_args`, `scope.notes`, `safety.note`, and
  any unknown/custom attributes without mutating live config.
- **Separated shareable redacted export from reloadable private config persistence**:
  Added `AriaXConfig.export_public()` and `AriaXConfig.save_private()`, both requiring a
  `.json` suffix before creating directories or touching the target path; `export_public()`
  and `save()` also use exclusive creation (`open("x")`) and refuse to overwrite existing
  files, while `save_private()` preserves `extra_headers`, `extra_body`, `scenario`,
  `sandbox.env`, `sandbox.extra_args`, `scope.notes`, `safety.note`, and credentials via
  atomic write with `0o600` permissions.
- **HTTP access, error, and exception log sanitization**:
  Normalized logged request paths in `AriaXRequestHandler` using explicit route templates
  (e.g., `/api/projects/{project_id}/events`, `/static/{asset}`) and hashed digests for
  unknown or unparseable paths (`/<unknown:...>`, `/api/<unknown:...>`,
  `<unparseable:...>`). Restricted query-string logging to validated `replay`, `limit`,
  `format`, and `status` values while redacting `token`, `project_id`, `task_id`, and
  unknown keys (`[REDACTED]`). Replaced `logger.exception(...)` and raw error formatting
  with safe structured logs (`method`, normalized `route`, `status`, `error_type`) without
  raw exception bodies, tracebacks, or request payloads.
- **`local` sandbox isolation boundary notice**:
  Documented in `docs/SECURITY.md` that `sandbox.backend = "local"` runs commands with
  current OS user privileges (inheriting `HOME`, constraining only initial `cwd` and
  `file_*` path jail, without OS-level filesystem isolation), and added a non-fatal
  notice to `aria-x doctor` (human output and JSON `warning` field) without altering
  exit codes.

### Fixed

- **SSE `Last-Event-ID` cursor resume & complete-frame-only client parsing**:
  Added atomic `EventBus.subscribe_with_snapshot()` and wired `Last-Event-ID` from
  `AriaXRequestHandler` through `Api.stream_events()` so in-buffer cursors matching the
  current project stream replay all subsequent visible buffered events in order (even
  beyond the initial `replay=150` window) and hand off across the replay/live boundary
  without boundary gaps or duplicate event IDs within the bounded `EventBus` replay buffer
  and subscriber queue capacity; missing, expired, or foreign-project cursors fall back to
  bounded `replay`. Updated `src/aria_x/web/app.js` to discard incomplete trailing EOF
  fragments (never entering timeline, `sseLastEventId`, or `seenEventIds`), removed unused
  `state.es`, and counted both short-lived (`< 2s`) `200` EOFs and post-`200` read errors
  toward bounded exponential backoff (`sseFailureCount`, capped at 30s) until a stream
  stays stable for `>= 2s`, while preserving `401` stop, project-switch/clear abort, and
  display-only i18n switching.

### Maintenance

- **Version `0.2.1` metadata & dynamic HTTP `User-Agent`**:
  Bumped package, CLI, Docker tags, CITATION, and documentation references to `0.2.1`;
  derived `aria_x.tools.net.USER_AGENT` from `__version__` instead of hardcoded
  `"ARIA-X/0.1"`.
- **Pinned Docker base image digest**: Pinned `docker/Dockerfile` `FROM` to the verified
  official multi-arch OCI index digest for `python:3.12-slim` (`python:3.12.16-slim`,
  `sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b`).

## [0.2.0] — 2026-11-22

### Added

- **Trilingual Web Console (`en`, `zh-CN`, `ja`)**: Added `src/aria_x/web/i18n.js`,
  localized static and dynamic console labels, and a language selector in Settings
  (persisted in `localStorage["aria-x.lang"]`, defaulting to `en` on first visit).
  Switching console language is display-only and does not issue network requests or
  translate existing report bodies.
- **Trilingual static report templates**: Added `src/aria_x/report/i18n.py` and optional
  `language` parameter on `render_markdown`, `render_html`, and `write_report`
  supporting `en`, `zh-CN`, and `ja` fixed headings, metadata labels, hero stats, and
  boilerplate while preserving all dynamic findings/evidence verbatim.
- **`GET /api/report/{run_id}?format=md|html`**: Added optional `format` query
  parameter (returning `400` on invalid values) so clients can request HTML and Markdown
  for the exact same run.

### Changed

- **Default report language (Option A)**: `aria_x.report.render` resolves fixed-copy
  language in the order `language` arg > `meta["report_language"]` > `meta["lang"]` >
  `"en"` and intentionally ignores `meta["language"]`. Existing CLI, Demo, and
  Orchestrator entry points continue generating English fixed-copy reports by default
  in `v0.2.0`. `_fallback_report` in `aria_x.engine.orchestrator` remains English-only.
- **Compose auth token required (Option A)**: `docker/docker-compose.yml` now requires
  an explicit non-empty `ARIA_X_AUTH_TOKEN` (`:?` fail-fast) with no hardcoded fallback
  token; `.env.example` and `docs/DEPLOYMENT.md` are updated accordingly.
- Version bumped to `0.2.0`.

### Fixed

- **Packaging & launcher**: Set `100755` executable bit on root `aria-x`; included
  `aria-x` and `README.ja.md` in `MANIFEST.in`; packaged `aria_x/demo_target.py` inside
  the wheel so `aria-x demo` runs cleanly from a read-only installed wheel outside a
  source checkout.
- **Security boundaries**:
  - `Scope`: stopped auto-adding permissive host rules for URL targets, normalized
    default ports, enforced strict fail-closed URL path-prefix validation (rejecting
    raw dot segments, single/multi-encoded `%2e`/`%2f`/`%5c`/`%00`, `;`, `\`, `//`,
    malformed `%`, control chars, and paths exceeding the percent-decoding limit on
    initial requests and redirect hops), separated `authorize_url` / `authorize_host`,
    wired `safety.allow_public_targets`, and failed closed on unresolved hostnames when
    `allow_public_targets = false`.
  - `Sandbox`: wired `safety.extra_blocked_patterns` while keeping
    `block_destructive=True` enforced.
  - `SessionManager`: isolated PTY child environment via an explicit `_base_env()`
    allowlist, refused `session_open` when `sandbox.backend == "mock"`, honored `cwd`
    inside `ctx.workdir` (including `-w /work/<subdir>` for Docker PTY), and passed
    consistent `Session.docker_binary` + `_docker_client_env()` (`DOCKER_*` allowlist,
    no host secrets) across startup and `kill` cleanup.
- **Report resolution, Web race guards & dynamic version**: Fixed `aria-x report` (CLI)
  to query runs strictly read-only (`mode=ro`, never initializing empty SQLite files),
  perform exact per-run DB attribution lookups without a recent-runs cap, match exact
  run/project IDs, reject conflicting DB/directory/metadata attribution, and apply
  unified archive recognition across no-arg, `<run_id>`, and `--project-id` modes for
  depth-2 nested archives (`demo-<stamp>/<run_id>`), legacy flat
  `<project_id>-<run_id>` archives, and legacy timestamped `<project_id>-<stamp>`
  archives (treating explicit timestamps as archive naming while validating run/project
  attribution against `findings.json` and read-only SQLite); updated Web console `loadReport()`, `ensureGraph()`,
  and `selectProject()` with monotonic request-sequence and timer guards so stale or
  cross-project responses cannot overwrite the active project, while keeping preview
  and Markdown download bound to the same run; replaced hardcoded `"0.1.0"`/`"v0.1"`
  report versions with `__version__`.
- **Anthropic provider**: Defaulted `base_url` to `https://api.anthropic.com`, parsed
  hostname (`api.anthropic.com`) for official-endpoint detection with non-empty
  `api_key` / `x-api-key` / `Authorization: Bearer` validation (rejecting unsupported
  schemes on the official endpoint while preserving custom gateways), and mapped
  socket/timeout errors to retryable `LLMError`.
- **Docker metadata**: Replaced placeholder `org.opencontainers.image.source` URL in
  `docker/Dockerfile` with `https://github.com/01NGVI-QINGYI/ARIA-X`.

## [0.1.1] — 2026-11-10

### Added

- **Interactive sessions (PTY)**: `session_open`, `session_send`, `session_read`,
  `session_close` and `session_list`. Agents can now drive programs that need a real
  terminal — `msfconsole`, `ssh`, database REPLs and reverse shells — instead of being
  limited to one-shot `terminal_exec` calls.
  - Same guardrails as `terminal_exec`: `CommandPolicy` and the scope heuristic run on
    both the spawn command and every `send`, so a session cannot be used to smuggle an
    out-of-scope target past the checks.
  - Bounded: four concurrent sessions per run, 256 KB per-session buffer, 8 KB per read,
    idle sweep after 30 minutes, and `close_all()` on every terminal run path so no
    orphan shell survives a cancelled or failed engagement.
  - `session_open` / `session_send` are `high` risk and therefore gated by
    `safety.approval` in `ask` / `deny` mode.
  - Docker backend spawns `docker run -i -t` so the container gets a TTY too.
- 14 new tests covering lifecycle, state persistence, policy/scope refusals on both open
  and send, the session ceiling, idle sweep, audit/trace recording and fail-closed
  behaviour when no manager is attached.

### Changed

- Tool catalog grows from 22 to 27 tools; worker, bootstrap and coder roles can use the
  session tools.
- Version bumped to 0.1.1.

## [0.1.0] — 2026-10-22

First integrated release. ARIA-X fuses the blackboard search model of **Cairn**,
the dual-graph planner/worker model of **ARTEX**, and the specialist/provider/
sandbox model of **PentAGI** into one dependency-free Python engine.

### Added

**Core**
- Unified blackboard: nodes (`goal/intent/fact/finding/hint/note/guide`), edges,
  shared asset graph with anchors, todo chain, process traces, evidence and audit.
- SQLite (WAL) store with projects, runs, tasks, approvals, memory and exports.
- Event bus with JSONL persistence, live replay after restart, and SSE fan-out.
- Budgets for time, LLM calls, tokens, tool calls, intents, concurrency and
  specialist depth; every terminal path produces a coherent run status.

**Engine**
- `bootstrap → reason → explore` loop: planner is the sole intent generator;
  workers own one intent; idle/budget/round guards; hint consumption.
- Bounded thread scheduler with retries, cancellation and task records.
- Deterministic blackboard context renderer (hard character budget).
- Zero-dependency TF-IDF retrieval with CJK bigram support.
- Automatic report generation (Markdown, self-contained HTML, findings JSON)
  with a fallback renderer if the report layer fails.

**Agents and models**
- ReAct-style agent loop with native and prompt-mode tool calling, JSON
  contracts with repair, step ceilings, deterministic context compaction and
  full trace recording.
- Planner, bootstrap/worker, researcher/coder/adviser/memorist specialists, and
  reporter roles with per-role tool allowlists.
- OpenAI-compatible, Anthropic, Ollama, mock and scripted scenario providers;
  role→model routing, retries and usage accounting (stdlib `urllib` only).

**Tools and safety**
- 22 tools: terminal, jailed files, HTTP, DNS, TCP scan, TLS probe, web probe,
  external web search, graph writes, memory, todos, delegation, goal proof.
- Scope engine: exact host, wildcard domain, CIDR, host:port, URL prefix, deny
  rules, private/loopback policy, per-host rate limiting; redirects re-checked
  hop-by-hop; unresolved names fail closed.
- Command policy blocks destructive patterns; Docker/local/mock sandboxes.
- Human approval gate for high/critical tools (`auto | ask | deny`), stored in
  the approvals table, streamed to the console and written to the audit log.

**Control plane**
- HTTP API: projects, detail, graph, traces, audit, runs, stop, hints, approvals,
  report (MD/HTML), export, SSE.
- Offline dark console (no CDN/build): overview, layered graph, findings, assets,
  live timeline, todos, report, settings; deep links; optional Bearer auth.
- CLI: `init`, `demo`, `run`, `serve`, `doctor`, `tools`, `projects`, `graph`,
  `report`, `export`; convenience launcher `./aria-x`.

**Docs, demo and packaging**
- Offline end-to-end demo with a safe localhost-only vulnerable target and a
  deterministic policy; no API key required.
- 202 unit/integration tests, `scripts/verify.sh` gate, README (zh/en),
  architecture, fusion mapping, tool reference, security model, deployment and
  roadmap docs.
- Dockerfile and hardened compose profile; AGPL-3.0 license and attribution.

### Known limitations

- Single-writer SQLite; no distributed scheduler.
- `port_scan` is TCP-connect only; `web_search` depends on DuckDuckGo HTML.
- Scope for arbitrary shell commands is heuristic; Docker is the isolation
  boundary.
- `stop()` is honored at tool/round boundaries, not mid-syscall.
- Console reports only `report.md`/`report.html`; PDF export is not implemented.
