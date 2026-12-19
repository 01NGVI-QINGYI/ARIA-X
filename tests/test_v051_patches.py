"""v0.5.1 regression tests: terminal CIDR/dash-range scope, doctor netexec,
loot shape expansion and the loot-subset-of-redaction invariant."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from aria_x.config import AriaXConfig, SandboxConfig, ScopeConfig
from aria_x.store import Store
from aria_x.tools.loot import loot_kinds, loot_scan
from aria_x.tools.base import ToolContext, ToolResult
from aria_x.tools.scope import Scope
from aria_x.util import redact

import aria_x.cli as cli


def _scope(targets: list[str], deny: list[str] | None = None) -> Scope:
    return Scope(ScopeConfig(authorized=True, targets=targets, deny=deny or [],
                             allow_loopback=True, allow_private=True, max_rps=1000.0))


class TerminalRangeScopeTests(unittest.TestCase):
    """check_command CIDR + dash-range authorization (the terminal_exec/PTY
    heuristic bypass fix — same class as the ad_scan wrapper already closed)."""

    def test_cidr_outside_declared_range_is_refused(self):
        decision = _scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.0/24")
        self.assertFalse(decision.allowed)
        self.assertIn("unauthorized address", decision.reason)

    def test_cidr_inside_declared_range_is_allowed(self):
        self.assertTrue(_scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.0/29").allowed)
        self.assertTrue(_scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.7/32").allowed)

    def test_cidr_refuses_without_refusing_the_single_ip(self):
        # /24 straddles the /28 boundary: the literal 10.10.0.0 alone would
        # pass, the range must not.
        decision = _scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.0/24")
        self.assertFalse(decision.allowed)

    def test_dash_range_outside_scope_refused(self):
        decision = _scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.1-254")
        self.assertFalse(decision.allowed)
        self.assertIn("unauthorized address", decision.reason)

    def test_dash_range_inside_scope_allowed(self):
        self.assertTrue(_scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.1-5").allowed)
        self.assertTrue(_scope(["10.10.0.0/24"]).check_command(
            "nmap 10.10.0.1-254").allowed)

    def test_dash_range_overlapping_deny_net_refused(self):
        decision = _scope(["10.10.0.0/24"], deny=["10.10.0.65"]).check_command(
            "nmap 10.10.0.60-70")
        self.assertFalse(decision.allowed)
        self.assertIn("overlaps deny", decision.reason)

    def test_cidr_overlapping_deny_net_refused(self):
        decision = _scope(["10.10.0.0/24"], deny=["10.10.0.100/32"]).check_command(
            "nmap 10.10.0.0/24")
        self.assertFalse(decision.allowed)

    def test_url_paths_are_never_ranges(self):
        """/24 or /1-5 inside an authorized URL path must not be parsed as a
        network range (the URL was authorized whole by the URL loop)."""
        scope = _scope(["10.10.0.0/28"])
        self.assertTrue(scope.check_command("curl http://10.10.0.5/24").allowed)
        self.assertTrue(scope.check_command(
            "curl -X GET http://10.10.0.5/16/items").allowed)
        self.assertTrue(scope.check_command("curl http://10.10.0.5/1-5").allowed)

    def test_oversize_cidr_never_expands(self):
        """/8 inside a declared /16: subnet_of fails, size 65536 > expand limit
        -> refused WITHOUT expanding (O(1) path)."""
        decision = _scope(["10.10.0.0/16"]).check_command("nmap 10.0.0.0/8")
        self.assertFalse(decision.allowed)

    def test_oversize_dash_range_refused(self):
        decision = _scope(["10.10.0.0/28"]).check_command("nmap 10.10.0.1-10.10.5.254")
        self.assertFalse(decision.allowed)

    def test_range_spanning_address_classes_refused(self):
        # 9.255.255.x (global) -> 10.0.0.1 (private): increasing range that
        # straddles the address-class boundary must be refused outright.
        decision = _scope(["9.255.255.0/24", "10.0.0.0/8"]).check_command(
            "nmap 9.255.255.250-10.0.0.1")
        self.assertFalse(decision.allowed)
        self.assertIn("spans address classes", decision.reason)

    def test_decreasing_dash_range_refused(self):
        decision = _scope(["10.10.0.0/24"]).check_command("nmap 10.10.0.5-3")
        self.assertFalse(decision.allowed)

    def test_terminal_exec_rejects_out_of_scope_cidr(self):
        """End-to-end through the tool layer (terminal_exec and PTY sessions
        share check_command)."""
        import threading
        from aria_x.events import EventBus
        from aria_x.models import Project
        from aria_x.tools.builtin import build_registry
        from aria_x.tools.sandbox import MockSandbox
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "work"
            workdir.mkdir()
            config = AriaXConfig()
            config.scope = ScopeConfig(authorized=True, targets=["10.10.0.0/28"],
                                       allow_loopback=True, allow_private=True,
                                       max_rps=1000.0)
            config.sandbox = SandboxConfig(backend="mock", max_output=4000, timeout=5)
            project = Project.new("t", "g")
            store = Store(":memory:")
            store.create_project(project)
            ctx = ToolContext(project=project, run_id="r", task_id="t", agent="a",
                              role="worker", store=store, config=config,
                              events=EventBus(), scope=Scope(config.scope),
                              sandbox=MockSandbox(config.sandbox, workdir),
                              workdir=workdir)
            registry = build_registry(ctx)
            result = registry.execute("terminal_exec",
                                      {"command": "nmap 10.10.0.0/24"}, ctx)
            self.assertFalse(result.ok)
            self.assertIn("scope", result.error.lower())
            store.close()


class LootShapeTests(unittest.TestCase):
    def test_jwt_three_part_positive_and_negative(self):
        good = "eyJ" + "A" * 8 + ".eyJ" + "B" * 8 + "." + "C" * 8
        self.assertEqual(loot_kinds(good), ["jwt"])
        # Bare eyJ prefix / single-segment Base64 JSON must NOT fire.
        self.assertEqual(loot_kinds("eyJhbGciOi bare"), [])
        self.assertEqual(loot_kinds("payload eyJkYXRhIjogMX0 here"), [])
        # Two parts only — not a JWT.
        self.assertEqual(loot_kinds("eyJ" + "A" * 8 + ".eyJ" + "B" * 8), [])

    def test_new_token_families_detected(self):
        self.assertIn("gitlab_token", loot_kinds("token glpat-" + "d" * 24))
        self.assertIn("slack_token", loot_kinds("hook xoxb-" + "e" * 12))
        self.assertIn("google_api_key", loot_kinds("key AIza" + "f" * 35))

    def test_loot_detection_is_subset_of_redaction(self):
        """The hard invariant: EVERY shape the loot detector fires on MUST be
        redacted by the global util.redact before it reaches logs/context."""
        samples = {
            "api_key": "sk-" + "a" * 20,
            "aws_key": "AKIA" + "1234567890ABCDEF",
            "github_token": "ghp_" + "b" * 30,
            "bearer_token": "Bearer " + "c" * 24,
            "private_key": "-----BEGIN OPENSSH PRIVATE KEY-----",
            "jwt": "eyJ" + "A" * 8 + ".eyJ" + "B" * 8 + "." + "C" * 8,
            "gitlab_token": "glpat-" + "d" * 24,
            "slack_token": "xoxb-" + "e" * 12,
            "google_api_key": "AIza" + "f" * 35,
        }
        for kind, sample in samples.items():
            self.assertIn(kind, loot_kinds(sample), f"loot {kind} failed to fire")
            self.assertNotEqual(redact(sample), sample,
                                f"REDACTION GAP for loot kind {kind}")

    def test_private_key_header_redacted_globally(self):
        text = "found key:\n-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n"
        red = redact(text)
        self.assertNotIn("PRIVATE KEY", red)


class DoctorNetexecTests(unittest.TestCase):
    def test_doctor_reports_netexec_warn_on_local(self):
        """Full-path: run the real cmd_doctor with a local backend and capture
        its JSON output; netexec missing must be a WARNING, not a failure."""
        import argparse
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "c.toml"
            config_path.write_text(
                'name = "t"\n[scope]\nauthorized = true\ntargets = ["127.0.0.1"]\n',
                encoding="utf-8")
            args = argparse.Namespace(config=str(config_path), llm=False, json=True)
            buf = io.StringIO()
            with mock.patch.object(cli.shutil, "which", return_value=None):
                with redirect_stdout(buf):
                    exit_code = cli.cmd_doctor(args)
            self.assertEqual(exit_code, 0)  # WARN never fails the gate
            payload = json.loads(buf.getvalue())
            entry = next(c for c in payload if c["check"] == "netexec")
            self.assertTrue(entry["ok"])          # WARN style: ok=true + warning
            self.assertEqual(entry["detail"], "not found")
            self.assertIn("warning", entry)
            self.assertIn("ad_scan", entry["warning"])

    def test_doctor_netexec_found_passes(self):
        import argparse
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "c.toml"
            config_path.write_text(
                'name = "t"\n[scope]\nauthorized = true\ntargets = ["127.0.0.1"]\n',
                encoding="utf-8")
            args = argparse.Namespace(config=str(config_path), llm=False, json=True)
            buf = io.StringIO()
            with mock.patch.object(cli.shutil, "which", return_value="/usr/bin/nxc"):
                with redirect_stdout(buf):
                    exit_code = cli.cmd_doctor(args)
            self.assertEqual(exit_code, 0)
            payload = json.loads(buf.getvalue())
            entry = next(c for c in payload if c["check"] == "netexec")
            self.assertEqual(entry["detail"], "local PATH")
            self.assertNotIn("warning", entry)

    def test_doctor_docker_missing_image_never_pulls(self):
        """docker backend with no local image: inspect fails -> WARN, and the
        docker binary must be invoked ONLY with image inspect (never pull)."""
        import argparse
        calls: list[list[str]] = []

        def fake_run(argv, **kwargs):
            calls.append(list(argv))
            import subprocess as sp
            return sp.CompletedProcess(argv, 1, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "c.toml"
            config_path.write_text(
                'name = "t"\n[scope]\nauthorized = true\ntargets = ["127.0.0.1"]\n'
                '[sandbox]\nbackend = "docker"\n',
                encoding="utf-8")
            args = argparse.Namespace(config=str(config_path), llm=False, json=True)
            buf = io.StringIO()
            with mock.patch.object(cli.subprocess, "run", side_effect=fake_run), \
                    mock.patch("aria_x.tools.sandbox.DockerSandbox.ensure_ready",
                              return_value=(True, "docker (mock)")):
                with redirect_stdout(buf):
                    exit_code = cli.cmd_doctor(args)
            self.assertEqual(exit_code, 0)
            payload = json.loads(buf.getvalue())
            entry = next(c for c in payload if c["check"] == "netexec")
            self.assertIn("no pull performed", entry["detail"])
            self.assertIn("warning", entry)
            # Only inspect was issued against the image — no pull, no run.
            for argv in calls:
                self.assertNotIn("pull", " ".join(argv))
                if "inspect" not in " ".join(argv):
                    self.fail(f"unexpected docker invocation: {argv}")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
