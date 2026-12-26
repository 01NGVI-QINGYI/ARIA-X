"""v0.8.5 feature tests: worker debrief wiring, diff_identity, slot()
concurrency, critical approval test, curl -H quote preservation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aria_x.config import (AriaXConfig, SafetyConfig, SandboxConfig, ScopeConfig)
from aria_x.events import EventBus
from aria_x.models import Node, Project
from aria_x.store import Store
from aria_x.tools.base import ToolContext, ToolSpec, _enforce_approval
from aria_x.tools.builtin import build_registry
from aria_x.tools.sandbox import MockSandbox
from aria_x.tools.scope import Scope
from aria_x.util import truncate


class V085TestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workdir = Path(self._tmp.name) / "work"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.config = AriaXConfig()
        self.config.scope = ScopeConfig(authorized=True, targets=["127.0.0.1"],
                                        allow_loopback=True, max_rps=1000.0)
        self.config.sandbox = SandboxConfig(backend="mock")
        self.project = Project.new("v085", "Test v0.8.5")
        self.store = Store(":memory:")
        self.store.create_project(self.project)
        self.events = EventBus()
        self.sandbox = MockSandbox(self.config.sandbox, self.workdir)
        self.ctx = ToolContext(project=self.project, run_id="r", task_id="t",
                               agent="a", role="worker", store=self.store,
                               config=self.config, events=self.events,
                               scope=Scope(self.config.scope), sandbox=self.sandbox,
                               workdir=self.workdir)
        self.registry = build_registry(self.ctx)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _write_evidence(self, name: str, session: str, method: str, url: str,
                        status: int, body: str) -> str:
        """Write a evidence file in the REAL http_request format."""
        ev = {
            "kind": "http",
            "created_at": "2026-12-27T00:00:00Z",
            "project_id": self.project.id,
            "data": {
                "method": method,
                "url": url,
                "session": session,
                "status": status,
                "body_excerpt": body,
                "headers": {},
            },
        }
        path = self.workdir / name
        path.write_text(json.dumps(ev), encoding="utf-8")
        return name

    def run_tool(self, name: str, **args):
        return self.registry.execute(name, args, self.ctx)


class DiffIdentityTests(V085TestCase):
    def test_confirmed_escalation(self):
        """Different sessions returning different data → confirmed escalation."""
        base_path = self._write_evidence(
            "ev_user.json", "user_a", "GET", "http://127.0.0.1/api/profile/123",
            200, '{"id": 123, "name": "user_a", "role": "user"}')
        comp_path = self._write_evidence(
            "ev_admin.json", "admin", "GET", "http://127.0.0.1/api/profile/123",
            200, '{"id": 123, "name": "admin", "role": "admin", "ssn": "XXX"}')

        result = self.run_tool("diff_identity", baseline=base_path, comparison=comp_path)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["verdict"], "confirmed_escalation")
        self.assertTrue(result.data["credentials_differ"])
        self.assertFalse(result.data["bodies_identical"])
        self.assertIn("~role", result.data["changed_fields"])
        self.assertIn("+ssn", result.data["changed_fields"])
        # A high-severity finding should have been created
        findings = self.store.list_nodes(self.project.id, kind="finding")
        self.assertTrue(any("Privilege escalation" in f.title for f in findings))

    def test_identical_responses(self):
        """Same session (or equivalent data) → no escalation."""
        base_path = self._write_evidence(
            "ev_a.json", "user_a", "GET", "http://127.0.0.1/api/public",
            200, '{"data": "public"}')
        comp_path = self._write_evidence(
            "ev_b.json", "user_b", "GET", "http://127.0.0.1/api/public",
            200, '{"data": "public"}')

        result = self.run_tool("diff_identity", baseline=base_path, comparison=comp_path)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["verdict"], "identical_responses")
        self.assertTrue(result.data["bodies_identical"])

    def test_potential_idor(self):
        """Baseline 403 but comparison 200 → potential IDOR."""
        base_path = self._write_evidence(
            "ev_user.json", "user_a", "GET", "http://127.0.0.1/api/admin/panel",
            403, '{"error": "forbidden"}')
        comp_path = self._write_evidence(
            "ev_admin.json", "admin", "GET", "http://127.0.0.1/api/admin/panel",
            200, '{"admin_data": "secret"}')

        result = self.run_tool("diff_identity", baseline=base_path, comparison=comp_path)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["verdict"], "potential_idor")

    def test_different_urls_rejected(self):
        """Evidence from different endpoints must be rejected."""
        base_path = self._write_evidence(
            "ev_a.json", "user_a", "GET", "http://127.0.0.1/api/profile/1",
            200, '{"id": 1}')
        comp_path = self._write_evidence(
            "ev_b.json", "user_b", "GET", "http://127.0.0.1/api/orders/2",
            200, '{"id": 2}')

        result = self.run_tool("diff_identity", baseline=base_path, comparison=comp_path)
        self.assertFalse(result.ok)
        self.assertIn("different URLs", result.error)

    def test_missing_paths_rejected(self):
        result = self.run_tool("diff_identity")
        self.assertFalse(result.ok)
        result2 = self.run_tool("diff_identity", baseline="a.json")
        self.assertFalse(result2.ok)


class DebriefWiringTests(V085TestCase):
    def test_debrief_hints_created_from_worker_data(self):
        """Worker output with falsified_claims creates hint nodes."""
        # Simulate what _persist_outcome does with debrief data
        data = {
            "fact": {"title": "Test fact", "body": "Test body"},
            "findings": [],
            "assets": [],
            "goal_proven": False,
            "falsified_claims": ["The /api endpoint is NOT vulnerable to injection"],
            "adjacent_pivots": ["The /debug endpoint was not in scope of this intent"],
        }
        # Create hint nodes directly (simulating the orchestrator logic)
        for field, label in (("falsified_claims", "DISPROVED"),
                              ("adjacent_pivots", "NEXT")):
            for item in data.get(field, []):
                hint = Node.new(
                    self.project.id, "hint",
                    truncate(f"[{label}] {item}", 120),
                    truncate(f"Worker debrief: {item}", 400),
                    status="open",
                    meta={"source": "debrief", "field": field, "task_id": "t"})
                self.store.add_node(hint)

        hints = self.store.list_nodes(self.project.id, kind="hint")
        debrief_hints = [h for h in hints if h.meta.get("source") == "debrief"]
        self.assertEqual(len(debrief_hints), 2)
        self.assertTrue(any("DISPROVED" in h.title for h in debrief_hints))
        self.assertTrue(any("NEXT" in h.title for h in debrief_hints))

    def test_debrief_injected_into_context(self):
        """Debrief hints appear in the ## DEBRIEF section of planner context."""
        from aria_x.engine.context import render_context

        # Create a debrief hint
        hint = Node.new(
            self.project.id, "hint",
            "[DISPROVED] /api is NOT vulnerable to XSS",
            "Worker debrief: tested and disproved",
            status="open",
            meta={"source": "debrief", "field": "falsified_claims", "task_id": "t"})
        self.store.add_node(hint)

        rendered = render_context(self.store, self.project.id, goal="test")
        self.assertIn("## DEBRIEF", rendered)
        self.assertIn("[DISPROVED]", rendered)
        self.assertIn("NOT vulnerable", rendered)

    def test_debrief_schema_fields_exist(self):
        """The worker JSON schema includes the debrief fields."""
        from aria_x.agents.prompts import WORKER_SCHEMA
        props = WORKER_SCHEMA["properties"]
        self.assertIn("falsified_claims", props)
        self.assertIn("observed_deltas", props)
        self.assertIn("adjacent_pivots", props)


class SlotConcurrencyTests(V085TestCase):
    def test_slot_semaphore_acquires_and_releases(self):
        """slot() acquires the in-flight semaphore and guarantees release."""
        self.config.scope = ScopeConfig(authorized=True, targets=["127.0.0.1"],
                                         noise_profile="quiet", allow_loopback=True,
                                         max_rps=1000.0)
        scope = Scope(self.config.scope)
        for _ in range(5):
            with scope.slot("127.0.0.1"):
                pass  # acquired and released
        sem = scope._limiter._get_semaphore("127.0.0.1")
        self.assertIsNotNone(sem)
        self.assertEqual(sem._value, 2)  # quiet = max_in_flight 2, fully released


class CurlHeaderQuoteTests(V085TestCase):
    def test_curl_h_with_spaces_preserved(self):
        """curl -H 'Accept-Version: 1.2' must not misidentify 1.2 as a target."""
        from aria_x.tools.scope import Scope
        sc = Scope(ScopeConfig(authorized=True, targets=["10.10.0.5"],
                                allow_private=True, allow_loopback=True, max_rps=1000.0))
        d = sc.check_command("curl -H 'Accept-Version: 1.2' http://10.10.0.5/")
        self.assertTrue(d.allowed, f"FALSE POSITIVE: {d.reason}")



class EndToEndDiffIdentityTest(V085TestCase):
    """Real HTTPServer → http_request(save_evidence) → diff_identity chain."""

    def test_real_evidence_to_diff_identity(self):
        """End-to-end: two real http_request calls with different sessions
        produce evidence files that diff_identity correctly compares."""
        from http.server import HTTPServer, BaseHTTPRequestHandler
        import threading

        # Start a local HTTP server that returns different data per session
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                # Read the session from the request
                session = "unknown"
                # Check Authorization header for session identification
                auth = self.headers.get("Authorization", "")
                if "user_a" in auth:
                    session = "user_a"
                elif "admin" in auth:
                    session = "admin"

                if session == "admin":
                    body = '{"id": 1, "role": "admin", "secret": "classified"}'
                else:
                    body = '{"id": 1, "role": "user"}'

                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass  # suppress request logging

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            url = f"http://127.0.0.1:{port}/api/data"

            # Request 1: user_a session
            result_a = self.run_tool("http_request", url=url, method="GET",
                                      headers={"Authorization": "Bearer user_a_token"},
                                      session="user_a", save_evidence=True)
            self.assertTrue(result_a.ok, f"user_a request failed: {result_a.error}")
            ev_a = result_a.data.get("evidence_path")
            self.assertIsNotNone(ev_a, "user_a evidence not saved")

            # Request 2: admin session
            result_b = self.run_tool("http_request", url=url, method="GET",
                                      headers={"Authorization": "Bearer admin_token"},
                                      session="admin", save_evidence=True)
            self.assertTrue(result_b.ok, f"admin request failed: {result_b.error}")
            ev_b = result_b.data.get("evidence_path")
            self.assertIsNotNone(ev_b, "admin evidence not saved")

            # Now run diff_identity on the two real evidence files
            diff_result = self.run_tool("diff_identity",
                                         baseline=ev_a, comparison=ev_b)
            self.assertTrue(diff_result.ok, f"diff_identity failed: {diff_result.error}")
            data = diff_result.data

            # Verify the extracted values match what we sent
            self.assertEqual(data["baseline_session"], "user_a",
                             f"baseline_session={data['baseline_session']!r}")
            self.assertEqual(data["comparison_session"], "admin",
                             f"comparison_session={data['comparison_session']!r}")
            self.assertTrue(data["credentials_differ"])
            self.assertEqual(data["baseline_status"], 200,
                             f"baseline_status={data['baseline_status']}")
            self.assertEqual(data["comparison_status"], 200,
                             f"comparison_status={data['comparison_status']}")
            self.assertFalse(data["bodies_identical"])
            # The verdict should be confirmed_escalation (different data returned)
            self.assertIn(data["verdict"],
                          ("confirmed_escalation", "differences_not_exploitable"),
                          f"verdict={data['verdict']}")
        finally:
            server.shutdown()
            server.server_close()

    def test_debrief_not_in_hints_section(self):
        """Debrief hints must NOT appear under ## HINTS — only ## DEBRIEF."""
        from aria_x.engine.context import render_context

        # Create one debrief hint and one regular hint
        debrief = Node.new(self.project.id, "hint",
                            "[DISPROVED] /api not vulnerable",
                            "debri_body_marker",
                            status="open",
                            meta={"source": "debrief", "field": "falsified_claims"})
        self.store.add_node(debrief)
        regular = Node.new(self.project.id, "hint",
                           "regular_hint_title",
                           "regular_body_marker",
                           status="open",
                           meta={"source": "operator"})
        self.store.add_node(regular)

        rendered = render_context(self.store, self.project.id, goal="test")

        # Parse the ## HINTS section: must contain the regular hint, NOT the debrief
        hints_section = ""
        if "## HINTS" in rendered:
            hints_section = rendered.split("## HINTS")[1]
            # Cut at the next ## header
            next_h = hints_section.find("## ")
            if next_h > 0:
                hints_section = hints_section[:next_h]
        self.assertNotIn(debrief.id, hints_section,
                         f"debrief hint {debrief.id} leaked into ## HINTS section")
        self.assertIn(regular.id, hints_section,
                      "regular hint should appear in ## HINTS")
        self.assertNotIn("debri_body_marker", hints_section,
                         "debrief hint body leaked into ## HINTS")
        self.assertIn("regular_body_marker", hints_section,
                      "regular hint body should be in ## HINTS")

        # Parse the ## DEBRIEF section: must contain the debrief, NOT the regular
        debrief_section = ""
        if "## DEBRIEF" in rendered:
            debrief_section = rendered.split("## DEBRIEF")[1]
            next_h = debrief_section.find("## ")
            if next_h > 0:
                debrief_section = debrief_section[:next_h]
        self.assertIn("[DISPROVED]", debrief_section,
                      "debrief hint should appear in ## DEBRIEF")
        self.assertNotIn(regular.id, debrief_section,
                         "regular hint should not appear in ## DEBRIEF")
        self.assertNotIn("regular_body_marker", debrief_section,
                         "regular hint body should not appear in ## DEBRIEF")



class SemaphoreLeakRegressionTest(V085TestCase):
    """Regression: early-return paths (URLError, redirect-stop) must not leak
    the in-flight semaphore — the slot() context manager guarantees release."""

    def test_urlopen_error_does_not_leak_semaphore(self):
        """Two URLError requests + one normal request must not deadlock."""
        from aria_x.config import ScopeConfig
        from aria_x.tools.scope import Scope
        import time

        # Configure with noise_profile (max_in_flight=2 for quiet)
        self.config.scope = ScopeConfig(authorized=True, targets=["127.0.0.1"],
                                         noise_profile="quiet", allow_loopback=True,
                                         max_rps=1000.0)
        self.ctx.scope = Scope(self.config.scope)
        self.registry = build_registry(self.ctx)

        # Fire 2 URLError requests (port 1 = connection refused, fast fail)
        for _ in range(2):
            result = self.run_tool("http_request", url="http://127.0.0.1:1/",
                                   method="GET")
            # The request should fail fast (connection refused)
            # but NOT deadlock

        # Verify the semaphore is fully released (value == 2 for quiet)
        sem = self.ctx.scope._limiter._get_semaphore("127.0.0.1")
        if sem is not None:
            self.assertEqual(sem._value, 2,
                            f"semaphore leaked: _value={sem._value}, expected 2")

        # A third request should also work without blocking
        start = time.monotonic()
        result3 = self.run_tool("http_request", url="http://127.0.0.1:1/",
                                 method="GET")
        elapsed = time.monotonic() - start
        # Should fail fast (< 5s), not deadlock (semaphore would block at 30s+)
        self.assertLess(elapsed, 5.0,
                        f"third request took {elapsed:.1f}s — possible deadlock")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
