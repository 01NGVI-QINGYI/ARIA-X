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


    def test_cli_short_flags_after_ip_are_not_dash_ranges(self):
        """Round-2 fix #1: a short flag after an IP is a CLI argument, never a
        range — ping 10.10.0.5 -4 must pass."""
        scope = _scope(["10.10.0.0/28"])
        for cmd in ("ping 10.10.0.5 -4", "curl 10.10.0.5 -0",
                    "nmap 10.10.0.5 -200", "dig @10.10.0.5 -4"):
            decision = scope.check_command(cmd)
            self.assertTrue(decision.allowed, f"{cmd!r} -> {decision.reason}")

    def test_adjacent_dash_ranges_still_match(self):
        """The no-space nmap syntax must not regress when the \s* is removed."""
        self.assertFalse(_scope(["10.10.0.0/28"]).check_command(
            "nmap 10.10.0.1-254").allowed)
        self.assertTrue(_scope(["10.10.0.0/28"]).check_command(
            "nmap 10.10.0.1-5").allowed)

    def test_private_straddle_refused_under_allow_private_false(self):
        """Round-2 fix #3: a global-global range crossing 10/8 must be
        refused when allow_private=False — endpoint checks alone miss it."""
        scope = Scope(ScopeConfig(authorized=True, targets=["0.0.0.0/0"],
                                  allow_loopback=True, allow_private=False,
                                  max_rps=1000.0), allow_public_targets=True)
        decision = scope.check_command("nmap 9.0.0.1-11.0.0.1")
        self.assertFalse(decision.allowed)
        self.assertIn("overlaps reserved private", decision.reason)

    def test_loopback_straddle_refused_under_allow_loopback_false(self):
        scope = Scope(ScopeConfig(authorized=True, targets=["0.0.0.0/0"],
                                  allow_loopback=False, allow_private=True,
                                  max_rps=1000.0), allow_public_targets=True)
        decision = scope.check_command("nmap 126.0.0.1-128.0.0.1")
        self.assertFalse(decision.allowed)
        self.assertIn("overlaps reserved loopback", decision.reason)

    def test_straddle_passes_when_flags_allow(self):
        scope = Scope(ScopeConfig(authorized=True, targets=["0.0.0.0/0"],
                                  allow_loopback=True, allow_private=True,
                                  max_rps=1000.0), allow_public_targets=True)
        self.assertTrue(scope.check_command("nmap 9.0.0.1-11.0.0.1").allowed)

    def test_short_payload_jwt_detected(self):
        """Round-2 #4: the minimal teaching JWT ({"a":1}) has a 10-char
        payload; the {6,} bound catches it while bare eyJ still does not."""
        short = "eyJhbGciOiJIUzI1NiJ9.eyJhIjoxfQ.c2lnbmF0dXJlMTIzNDU2Nzg"
        self.assertIn("jwt", loot_kinds(short))
        self.assertNotEqual(redact(short), short)
        # The invariant still holds with the wider bound.
        self.assertIn("jwt", loot_kinds(short))
        self.assertEqual(loot_kinds("eyJhbGciOi bare"), [])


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


    def test_doctor_docker_netexec_found_no_warning(self):
        """Round-2 fix #2: image present + netexec installed -> clean check,
        no stale 'not found' warning."""
        import argparse
        import subprocess as sp

        def fake_run(argv, **kwargs):
            if "inspect" in " ".join(argv):
                return sp.CompletedProcess(argv, 0, "", "")
            return sp.CompletedProcess(
                argv, 0, "/usr/bin/netexec\n", "")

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
                    cli.cmd_doctor(args)
            payload = json.loads(buf.getvalue())
            entry = next(c for c in payload if c["check"] == "netexec")
            self.assertTrue(entry["ok"])
            self.assertIn("/usr/bin/netexec", entry["detail"])
            self.assertNotIn("warning", entry)  # found: no warning

    def test_doctor_docker_netexec_missing_warns_consistently(self):
        """Round-2 fix #2: image present + netexec MISSING -> ok=True (WARN
        style, matching the local/no-image branches), not ok=False."""
        import argparse
        import subprocess as sp

        def fake_run(argv, **kwargs):
            if "inspect" in " ".join(argv):
                return sp.CompletedProcess(argv, 0, "", "")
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
                    cli.cmd_doctor(args)
            payload = json.loads(buf.getvalue())
            entry = next(c for c in payload if c["check"] == "netexec")
            self.assertTrue(entry["ok"])  # WARN convention: ok=True
            self.assertIn("warning", entry)
            self.assertIn("not found", entry["detail"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
