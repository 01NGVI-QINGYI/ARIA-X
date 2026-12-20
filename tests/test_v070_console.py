"""v0.7.0 Web Console & Scheme A backend endpoint tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from aria_x.config import AriaXConfig
from aria_x.engine.engagement import Engagement
from aria_x.errors import ConfigError
from aria_x.events import EventBus
from aria_x.models import Node, Project, Run
from aria_x.server import create_server
from aria_x.server.app import _normalize_log_path
from aria_x.store import Store

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "src" / "aria_x" / "web"
INDEX_HTML = WEB_DIR / "index.html"
STYLE_CSS = WEB_DIR / "style.css"
I18N_JS = WEB_DIR / "i18n.js"
APP_JS = WEB_DIR / "app.js"

NODE = shutil.which("node") or "/opt/homebrew/bin/node"


class _FakeEngagement:
    """Minimal stand-in for Engagement to verify API resume/start delegation."""

    def __init__(self, store: Store, *, active: bool = False) -> None:
        self.store = store
        self._active = active
        self.resumed_calls: list[dict] = []

    def start_background(self, project_id: str, *, goal: str | None = None) -> str:
        if self._active:
            raise ConfigError(f"a run is already active for project {project_id}")
        return "run_new_001"

    def resume_background(self, run_id: str | None = None, *, project_id: str | None = None) -> str:
        if self._active:
            raise ConfigError(f"a run is already active for project {project_id}")
        rid = run_id or "run_resumed_001"
        self.resumed_calls.append({"run_id": rid, "project_id": project_id})
        return rid

    def stop(self, run_id: str | None = None) -> bool:
        return True

    def status(self, run_id: str | None = None) -> dict:
        return {}


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


class V070BackendApiTests(unittest.TestCase):
    def _make_server(self, *, token: str = "", active: bool = False):
        tmp = tempfile.TemporaryDirectory()
        cfg = AriaXConfig(data_dir=tmp.name, runs_dir=str(Path(tmp.name) / "runs"))
        cfg.server.host = "127.0.0.1"
        cfg.server.port = 0
        cfg.server.auth_token = token
        store = Store(":memory:")
        bus = EventBus(replay=20)
        eng = _FakeEngagement(store, active=active)
        server = create_server(cfg, eng, bus, store)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"

        def cleanup() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
            bus.close()
            store.close()
            tmp.cleanup()

        return base, cfg, store, eng, cleanup

    def test_route_log_normalization_covers_v070_endpoints(self) -> None:
        self.assertEqual(_normalize_log_path("/api/config/llm"), "/api/config/llm")
        self.assertEqual(_normalize_log_path("/api/projects/p123/coverage"), "/api/projects/{project_id}/coverage")
        self.assertEqual(_normalize_log_path("/api/projects/p123/resume"), "/api/projects/{project_id}/resume")
        self.assertEqual(_normalize_log_path("/api/runs/r999/resume"), "/api/runs/{run_id}/resume")

    def test_coverage_endpoint_returns_granularity_and_attack_chains(self) -> None:
        base, _cfg, store, _eng, cleanup = self._make_server()
        try:
            proj = Project(
                id="p_cov",
                name="Coverage Lab",
                goal="Verify coverage & chains",
                scope={"authorized": True, "targets": ["10.10.0.7", "http://10.10.0.7:8080/"]},
            )
            store.create_project(proj)
            store.upsert_asset("p_cov", "endpoint", "http://10.10.0.7:8080/login")
            store.upsert_asset("p_cov", "endpoint", "http://10.10.0.7:8080/admin")
            store.upsert_asset("p_cov", "share", "\\\\10.10.0.7\\SYSVOL")
            # Mark only /login as probed via audit log
            store.audit(
                "p_cov",
                "worker",
                "http_request",
                "allowed",
                target="http://10.10.0.7:8080/login",
                detail={"status": 200},
            )
            # Build a multi-hop finding chain: f1 -> i1 -> f2
            f1 = Node(
                id="f1", project_id="p_cov", kind="finding",
                title="Exposed config", body="Leaked token",
                meta={"severity": "medium", "confidence": "high"},
            )
            i1 = Node(id="i1", project_id="p_cov", kind="intent", title="Test admin with token", body="")
            f2 = Node(
                id="f2", project_id="p_cov", kind="finding",
                title="Admin takeover", body="Full access",
                meta={"severity": "critical", "confidence": "high"},
            )
            store.add_node(f1)
            store.add_node(i1)
            store.add_node(f2)
            store.add_edge("p_cov", "f1", "i1", "yields")
            store.add_edge("p_cov", "i1", "f2", "proves")

            status, data = _http_json(f"{base}/api/projects/p_cov/coverage")
            self.assertEqual(status, 200)
            self.assertEqual(data["total_assets"], 3)
            self.assertEqual(data["probed_count"], 1)
            self.assertEqual(data["unprobed_count"], 2)
            self.assertAlmostEqual(data["coverage_ratio"], 0.3333, places=4)
            by_val = {item["value"]: item for item in data["assets"]}
            self.assertTrue(by_val["http://10.10.0.7:8080/login"]["probed"])
            self.assertFalse(by_val["http://10.10.0.7:8080/admin"]["probed"])
            self.assertFalse(by_val["\\\\10.10.0.7\\SYSVOL"]["probed"])

            chains = data["chains"]
            self.assertGreaterEqual(len(chains), 1)
            step_node_ids = [s["node_id"] for s in chains[0]["steps"]]
            self.assertIn("f1", step_node_ids)
            self.assertIn("f2", step_node_ids)

            nf_status, _ = _http_json(f"{base}/api/projects/no_such/coverage")
            self.assertEqual(nf_status, 404)
        finally:
            cleanup()

    def test_resume_endpoints_by_project_and_run_id(self) -> None:
        base, _cfg, store, eng, cleanup = self._make_server()
        try:
            proj = Project(
                id="p_res",
                name="Resume Lab",
                goal="Resume test",
                scope={"authorized": True, "targets": ["127.0.0.1"]},
            )
            store.create_project(proj)
            store.create_run(Run(id="r_prev", project_id="p_res", status="cancelled"))

            st1, body1 = _http_json(f"{base}/api/runs/r_prev/resume", method="POST", body={})
            self.assertEqual(st1, 200)
            self.assertTrue(body1["ok"])
            self.assertEqual(body1["run_id"], "r_prev")
            self.assertTrue(body1["resumed"])
            self.assertEqual(eng.resumed_calls[-1]["run_id"], "r_prev")

            st2, body2 = _http_json(f"{base}/api/projects/p_res/resume", method="POST", body={"run_id": "r_prev"})
            self.assertEqual(st2, 200)
            self.assertEqual(body2["run_id"], "r_prev")
            self.assertEqual(eng.resumed_calls[-1]["project_id"], "p_res")

            st_nf, _ = _http_json(f"{base}/api/runs/missing_run/resume", method="POST", body={})
            self.assertEqual(st_nf, 404)
        finally:
            cleanup()

    def test_resume_returns_400_when_run_already_active(self) -> None:
        base, _cfg, store, _eng, cleanup = self._make_server(active=True)
        try:
            proj = Project(
                id="p_busy",
                name="Busy Lab",
                goal="Busy test",
                scope={"authorized": True, "targets": ["127.0.0.1"]},
            )
            store.create_project(proj)
            store.create_run(Run(id="r_busy", project_id="p_busy", status="running"))
            st, body = _http_json(f"{base}/api/runs/r_busy/resume", method="POST", body={})
            self.assertEqual(st, 400)
            self.assertEqual(body.get("error"), "aria-x.config")
        finally:
            cleanup()

    def test_engagement_resume_background_real_mock_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AriaXConfig(data_dir=tmp, runs_dir=str(Path(tmp) / "runs"))
            cfg.scope.authorized = True
            cfg.scope.targets = ["127.0.0.1"]
            cfg.llm.provider = "mock"
            cfg.budget.max_llm_calls = 4
            cfg.budget.max_total_intents = 2
            eng = Engagement(cfg, provider="mock")
            try:
                proj = eng.create_project("Real Resume Test", "Verify background resume")
                eng.store.create_run(Run(id="run_interrupted_1", project_id=proj.id, status="failed"))
                resumed_id = eng.resume_background("run_interrupted_1", project_id=proj.id)
                self.assertEqual(resumed_id, "run_interrupted_1")
                outcome = eng.wait(resumed_id, timeout=15.0)
                self.assertIsNotNone(outcome)
                self.assertEqual(outcome.run_id, "run_interrupted_1")
            finally:
                eng.close()

    def test_llm_config_update_endpoint_redacts_key_and_validates_inputs(self) -> None:
        base, cfg, _store, _eng, cleanup = self._make_server(token="adm-tok-99")
        try:
            # Unauthorized rejected
            st_unauth, _ = _http_json(f"{base}/api/config/llm", method="POST", body={"provider": "mock"})
            self.assertEqual(st_unauth, 401)

            # Invalid base_url scheme rejected
            st_bad_url, _ = _http_json(
                f"{base}/api/config/llm",
                method="POST",
                body={"provider": "openai", "model": "deepseek-flash", "base_url": "file:///etc/passwd"},
                token="adm-tok-99",
            )
            self.assertEqual(st_bad_url, 400)

            # Invalid provider rejected
            st_bad_prov, _ = _http_json(
                f"{base}/api/config/llm",
                method="POST",
                body={"provider": "openai_compat", "model": "x"},
                token="adm-tok-99",
            )
            self.assertEqual(st_bad_prov, 400)

            # Control characters (CRLF / NUL) in model or api_key rejected (prevents header injection)
            st_crlf_key, _ = _http_json(
                f"{base}/api/config/llm",
                method="POST",
                body={"provider": "openai", "model": "deepseek-flash", "api_key": "sk-good\r\nX-Injected: 1"},
                token="adm-tok-99",
            )
            self.assertEqual(st_crlf_key, 400)
            st_crlf_model, _ = _http_json(
                f"{base}/api/config/llm",
                method="POST",
                body={"provider": "openai", "model": "deepseek-flash\nX-Bad: 1"},
                token="adm-tok-99",
            )
            self.assertEqual(st_crlf_model, 400)

            # Valid update applies to runtime config and NEVER echoes api_key
            secret = "sk-test-never-echo-1234567890"
            st_ok, res = _http_json(
                f"{base}/api/config/llm",
                method="POST",
                body={
                    "provider": "openai",
                    "model": "deepseek-flash",
                    "base_url": "https://api.deepseek.com",
                    "api_key": secret,
                    "role_models": {"planner": "deepseek-v4-pro", "worker": "deepseek-flash"},
                },
                token="adm-tok-99",
            )
            self.assertEqual(st_ok, 200)
            self.assertNotIn(secret, json.dumps(res))
            self.assertTrue(res["api_key_configured"])
            self.assertEqual(res["llm"]["provider"], "openai")
            self.assertEqual(res["llm"]["model"], "deepseek-flash")
            self.assertEqual(cfg.llm.api_key, secret)

            # GET /api/config also reflects updated model without leaking api_key
            st_cfg, pub = _http_json(f"{base}/api/config", token="adm-tok-99")
            self.assertEqual(st_cfg, 200)
            self.assertNotIn(secret, json.dumps(pub))
            self.assertTrue(pub["api_key_configured"])
            self.assertEqual(pub["llm"]["model"], "deepseek-flash")
        finally:
            cleanup()


class V070WebConsoleStaticAndVmTests(unittest.TestCase):
    def test_zero_cdn_no_studio_and_no_openai_compat_in_console(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        css = STYLE_CSS.read_text(encoding="utf-8")
        i18n = I18N_JS.read_text(encoding="utf-8")
        app = APP_JS.read_text(encoding="utf-8")

        # Zero external network resource loads in HTML/CSS
        ext_res_re = re.compile(r'(?:href|src)\s*=\s*["\']https?://|url\(\s*["\']?https?://', re.IGNORECASE)
        self.assertIsNone(ext_res_re.search(html), "index.html must not load external HTTP/HTTPS assets")
        self.assertIsNone(ext_res_re.search(css), "style.css must not load external HTTP/HTTPS assets")
        self.assertNotIn("cdn.", html.lower())
        self.assertNotIn("cdn.", css.lower())

        # No 'Studio', 'openai_compat', or unrelated third-party project names
        self.assertNotIn("studio", html.lower(), "Console HTML must not use 'Studio' branding")
        self.assertNotIn("studio", i18n.lower(), "Console i18n must not use 'Studio' branding")
        for label, content in (("index.html", html), ("style.css", css), ("i18n.js", i18n), ("app.js", app)):
            self.assertNotIn("openai_compat", content, f"{label} must not expose 'openai_compat'")
            self.assertIsNone(re.search(r"drug[-_ ]?x", content, re.IGNORECASE),
                              f"{label} must not reference external project names")

        # Core v0.7.0 UI anchors present
        for anchor in ('id="btn-ai-import"', 'id="ai-modal"', 'id="create-modal"', 'id="panel-coverage"', 'id="ax-hint-dock"'):
            self.assertIn(anchor, html)

    def test_browser_language_detection_theme_coverage_and_ai_snippet_parser(self) -> None:
        if not Path(NODE).exists():
            self.skipTest("node not installed")

        script = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const i18nCode = fs.readFileSync(process.argv[1], "utf8");
const appCode = fs.readFileSync(process.argv[2], "utf8");

// 1) Browser language detection rules across zh / ja / en / other
for (const [langs, expected] of [
  [["zh-CN", "en-US"], "zh-CN"],
  [["zh-TW"], "zh-CN"],
  [["ja-JP"], "ja"],
  [["en-GB"], "en"],
  [["fr-FR", "de-DE"], "en"],
]) {
  const ctx = { window: {}, globalThis: {}, navigator: { languages: langs, language: langs[0] } };
  vm.runInNewContext(i18nCode, ctx);
  assert.strictEqual(ctx.window.ARIA_X_I18N.detectBrowserLanguage(), expected, "failed for " + langs);
}

// 2) Theme toggle, real coverage_ratio + chains render, and AI TOML/.env parser in VM
function makeNode(tag, attrs = {}) {
  return {
    tagName: tag.toUpperCase(), id: attrs.id || "", className: "", hidden: false, disabled: false,
    checked: false, value: attrs.value || "", textContent: "", placeholder: "", style: {}, dataset: {},
    scrollTop: 0, scrollHeight: 0,
    children: [], options: [], _attrs: Object.assign({}, attrs),
    classList: { _s: new Set(), add(...xs){xs.forEach(x=>this._s.add(x));}, remove(...xs){xs.forEach(x=>this._s.delete(x));}, toggle(x,f){ if(f===undefined){this._s.has(x)?this._s.delete(x):this._s.add(x);} else if(f) this._s.add(x); else this._s.delete(x); }, contains(x){return this._s.has(x);} },
    setAttribute(k, v){ this._attrs[k] = String(v); }, getAttribute(k){ return this._attrs[k] ?? null; }, removeAttribute(k){ delete this._attrs[k]; },
    appendChild(c){ this.children.push(c); return c; }, append(...cs){ cs.forEach(c=>this.appendChild(c)); },
    prepend(c){ this.children.unshift(c); return c; },
    replaceChildren(...cs){ this.children = []; cs.forEach(c=>this.appendChild(c)); },
    addEventListener(){}, querySelector(){ return null; }, querySelectorAll(){ return []; }, focus(){}, remove(){},
  };
}
const byId = {};
const storage = new Map();
const docEl = { lang: "en", _attrs: {}, setAttribute(k,v){ this._attrs[k] = String(v); } };
const ctx = {
  document: {
    documentElement: docEl, title: "", hidden: false,
    getElementById: (id) => (byId[id] ||= makeNode("div", { id })),
    querySelectorAll: () => [],
    createElement: (tag) => makeNode(tag),
    createElementNS: (_ns, tag) => makeNode(tag),
    addEventListener: () => {},
  },
  window: { location: { hash: "" }, addEventListener(){}, setTimeout(){ return 1; }, clearTimeout(){}, setInterval(){ return 1; }, clearInterval(){}, history: { replaceState(){} }, scrollTo(){}, confirm(){ return true; } },
  localStorage: { getItem: (k) => (storage.has(k) ? storage.get(k) : null), setItem: (k,v) => storage.set(k, String(v)), removeItem: (k) => storage.delete(k) },
  fetch: async (url) => {
    const u = String(url || "");
    if (u.includes("/approvals")) return { ok: true, status: 200, text: async () => "[]" };
    if (u.endsWith("/hints")) return { ok: true, status: 201, text: async () => '{"ok":true}' };
    return { ok: true, status: 200, text: async () => '{"project":{"id":"p1","name":"Lab","status":"active"},"findings":[],"assets":[],"todos":[],"runs":[]}' };
  },
  URL: { createObjectURL: () => "blob:0", revokeObjectURL: () => {} },
  Blob: class {},
  console, encodeURIComponent, decodeURIComponent, Set, Map, Array, Object, String, Number, Boolean, Date, Math, JSON, Error, Promise,
};
vm.runInNewContext(i18nCode, ctx);
const patched = appCode.replace(/\}\)\(\);\s*$/, "  globalThis.__V070__ = { state, setTheme, renderCoverage, parseAiSnippet, buildLlmToml, zoomGraph, fitGraph, submitHint, onSseEvent, scrollDrawerSseToLatest, setDrawerSseFilter };\n})();");
vm.runInNewContext(patched, ctx);

const api = ctx.__V070__;
assert.strictEqual(api.state.theme, "light");
api.setTheme("dark");
assert.strictEqual(api.state.theme, "dark");
assert.strictEqual(storage.get("aria-x.theme"), "dark");
assert.strictEqual(docEl._attrs["data-theme"], "dark");

api.state.coverage = {
  total_assets: 3, probed_count: 1, unprobed_count: 2, coverage_ratio: 0.3333,
  assets: [
    { id: "a1", kind: "endpoint", value: "http://127.0.0.1/a", probed: true },
    { id: "a2", kind: "share", value: "\\\\10.0.0.1\\SYSVOL", probed: false },
  ],
  chains: [{ index: 1, finding_count: 2, steps: [
    { step_type: "finding", id: "f1", kind: "finding", severity: "high", label: "Step 1", node_id: "f1" },
    { step_type: "finding", id: "f2", kind: "finding", severity: "critical", label: "Step 2", node_id: "f2" },
  ] }],
};
api.renderCoverage();
assert.strictEqual(byId["cov-ring-pct"].textContent, "33%");
assert.strictEqual(byId["tab-coverage-pct"].textContent, "33%");
const chainStepsNode = byId["cov-chains-list"].children[0].children[1];
const arrowNodes = chainStepsNode.children.filter((n) => n.className === "chain-arrow");
assert.strictEqual(arrowNodes.length, 1, "multi-step chain must render vertical arrow separator");
assert.strictEqual(arrowNodes[0].textContent, "↓", "chain arrow must use downward vertical arrow");

const parsed = api.parseAiSnippet('[llm]\nprovider = "openai"\nmodel = "deepseek-flash"\nbase_url = "https://api.deepseek.com"\n');
assert.strictEqual(parsed.provider, "openai");
assert.strictEqual(parsed.model, "deepseek-flash");
assert.strictEqual(parsed.base_url, "https://api.deepseek.com");

const parsedEnv = api.parseAiSnippet('export DEEPSEEK_API_KEY="sk-demo-env"\n');
assert.strictEqual(parsedEnv.provider, "openai");
assert.strictEqual(parsedEnv.base_url, "https://api.deepseek.com");
assert.strictEqual(parsedEnv.api_key, "sk-demo-env");

api.zoomGraph(1.5);
assert.strictEqual(byId["graph-zoom-pct"].textContent, "150%");
api.fitGraph();
assert.strictEqual(byId["graph-zoom-pct"].textContent, "100%");

// 3) Drawer SSE auto-scroll to latest on hint send + filter reset + non-hijack on background events
const feed = byId["drawer-sse-feed"] ||= makeNode("div", { id: "drawer-sse-feed" });
const scrollCalls = [];
feed.scrollTo = (opts) => {
  scrollCalls.push(opts);
  if (opts && typeof opts.top === "number") feed.scrollTop = opts.top;
};

// 3a) SSE live hint event scrolls feed smoothly to top (0)
feed.scrollTop = 420;
api.state.sseConnectedAt = Date.now() - 2000;
api.onSseEvent({ type: "hint", lastEventId: "ev-h1", data: JSON.stringify({ content: "check /admin" }) });
assert.strictEqual(feed.scrollTop, 0, "hint SSE event must scroll drawer feed back to top");
assert.strictEqual(scrollCalls.length, 1);
assert.strictEqual(scrollCalls[0].top, 0);
assert.strictEqual(scrollCalls[0].behavior, "smooth");
assert.ok(feed.children[0].className.includes("tone-hint"), "newest hint card should be prepended at index 0");

// 3b) Background non-hint tool event does not hijack scroll when user scrolled down
feed.scrollTop = 420;
const callsBeforeTool = scrollCalls.length;
api.onSseEvent({ type: "tool.result", lastEventId: "ev-t1", data: JSON.stringify({ message: "probe ok" }) });
assert.strictEqual(feed.scrollTop, 420, "background tool event must not hijack user scroll position");
assert.strictEqual(scrollCalls.length, callsBeforeTool);

// 3c) submitHint resets incompatible 'tools' filter to 'all' and smoothly scrolls to latest
(async () => {
  api.setDrawerSseFilter("tools");
  assert.strictEqual(api.state.drawerSseFilter, "tools");
  api.state.projectId = "p1";
  api.state.sseConnected = false;
  byId["hint-input"] = makeNode("textarea", { id: "hint-input", value: "focus 10.10.0.7" });
  feed.scrollTop = 360;
  const callsBeforeSubmit = scrollCalls.length;
  await api.submitHint({ preventDefault() {} });
  assert.strictEqual(api.state.drawerSseFilter, "all", "submitHint must switch away from tools filter so hint is visible");
  assert.strictEqual(feed.scrollTop, 0, "submitHint must scroll drawer feed to latest at top");
  assert.ok(scrollCalls.length > callsBeforeSubmit, "submitHint must invoke scrollTo");
  assert.strictEqual(scrollCalls[scrollCalls.length - 1].behavior, "smooth");
  assert.ok(feed.children[0].className.includes("tone-hint"), "submitted hint card should be at top of feed");
  console.log("V070_CONSOLE_VM_OK");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
        proc = subprocess.run(
            [NODE, "-e", script, str(I18N_JS), str(APP_JS)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("V070_CONSOLE_VM_OK", proc.stdout)

    def test_pages_demo_builder_produces_clean_offline_bundle(self) -> None:
        import importlib.util

        builder_path = ROOT / "scripts" / "build_pages_demo.py"
        demo_api_path = ROOT / "demo" / "demo-api.js"
        self.assertTrue(builder_path.is_file(), "scripts/build_pages_demo.py missing")
        self.assertTrue(demo_api_path.is_file(), "demo/demo-api.js missing")

        demo_api = demo_api_path.read_text(encoding="utf-8")
        for forbidden in ("innerHTML", "eval(", "cdn.", "openai_compat", "studio"):
            self.assertNotIn(forbidden, demo_api.lower(), f"demo-api.js must not contain {forbidden!r}")
        self.assertIsNone(re.search(r"drug[-_ ]?x", demo_api, re.IGNORECASE))
        if Path(NODE).exists():
            chk = subprocess.run([NODE, "--check", str(demo_api_path)], capture_output=True, text=True, timeout=10)
            self.assertEqual(chk.returncode, 0, chk.stderr)

        spec = importlib.util.spec_from_file_location("build_pages_demo", builder_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            out = mod.build_pages_demo(Path(tmp) / "_site")
            expected = (
                "index.html",
                "favicon.svg",
                ".nojekyll",
                "static/style.css",
                "static/i18n.js",
                "static/app.js",
                "static/demo-api.js",
                "static/demo-seed.js",
            )
            for rel in expected:
                self.assertTrue((out / rel).is_file(), f"missing built pages file: {rel}")

            built_html = (out / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('href="/static/', built_html, "Pages HTML must use relative asset paths for subpath hosting")
            self.assertNotIn('src="/static/', built_html, "Pages HTML must use relative script paths for subpath hosting")
            self.assertIn('src="static/demo-seed.js"', built_html)
            self.assertIn('src="static/demo-api.js"', built_html)

            seed_js = (out / "static" / "demo-seed.js").read_text(encoding="utf-8")
            self.assertTrue(seed_js.startswith("window.__ARIA_X_DEMO_SEED__ = "))
            for leak in ("/Users/", "/Volumes/", "sk-live", "ghp_", "AKIA"):
                self.assertNotIn(leak, seed_js)
            self.assertIsNone(re.search(r"drug[-_ ]?x", seed_js, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
