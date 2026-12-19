"""Coverage view, loot pipeline and ad_scan tests (v0.5.0)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aria_x.config import AriaXConfig, SafetyConfig, SandboxConfig, ScopeConfig
from aria_x.engine.context import render_context
from aria_x.events import EventBus
from aria_x.models import Node, Project
from aria_x.store import Store
from aria_x.tools.base import ToolContext, ToolResult
from aria_x.tools.builtin import build_registry
from aria_x.tools.loot import loot_kinds, loot_scan
from aria_x.tools.sandbox import MockSandbox, SandboxResult

NETEXEC_JSONL = "\n".join([
    json.dumps({"port": 445, "protocol": "smb", "host": "10.10.0.7",
                "hostname": "dc01.internal.test",
                "status": "[+] 10.10.0.7 445 smb (smb2) DC 10.10.0.7 [+] DC01"}),
    json.dumps({"port": 445, "protocol": "smb", "host": "10.10.0.7",
                "shares": [{"name": "SYSVOL"}, {"name": "NETLOGON"}, {"name": "IPC$"}],
                "users": [{"username": "Administrator"}, {"username": "svc_backup"}]}),
    json.dumps({"port": 445, "protocol": "smb", "host": "10.10.0.9",
                "status": "[+] 10.10.0.9 445 smb (smb2) MEMBER"}),
    "not-json-noise-line",
])


class V05TestCase(unittest.TestCase):
    """Shared fixture: scoped loopback lab + mock sandbox + store."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workdir = Path(self._tmp.name) / "work"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.config = AriaXConfig()
        self.config.scope = ScopeConfig(
            authorized=True, targets=["127.0.0.1", "10.10.0.0/28"],
            allow_loopback=True, allow_private=True, max_rps=1000.0)
        self.config.sandbox = SandboxConfig(backend="mock", max_output=4000, timeout=5)
        self.project = Project.new("v05", "Test v0.5 features",
                                   scope={"authorized": True, "targets": ["10.10.0.0/28"]})
        self.store = Store(":memory:")
        self.store.create_project(self.project)
        self.events = EventBus()
        self.sandbox = MockSandbox(self.config.sandbox, self.workdir)
        self.ctx = ToolContext(project=self.project, run_id="r1", task_id="t1",
                               agent="tester", role="worker", store=self.store,
                               config=self.config, events=self.events,
                               scope=self._build_scope(), sandbox=self.sandbox,
                               workdir=self.workdir)
        self.registry = build_registry(self.ctx)

    def _build_scope(self):
        from aria_x.tools.scope import Scope
        return Scope(self.config.scope)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def run_tool(self, name: str, **args):
        return self.registry.execute(name, args, self.ctx)


class CoverageViewTests(V05TestCase):
    def test_probe_coverage_aggregates_audit_trail(self):
        self.store.audit(self.project.id, "port_scan", "port_scan", "completed",
                         target="10.10.0.5")
        self.store.audit(self.project.id, "http_request", "http_request", "allowed",
                         target="http://10.10.0.5:8080/admin")
        # Non-probe actions and comma-joined ad_scan targets:
        self.store.audit(self.project.id, "file_read", "file_read", "completed",
                         target="/etc/hosts")
        self.store.audit(self.project.id, "ad_scan", "ad_scan", "completed",
                         target="10.10.0.7,10.10.0.9")
        coverage = self.store.probe_coverage(self.project.id)
        self.assertEqual(coverage["10.10.0.5"], {"port_scan": 1})
        self.assertEqual(coverage["http://10.10.0.5:8080/admin"],
                         {"http_request": 1})
        # Comma-joined targets are split into individual addresses.
        self.assertEqual(coverage["10.10.0.7"], {"ad_scan": 1})
        self.assertEqual(coverage["10.10.0.9"], {"ad_scan": 1})
        # Non-network actions never mark a target as probed.
        self.assertNotIn("/etc/hosts", coverage)

    def test_context_lists_never_probed_assets_only(self):
        # Per-kind granularity: a bare-host probe covers only host-kind
        # assets; an ip:port endpoint needs a host:port or URL audit.
        self.store.upsert_asset(self.project.id, "host", "10.10.0.5")
        self.store.upsert_asset(self.project.id, "endpoint", "10.10.0.5:445")
        self.store.upsert_asset(self.project.id, "endpoint", "http://10.10.0.5:8080/admin")
        self.store.upsert_asset(self.project.id, "endpoint", "10.10.0.6:445")
        self.store.audit(self.project.id, "port_scan", "port_scan", "completed",
                         target="10.10.0.5")
        self.store.audit(self.project.id, "tls_probe", "tls_probe", "completed",
                         target="10.10.0.5:445")
        self.store.audit(self.project.id, "http_request", "http_request", "allowed",
                         target="http://10.10.0.5:8080/admin")
        rendered = render_context(self.store, self.project.id, goal="Assess", max_chars=12000)
        self.assertIn("## COVERAGE (1 unprobed / 4 assets)", rendered)
        self.assertIn("10.10.0.6:445 — no probe on record yet", rendered)
        coverage_section = rendered.split("## COVERAGE")[1].split("## OPEN INTENTS")[0]
        self.assertNotIn("10.10.0.5:445", coverage_section)  # tls host:port audit covers it
        self.assertNotIn("8080/admin", coverage_section)     # exact URL audit covers it
        self.assertNotIn("- 10.10.0.5 ", coverage_section)  # bare host covered by port_scan

    def test_context_coverage_all_probed_message(self):
        self.store.upsert_asset(self.project.id, "endpoint", "10.10.0.5:445")
        self.store.audit(self.project.id, "tls_probe", "tls_probe", "completed",
                         target="10.10.0.5:445")
        rendered = render_context(self.store, self.project.id, goal="Assess", max_chars=12000)
        self.assertIn("## COVERAGE (0 unprobed / 1 assets)", rendered)
        self.assertIn("(every recorded asset has at least one probe attempt)", rendered)

    def test_single_root_probe_does_not_hide_sibling_endpoints(self):
        """Review fix #3 regression: probing http://10.10.0.5/ must NOT mark
        /admin or the 3306 endpoint on the same host as covered."""
        for value in ("http://10.10.0.5/", "http://10.10.0.5/admin",
                     "http://10.10.0.5/api/secret", "10.10.0.5:3306"):
            self.store.upsert_asset(self.project.id, "endpoint", value)
        self.store.audit(self.project.id, "http_request", "http_request", "allowed",
                         target="http://10.10.0.5/")
        rendered = render_context(self.store, self.project.id, goal="Assess", max_chars=12000)
        coverage_section = rendered.split("## COVERAGE")[1].split("## OPEN INTENTS")[0]
        self.assertIn("3 unprobed / 4 assets", rendered)
        self.assertIn("http://10.10.0.5/admin", coverage_section)
        self.assertIn("http://10.10.0.5/api/secret", coverage_section)
        self.assertIn("10.10.0.5:3306", coverage_section)
        self.assertNotIn("http://10.10.0.5/ — no probe", coverage_section)

    def test_operator_hint_survives_full_blackboard_truncation(self):
        """Review fix #4 regression: with every section at its cap, the
        operator hint must still be present in the clipped context."""
        for index in range(30):
            self.store.add_node(Node.new(self.project.id, "fact",
                                         f"Fact {index}", "x" * 120))
        for index in range(24):
            self.store.add_node(Node.new(self.project.id, "finding",
                                         f"Finding {index}", "body", status="done",
                                         meta={"severity": "high"}))
        for index in range(16):
            self.store.upsert_asset(self.project.id, "endpoint",
                                     f"http://10.10.0.{index + 1}/app")
        self.store.add_node(Node.new(self.project.id, "hint", "Focus on TLS",
                                     "operator says: check 443", status="open",
                                     meta={"source": "human"}))
        rendered = render_context(self.store, self.project.id, goal="Assess",
                                  max_chars=12000)
        self.assertIn("## HINTS", rendered)
        # Hints render body-first (title as fallback); the operator's
        # instruction content must survive the 12000-char clip.
        self.assertIn("check 443", rendered)

    def test_operator_hints_rank_before_loot_hints(self):
        self.store.add_node(Node.new(self.project.id, "hint", "Loot hint", "loot body",
                                     status="open", meta={"source": "loot"}))
        self.store.add_node(Node.new(self.project.id, "hint", "Operator hint", "human body",
                                     status="open", meta={"source": "human"}))
        rendered = render_context(self.store, self.project.id, goal="Assess", max_chars=12000)
        hints_section = rendered.split("## HINTS")[1]
        operator_pos = hints_section.index("human body")
        loot_pos = hints_section.index("loot body")
        self.assertLess(operator_pos, loot_pos)


class AdScanTests(V05TestCase):
    def test_ad_scan_ingests_netexec_json(self):
        self.sandbox.outputs["netexec smb"] = SandboxResult(
            exit_code=0, stdout=NETEXEC_JSONL, stderr="", backend="mock")
        result = self.run_tool("ad_scan", hosts=["10.10.0.7", "10.10.0.9"])
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["entries"], 2)
        # One host asset per unique address; hostname wins as the value.
        hosts = {a.value: a for a in self.store.list_assets(self.project.id, kind="host")}
        self.assertIn("dc01.internal.test", hosts)
        # Endpoints, shares (UNC form) and users ingested.
        endpoints = {a.value for a in self.store.list_assets(self.project.id, kind="endpoint")}
        self.assertIn("10.10.0.7:445", endpoints)
        shares = {a.value for a in self.store.list_assets(self.project.id, kind="share")}
        self.assertIn("\\\\10.10.0.7\\SYSVOL", shares)
        self.assertIn("\\\\10.10.0.7\\NETLOGON", shares)
        self.assertNotIn("\\\\10.10.0.7\\IPC$", shares)  # IPC$ filtered
        users = {a.value for a in self.store.list_assets(self.project.id, kind="user")}
        self.assertIn("Administrator", users)
        # Summary fact for the planner.
        facts = self.store.list_nodes(self.project.id, kind="fact")
        self.assertTrue(any("AD scan" in f.title for f in facts))

    def test_ad_scan_expands_cidr_and_authorizes_every_host(self):
        """The v0.4.x heuristic bypass fix: a /29 expands to individual
        addresses, each must pass require_host, and the built command contains
        every authorized address literally."""
        self.sandbox.outputs["netexec smb"] = SandboxResult(
            exit_code=0, stdout=NETEXEC_JSONL, stderr="", backend="mock")
        # 10.10.0.0/29 covers .0-.7; scope declares the wider /28.
        result = self.run_tool("ad_scan", hosts="10.10.0.0/29")
        self.assertTrue(result.ok, result.error)
        command = self.sandbox.calls[0]
        self.assertIn("10.10.0.1", command)
        self.assertIn("10.10.0.6", command)
        # The network/broadcast addresses never leak into the command as a
        # single unexpanded token.
        self.assertNotIn("10.10.0.0/29", command)

    def test_ad_scan_fails_closed_when_range_sticks_out_of_scope(self):
        # 10.10.1.5 is OUTSIDE the declared 10.10.0.0/28 scope.
        result = self.run_tool("ad_scan", hosts="10.10.1.5/32")
        self.assertFalse(result.ok)
        self.assertIn("fail-closed", result.error)
        self.assertTrue(any("10.10.1.5" in h for h in result.data["refused"]))
        # Nothing executed.
        self.assertEqual(self.sandbox.calls, [])

    def test_ad_scan_loud_failure_on_unparseable_output(self):
        self.sandbox.outputs["netexec smb"] = SandboxResult(
            exit_code=127, stdout="bash: netexec: command not found\n",
            stderr="", backend="mock")
        result = self.run_tool("ad_scan", hosts=["10.10.0.7"])
        self.assertFalse(result.ok)
        self.assertIn("no parseable netexec JSON", result.error)

    def test_ad_scan_refuses_oversize_ranges(self):
        result = self.run_tool("ad_scan", hosts="10.10.0.0/24")
        self.assertFalse(result.ok)
        # /24 within the declared scope would still expand to 254 hosts —
        # the per-call cap refuses it before any scope or execution.
        self.assertIn("too many hosts", result.error)

    def test_shell_injection_under_wildcard_scope_is_refused(self):
        """Review fix #1 regression: a host string carrying shell metacharacters
        passes a '*.zone' wildcard scope but must still be refused BEFORE any
        command is built (injection defense, fail-closed)."""
        from aria_x.config import ScopeConfig as _SC
        from aria_x.tools.scope import Scope as _Scope
        self.config.scope = _SC(authorized=True, targets=["*.evil.test"],
                                 allow_loopback=True, allow_private=True, max_rps=1000.0)
        self.ctx.scope = _Scope(self.config.scope)
        for hostile in ("a;id;b.evil.test", "-u.evil.test", "x$(id).evil.test",
                        "sp ace.evil.test", "a|b.evil.test"):
            result = self.run_tool("ad_scan", hosts=[hostile])
            self.assertFalse(result.ok, hostile)
            self.assertIn("injection defense", result.error)
        self.assertEqual(self.sandbox.calls, [])

    def test_ipv6_zone_id_hosts_are_refused(self):
        """Round-2 review note: stdlib ipaddress accepts arbitrary text after
        '%' as a zone ID; the injection defense refuses zone-ID hosts whole."""
        result = self.run_tool("ad_scan", hosts=["fe80::1%eth0;id"])
        self.assertFalse(result.ok)
        self.assertIn("injection defense", result.error)
        self.assertEqual(self.sandbox.calls, [])

    def test_invalid_cidr_fails_whole_call_not_partial(self):
        """Review fix #2 regression: an invalid CIDR in a mixed list must fail
        the ENTIRE call — never silently scan the hosts that parsed fine."""
        result = self.run_tool("ad_scan", hosts=["10.10.0.1", "not-a-cidr/99"])
        self.assertFalse(result.ok)
        self.assertIn("invalid CIDR", result.error)
        self.assertEqual(self.sandbox.calls, [])

    def test_oversize_in_scope_range_reports_too_many_hosts(self):
        """Review fix #2 regression: an in-scope but huge range reports the
        real reason (too many hosts), not a scope refusal."""
        from aria_x.config import ScopeConfig as _SC
        from aria_x.tools.scope import Scope as _Scope
        self.config.scope = _SC(authorized=True, targets=["10.10.0.0/28", "10.0.0.0/8"],
                                 allow_loopback=True, allow_private=True, max_rps=1000.0)
        self.ctx.scope = _Scope(self.config.scope)
        result = self.run_tool("ad_scan", hosts="10.0.0.0/24")
        self.assertFalse(result.ok)
        self.assertIn("too many hosts", result.error)
        self.assertIn("split the range", result.error)
        self.assertEqual(self.sandbox.calls, [])

    def test_ad_scan_requires_scope(self):
        spec = self.registry.get("ad_scan").spec
        self.assertTrue(spec.requires_scope)
        self.assertEqual(spec.risk, "high")


class LootPipelineTests(V05TestCase):
    def _result(self, text: str) -> ToolResult:
        return ToolResult.success({"stub": True}, text=text)

    def test_output_with_key_shape_creates_fact_and_hint(self):
        text = "config dump:\naws_key = AKIAIOSFODNN7EXAMPLE\nmore"
        loot_scan(self.ctx, "file_read", {"path": "cfg.txt"}, self._result(text))
        facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                 if n.meta.get("source") == "loot"]
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].meta.get("loot_kind"), "aws_key")
        # The VALUE never enters node text (only the pattern kind + hash).
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", facts[0].title + facts[0].body)
        hints = [n for n in self.store.list_nodes(self.project.id, kind="hint")
                 if n.meta.get("source") == "loot"]
        self.assertEqual(len(hints), 1)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", hints[0].title + hints[0].body)

    def test_identical_output_dedups_but_new_kinds_add(self):
        text = "token: ghp_" + "a" * 30
        loot_scan(self.ctx, "terminal_exec", {"command": "cat f"}, self._result(text))
        loot_scan(self.ctx, "terminal_exec", {"command": "cat f"}, self._result(text))
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(len(loot_facts), 1)
        # A DIFFERENT evidence (new text) adds a new record.
        loot_scan(self.ctx, "terminal_exec", {"command": "cat g"},
                  self._result("Bearer " + "b" * 24))
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(len(loot_facts), 2)

    def test_self_trigger_guard_skips_credential_testing_calls(self):
        """The login-test loop bug: the model SENDS a credential in tool args;
        its echoed result must not be 'discovered' as fresh loot."""
        args = {"url": "http://127.0.0.1/login", "method": "POST",
                "body": "token=sk-" + "c" * 20}
        result = self._result("login ok, your token sk-" + "c" * 20)
        loot_scan(self.ctx, "http_request", args, result)
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(loot_facts, [])

    def test_authenticated_response_with_new_credential_is_recorded(self):
        """Review suggestion #1: a request AUTHENTICATED with one credential
        (in args) whose response leaks a DIFFERENT credential must record the
        new one — only the value actually present in args is self-trigger."""
        args = {"url": "http://127.0.0.1/api", "method": "GET",
                "headers": {"Authorization": "Bearer " + "f" * 24}}
        text = ("profile for user; env dump: " + "AKIA" + "1234567890ABCDEF")
        loot_scan(self.ctx, "http_request", args, self._result(text))
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(len(loot_facts), 1)
        self.assertEqual(loot_facts[0].meta.get("loot_kind"), "aws_key")

    def test_non_lootable_tool_never_scans(self):
        loot_scan(self.ctx, "add_fact", {"body": "sk-" + "d" * 20},
                  self._result("sk-" + "d" * 20))
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(loot_facts, [])

    def test_disabled_config_disables_pipeline(self):
        self.config.safety = SafetyConfig(loot_hints=False)
        loot_scan(self.ctx, "file_read", {"path": "x"},
                  self._result("AKIAIOSFODNN7EXAMPLE"))
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(loot_facts, [])

    def test_registry_hook_creates_loot_via_http_request(self):
        """Integration: the hook runs inside ToolRegistry.execute on real
        tool results (fixture-free: terminal_exec through the mock sandbox)."""
        self.sandbox.outputs["env"] = SandboxResult(
            exit_code=0, stdout="export API_KEY=sk-" + "e" * 18 + "\n",
            stderr="", backend="mock")
        result = self.run_tool("terminal_exec", command="env")
        self.assertTrue(result.ok)
        loot_facts = [n for n in self.store.list_nodes(self.project.id, kind="fact")
                      if n.meta.get("source") == "loot"]
        self.assertEqual(len(loot_facts), 1)
        self.assertEqual(loot_facts[0].meta.get("loot_tool"), "terminal_exec")

    def test_loot_kinds_high_precision_only(self):
        # Loose credential-looking strings must NOT trigger detection.
        self.assertEqual(loot_kinds("password=hunter2 session=abc123"), [])
        self.assertEqual(loot_kinds("see docs: token=1234 api_key=xyz"), [])
        # Key shapes DO.
        self.assertEqual(loot_kinds("found sk-abcdefgh1234567890"), ["api_key"])
        self.assertEqual(
            loot_kinds("-----BEGIN OPENSSH PRIVATE KEY-----"), ["private_key"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
