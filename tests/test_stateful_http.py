"""Stateful HTTP session, redirect control and scan-importer tests."""

from __future__ import annotations

import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from aria_x.config import AriaXConfig, SandboxConfig, ScopeConfig
from aria_x.events import EventBus
from aria_x.models import Project
from aria_x.store import Store
from aria_x.tools.base import ToolContext
from aria_x.tools.builtin import build_registry
from aria_x.tools.sandbox import MockSandbox
from aria_x.tools.scope import Scope

NMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<nmaprun>
 <host><status state="up"/>
  <address addr="AA:BB:CC:DD:EE:FF" addrtype="mac"/>
  <address addr="10.10.0.7" addrtype="ipv4"/>
  <hostnames><hostname name="app.internal.test"/></hostnames>
  <ports>
   <port protocol="tcp" portid="22"><state state="open"/><service name="ssh" product="OpenSSH" version="9.6"/></port>
   <port protocol="tcp" portid="8080"><state state="closed"/></port>
  </ports>
 </host>
 <host><address addr="10.10.0.9" addrtype="ipv4"/>
  <ports><port protocol="tcp" portid="443"><state state="open"/><service name="https"/></port></ports>
 </host>
</nmaprun>
"""

NUCLEI_JSONL = (
    '{"template-id":"tech-detect","info":{"name":"Nginx detected","severity":"info"},'
    '"host":"10.10.0.7","matched-at":"http://10.10.0.7","type":"http"}\n'
    '{"template-id":"cve-2020-x","info":{"name":"Reflected XSS in /search","severity":"high"},'
    '"host":"http://10.10.0.9/search","matched-at":"http://10.10.0.9/search?q=1","extracted-results":["<script>","x"]}\n'
    'not-json-line\n'
)

NUCLEI_ANCHOR_JSONL = (
    '{"template-id":"finding-with-host","info":{"name":"Host A finding","severity":"medium"},'
    '"host":"http://host-a.test","matched-at":"http://host-a.test/a","type":"http"}\n'
    '{"template-id":"finding-without-host","info":{"name":"Hostless finding","severity":"low"},'
    '"matched-at":"http://host-b.test/vuln","type":"http"}\n'
    '{"template-id":"fully-hostless","info":{"name":"No host at all","severity":"info"},'
    '"type":"http"}\n'
)

FFUF_JSON = (
    '{"results":[{"url":"http://10.10.0.7/admin","status":200,"length":512,"words":40},'
    '{"url":"http://10.10.0.7/.git/config","status":200,"length":92,"words":8},'
    '{"url":"http://10.10.0.7/admin","status":200,"length":512,"words":40}]}'
)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: str, ctype: str = "text/plain; charset=utf-8",
              **headers: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        path = self.path.split("?")[0]
        if path == "/login":
            self._send(200, "login page",
                       Set_Cookie="sid=SECRET_SESSION_VALUE; Path=/; HttpOnly; SameSite=Lax")
        elif path == "/secure-login":
            self._send(200, "login page",
                       Set_Cookie="securetok=SECRET_SECURE_VALUE; Path=/; Secure; HttpOnly")
        elif path == "/whoami":
            self._send(200, "cookie=" + self.headers.get("Cookie", "none"))
        elif path == "/hop":
            self._send(302, "", Location="/whoami")
        elif path == "/login-hop":
            # Real login shape: 302 sets the session cookie, landing page 200s.
            self._send(302, "", Location="/whoami",
                       Set_Cookie="hopcookie=HOP_SECRET_42x; Path=/; HttpOnly; SameSite=Lax")
        elif path == "/auth-page":
            if "sid=SECRET_SESSION_VALUE" in self.headers.get("Cookie", ""):
                self._send(200, "member page")
            else:
                self._send(401, "auth required")
        elif path == "/jump":
            self._send(302, "", Location="http://evil.test/")
        elif path == "/challenge":
            self._send(401, "auth required",
                       WWW_Authenticate='Bearer realm="api", error="invalid_token"')
        elif path == "/real":
            self._send(200, "distinct page")
        elif path.startswith("/api/"):
            self._send(200, '{"data":[1,2,3]}', "application/json")
        elif path == "/links":
            self._send(200,
                       '<html><a href="/real">r</a> <a href="https://external.test/x">e</a>'
                       '<a href="mailto:a@b.test">m</a>'
                       '<form action="/api/items"></form>'
                       '<img src="/logo.png"></html>',
                       "text/html; charset=utf-8")
        elif path == "/robots.txt":
            self._send(200, "User-agent: *\nDisallow: /admin\nDisallow: /api/private\n", "text/plain; charset=utf-8")
        else:
            # Soft-404 application: every unknown path answers 200 with the same body.
            self._send(200, "the page you requested could not be found exactly")

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self._send(200, "logged in",
                   Set_Cookie="sessionid=FAKE_LOGIN_TOKEN_9f3k; Path=/; HttpOnly; SameSite=Strict")

    def log_message(self, *args: object) -> None:
        pass


class StatefulHttpTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workdir = Path(self._tmp.name) / "work"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.config = AriaXConfig()
        self.config.scope = ScopeConfig(authorized=True, targets=["127.0.0.1"],
                                        allow_loopback=True, allow_private=True, max_rps=1000.0)
        self.config.sandbox = SandboxConfig(backend="mock", max_output=4000, timeout=5)
        self.project = Project.new("stateful-http", "Test stateful HTTP behaviour")
        self.store = Store(":memory:")
        self.store.create_project(self.project)
        self.events = EventBus()
        self.scope = Scope(self.config.scope)
        self.sandbox = MockSandbox(self.config.sandbox, self.workdir)
        self.ctx = ToolContext(project=self.project, run_id="r1", task_id="t1", agent="tester",
                               role="worker", store=self.store, config=self.config,
                               events=self.events, scope=self.scope, sandbox=self.sandbox,
                               workdir=self.workdir)
        self.registry = build_registry(self.ctx)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def run_tool(self, name: str, **args: object):
        return self.registry.execute(name, args, self.ctx)

    # -- sessions --------------------------------------------------------

    def test_session_persists_cookies_across_requests(self):
        login = self.run_tool("http_request", url=f"{self.base}/login", session="user_a")
        self.assertTrue(login.ok, login.error)
        cookies = login.data.get("set_cookies", [])
        self.assertEqual(len(cookies), 1)
        self.assertEqual(cookies[0]["name"], "sid")
        self.assertEqual(cookies[0]["value"], "[REDACTED]")
        self.assertTrue(cookies[0]["attributes"].get("httponly"))
        self.assertEqual(cookies[0]["attributes"].get("path"), "/")
        self.assertEqual(cookies[0]["attributes"].get("samesite"), "Lax")
        # The raw credential never appears in the tool output.
        self.assertNotIn("SECRET_SESSION_VALUE", login.text)

        whoami = self.run_tool("http_request", url=f"{self.base}/whoami", session="user_a")
        self.assertTrue(whoami.ok, whoami.error)
        self.assertIn("sid=SECRET_SESSION_VALUE", whoami.data["body_excerpt"])

    def test_secure_cookie_is_not_sent_over_plain_http(self):
        login = self.run_tool("http_request", url=f"{self.base}/secure-login", session="u1")
        self.assertTrue(login.ok, login.error)
        cookies = login.data.get("set_cookies", [])
        self.assertEqual(cookies[0]["name"], "securetok")
        self.assertTrue(cookies[0]["attributes"].get("secure"))
        # Stored by the jar, but the Secure flag keeps it off plain-HTTP requests.
        whoami = self.run_tool("http_request", url=f"{self.base}/whoami", session="u1")
        self.assertIn("cookie=none", whoami.data["body_excerpt"])

    def test_session_cookies_survive_in_scope_redirects(self):
        login = self.run_tool("http_request", url=f"{self.base}/login", session="u")
        self.assertTrue(login.ok, login.error)
        hop = self.run_tool("http_request", url=f"{self.base}/hop", session="u")
        self.assertTrue(hop.ok, hop.error)
        self.assertEqual(hop.data["status"], 200)
        self.assertTrue(hop.data["final_url"].endswith("/whoami"))
        self.assertIn("sid=SECRET_SESSION_VALUE", hop.data["body_excerpt"])

    def test_intermediate_hop_set_cookie_is_collected_and_redacted(self):
        """Regression: login flows are `302 (Set-Cookie) -> 200`; the cookie set
        on the intermediate hop must reach set_cookies (value redacted)."""
        result = self.run_tool("http_request", url=f"{self.base}/login-hop")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["status"], 200)
        cookies = {c["name"]: c for c in result.data.get("set_cookies", [])}
        self.assertIn("hopcookie", cookies)
        self.assertEqual(cookies["hopcookie"]["value"], "[REDACTED]")
        self.assertTrue(cookies["hopcookie"]["attributes"].get("httponly"))
        self.assertEqual(cookies["hopcookie"]["attributes"].get("samesite"), "Lax")
        self.assertNotIn("HOP_SECRET_42x", result.text)

    def test_https_to_http_downgrade_strips_credentials(self):
        """Regression: same-host https -> http is an origin change; Authorization
        and Cookie must not survive the hop (scheme+netloc comparison)."""
        from aria_x.tools.net import _ScopedRedirectHandler
        from aria_x.tools.scope import Decision
        decision = Decision(True, "in scope", "https://x.test/a",
                            host="x.test", port=443, ips=["127.0.0.1"])
        with mock.patch.object(self.ctx.scope, "require_url", return_value=decision):
            handler = _ScopedRedirectHandler(self.ctx, [])
            req = urllib.request.Request(
                "https://x.test/a",
                headers={"Authorization": "Bearer tok", "Cookie": "sid=abc",
                         "X-Extra": "keep"})
            handler.redirect_request(req, None, 302, "Found", {},
                                     "http://x.test/b")
            self.assertIsNone(req.headers.get("Authorization"))
            self.assertIsNone(req.headers.get("Cookie"))
            self.assertEqual(req.headers.get("X-extra"), "keep")
            # Same scheme + host keeps the credentials.
            req2 = urllib.request.Request(
                "https://x.test/a",
                headers={"Authorization": "Bearer tok", "Cookie": "sid=abc"})
            handler.redirect_request(req2, None, 302, "Found", {},
                                     "https://x.test/b2")
            self.assertEqual(req2.headers.get("Authorization"), "Bearer tok")

    def test_web_probe_accepts_session_for_authenticated_probing(self):
        self.run_tool("http_request", url=f"{self.base}/login", session="user_a")
        anonymous = self.run_tool("web_probe", base_url=self.base, paths=["auth-page"])
        self.assertTrue(anonymous.ok, anonymous.error)
        self.assertEqual(
            {i["path"]: i["status"] for i in anonymous.data["results"]}["auth-page"], 401)
        authed = self.run_tool("web_probe", base_url=self.base, paths=["auth-page"],
                               session="user_a")
        self.assertTrue(authed.ok, authed.error)
        self.assertEqual(
            {i["path"]: i["status"] for i in authed.data["results"]}["auth-page"], 200)

    def test_without_session_no_cookies_are_sent(self):
        self.run_tool("http_request", url=f"{self.base}/login", session="user_a")
        whoami = self.run_tool("http_request", url=f"{self.base}/whoami")
        self.assertTrue(whoami.ok, whoami.error)
        self.assertIn("cookie=none", whoami.data["body_excerpt"])

    def test_sessions_are_isolated_by_name(self):
        self.run_tool("http_request", url=f"{self.base}/login", session="admin")
        whoami_b = self.run_tool("http_request", url=f"{self.base}/whoami", session="b")
        self.assertIn("cookie=none", whoami_b.data["body_excerpt"])
        whoami_admin = self.run_tool("http_request", url=f"{self.base}/whoami", session="admin")
        self.assertIn("sid=", whoami_admin.data["body_excerpt"])

    def test_post_login_sets_cookie_and_value_is_redacted(self):
        login = self.run_tool("http_request", url=f"{self.base}/login", method="POST",
                              body="user=x&pass=y", session="user_a")
        self.assertTrue(login.ok, login.error)
        cookies = login.data.get("set_cookies", [])
        self.assertEqual(cookies[0]["name"], "sessionid")
        self.assertEqual(cookies[0]["value"], "[REDACTED]")
        self.assertEqual(cookies[0]["attributes"].get("samesite"), "Strict")
        # The raw credential never appears in the tool output.
        self.assertNotIn("FAKE_LOGIN_TOKEN_9f3k", login.text)

    # -- redirect control -------------------------------------------------

    def test_follow_redirects_false_returns_first_hop(self):
        result = self.run_tool("http_request", url=f"{self.base}/hop",
                               follow_redirects=False)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["status"], 302)
        self.assertTrue(result.data["redirect"].endswith("/whoami"))
        self.assertEqual(result.data["redirects"], [])

    def test_out_of_scope_redirect_stops_with_evidence(self):
        result = self.run_tool("http_request", url=f"{self.base}/jump")
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.data["redirect_stopped"])
        self.assertEqual(result.data["status"], 302)
        self.assertEqual(result.data["redirect"], "http://evil.test/")
        refused = [e for e in result.data["redirects"] if e.get("scope") == "refused"]
        self.assertEqual(len(refused), 1)
        self.assertIn("evil.test", refused[0]["to"])
        # Evidence file written for the stopped redirect.
        self.assertTrue(result.data.get("evidence_path"))

    def test_www_authenticate_scheme_and_realm_survive(self):
        result = self.run_tool("http_request", url=f"{self.base}/challenge")
        self.assertTrue(result.ok, result.error)
        auth = result.data["headers"].get("WWW-Authenticate", "")
        self.assertTrue(auth.startswith("Bearer"), auth)
        self.assertIn('realm="api"', auth)
        self.assertNotIn("invalid_token", auth)

    # -- web_probe discovery ----------------------------------------------

    def test_web_probe_soft404_baseline_and_candidates(self):
        result = self.run_tool("web_probe", base_url=self.base,
                               paths=["real", "alpha", "links", "robots.txt"])
        self.assertTrue(result.ok, result.error)
        data = result.data
        by_path = {item["path"]: item for item in data["results"]}
        # Distinct pages are NOT flagged.
        self.assertNotIn("soft404_suspect", by_path["real"])
        # A page that answers the soft-404 baseline body IS flagged: the app
        # returns 200 + an identical "not found" page for any unknown path.
        self.assertTrue(by_path["alpha"].get("soft404_suspect"))
        self.assertEqual(data["soft404_baseline"]["status"], 200)
        # Candidates come from robots.txt and HTML links, same-origin only.
        candidates = set(data.get("candidates", []))
        self.assertIn(f"{self.base}/admin", candidates)
        self.assertIn(f"{self.base}/api/private", candidates)
        self.assertIn(f"{self.base}/api/items", candidates)
        self.assertIn(f"{self.base}/real", candidates)
        self.assertFalse(any("external.test" in c for c in candidates))
        self.assertFalse(any(c.endswith(".png") for c in candidates))
        # New candidates became endpoint assets exactly once.
        endpoints = self.store.list_assets(self.project.id, kind="endpoint")
        values = {a.value for a in endpoints}
        self.assertIn(f"{self.base}/admin", values)
        again = self.run_tool("web_probe", base_url=self.base, paths=["links"])
        endpoints_2 = self.store.list_assets(self.project.id, kind="endpoint")
        self.assertEqual(len(endpoints_2), len(endpoints))

    # -- import_scan -------------------------------------------------------

    def test_import_scan_requires_exactly_one_source_input(self):
        result = self.run_tool("import_scan", source="nmap")
        self.assertFalse(result.ok)
        self.assertIn("exactly one", result.error)
        result = self.run_tool("import_scan", source="nmap", path="x.xml", text=NMAP_XML)
        self.assertFalse(result.ok)
        result = self.run_tool("import_scan", source="dirb")
        self.assertFalse(result.ok)

    def test_import_nmap_creates_host_and_endpoint_assets(self):
        result = self.run_tool("import_scan", source="nmap", text=NMAP_XML)
        self.assertTrue(result.ok, result.error)
        summary = result.data["summary"]
        self.assertEqual(summary["hosts"], 2)
        self.assertEqual(summary["open_ports"], 2)
        hosts = {a.value: a for a in self.store.list_assets(self.project.id, kind="host")}
        self.assertIn("app.internal.test", hosts)
        endpoints = {a.value for a in self.store.list_assets(self.project.id, kind="endpoint")}
        self.assertIn("10.10.0.7:22", endpoints)
        self.assertIn("10.10.0.9:443", endpoints)
        self.assertNotIn("10.10.0.7:8080", endpoints)
        # Summary fact recorded for the planner.
        facts = self.store.list_nodes(self.project.id, kind="fact")
        self.assertTrue(any("nmap" in (f.title or "") for f in facts))

    def test_import_nuclei_creates_low_confidence_findings(self):
        result = self.run_tool("import_scan", source="nuclei", text=NUCLEI_JSONL)
        self.assertTrue(result.ok, result.error)
        summary = result.data["summary"]
        self.assertEqual(summary["findings_created"], 2)
        findings = self.store.list_nodes(self.project.id, kind="finding")
        self.assertEqual(len(findings), 2)
        by_title = {f.title: f for f in findings}
        xss = by_title["Reflected XSS in /search"]
        self.assertEqual(xss.meta.get("severity"), "high")
        self.assertEqual(xss.meta.get("confidence"), "low")
        self.assertEqual(xss.meta.get("source"), "import:nuclei")
        # nuclei v3 field: the extracted-results list is joined into the finding body.
        self.assertIn("<script>; x", xss.body)
        # Findings are anchored to the discovered host asset.
        endpoints = {a.value for a in self.store.list_assets(self.project.id, kind="endpoint")}
        self.assertIn("http://10.10.0.9/search", endpoints)

    def test_import_nuclei_anchor_never_leaks_the_previous_asset(self):
        """Regression: a host-less record must not anchor to the record before it."""
        result = self.run_tool("import_scan", source="nuclei", text=NUCLEI_ANCHOR_JSONL)
        self.assertTrue(result.ok, result.error)
        findings = {f.title: f for f in self.store.list_nodes(self.project.id, kind="finding")}
        self.assertEqual(len(findings), 3)
        # Record 2 has no host but a matched-at: it anchors to the matched-at
        # origin (host-b), never to the previous record's asset (host-a).
        b_assets = self.store.nodes_for_asset(
            self.store.find_asset(self.project.id, "endpoint", "http://host-b.test").id)
        self.assertIn(findings["Hostless finding"].id, {n.id for n in b_assets})
        a_assets = self.store.nodes_for_asset(
            self.store.find_asset(self.project.id, "endpoint", "http://host-a.test").id)
        self.assertNotIn(findings["Hostless finding"].id, {n.id for n in a_assets})
        # Record 3 has neither host nor matched-at: it stays unanchored.
        c_assets = [
            asset for asset in self.store.list_assets(self.project.id, kind="endpoint")
            if asset.value not in {"http://host-a.test", "http://host-b.test"}
        ]
        self.assertEqual(c_assets, [])

    def test_import_nmap_ignores_mac_addresses(self):
        result = self.run_tool("import_scan", source="nmap", text=NMAP_XML)
        self.assertTrue(result.ok, result.error)
        hosts = {a.value: a for a in self.store.list_assets(self.project.id, kind="host")}
        self.assertIn("app.internal.test", hosts)
        self.assertNotIn("AA:BB:CC:DD:EE:FF", hosts)

    def test_normalize_soft404_blanks_the_full_baseline_path(self):
        """Regression: an echoed-path 404 template must normalize equal for
        ANY requested path — the marker is the full path segment, not just the
        random hex token (which would leave 'aria-x-soft404-\\x00' behind)."""
        from aria_x.tools.net import _normalize_soft404
        baseline = "Cannot GET /aria-x-soft404-deadbeef"
        entry = "Cannot GET /alpha"
        norm_base = _normalize_soft404(baseline, "aria-x-soft404-deadbeef")
        norm_entry = _normalize_soft404(entry, "/alpha")
        self.assertEqual(norm_base, "Cannot GET \x00")
        self.assertEqual(norm_entry, "Cannot GET \x00")
        self.assertEqual(norm_base, norm_entry)
        # A degenerate "/" marker must not blank every slash in the body.
        self.assertEqual(_normalize_soft404("a/b/c", "/"), "a/b/c")

    def test_web_probe_out_of_scope_baseline_is_skipped_not_fatal(self):
        """Regression: under a URL-prefix scope the random baseline path is out
        of scope; the probe must keep its results instead of failing."""
        prefix_scope = Scope(ScopeConfig(
            authorized=True, targets=[f"{self.base}/api"], allow_loopback=True,
            allow_private=True, max_rps=1000.0))
        ctx = self.ctx.child(scope=prefix_scope)
        # base_url is the host root; the probe path joins INTO the /api prefix
        # (in scope) while the random baseline path joins to the root (out of
        # scope) — the exact crash reproduced in review.
        result = self.registry.execute(
            "web_probe", {"base_url": f"{self.base}/", "paths": ["api/items"]}, ctx)
        self.assertTrue(result.ok, result.error)
        by_path = {item["path"]: item for item in result.data["results"]}
        self.assertTrue(by_path["api/items"]["ok"])
        self.assertEqual(by_path["api/items"]["status"], 200)
        # Baseline was out of the /api prefix: skipped entirely, probe survived.
        self.assertNotIn("soft404_baseline", result.data)

    def test_import_scan_rejects_oversized_inline_text(self):
        huge = "<nmaprun>" + "<host></host>" * 400_000 + "</nmaprun>"
        result = self.run_tool("import_scan", source="nmap", text=huge)
        self.assertFalse(result.ok)
        self.assertIn("exceeds", result.error)

    def test_import_ffuf_creates_deduped_endpoints(self):
        result = self.run_tool("import_scan", source="ffuf", text=FFUF_JSON)
        self.assertTrue(result.ok, result.error)
        endpoints = {a.value: a for a in self.store.list_assets(self.project.id, kind="endpoint")}
        self.assertIn("http://10.10.0.7/admin", endpoints)
        self.assertIn("http://10.10.0.7/.git/config", endpoints)
        self.assertEqual(len(endpoints), 2)  # duplicate admin collapsed

    def test_import_from_workdir_file(self):
        target = self.workdir / "scan.xml"
        target.write_text(NMAP_XML, encoding="utf-8")
        result = self.run_tool("import_scan", source="nmap", path="scan.xml")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["summary"]["hosts"], 2)
        # Path escapes are rejected.
        escape = self.run_tool("import_scan", source="nmap", path="../../etc/hostname")
        self.assertFalse(escape.ok)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
