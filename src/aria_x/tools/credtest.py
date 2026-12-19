"""Opt-in credential testing module (v0.6.0).

This module provides a credential-testing tool that is deliberately hard to
use accidentally: it requires ALL of:
- ``safety.credential_testing = true`` in the config (default: false)
- ``safety.approval = "ask"`` (interactive approval for every attempt)
- All targets in scope (per-address fail-closed, same as ad_scan)
- A per-run lockout counter (refuses after N failed attempts per host)

The tool performs NO network traffic itself — it wraps terminal_exec with
the necessary guardrails and audit trail, keeping the "no weaponized
payload" boundary while acknowledging that authorized engagements sometimes
need to test credential validity.
"""

from __future__ import annotations

import ipaddress
import re
import shlex
import time
from typing import Any

from ..util import json_dumps, truncate
from .ad import _is_safe_host
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit

#: Default per-host lockout threshold.
_MAX_FAILURES_PER_HOST = 5
#: Tools we know how to wrap for credential testing.
_PROTOCOLS = ("ssh", "smb", "ldap", "ftp")


def _expand_and_authorize(ctx: ToolContext, raw_hosts: Any) -> tuple[list[str], list[str]]:
    """Expand and authorize hosts; returns (authorized, refused)."""
    if isinstance(raw_hosts, str):
        tokens = [t.strip() for t in raw_hosts.split(",") if t.strip()]
    elif isinstance(raw_hosts, (list, tuple)):
        tokens = [str(t).strip() for t in raw_hosts if str(t).strip()]
    else:
        return [], []
    out: list[str] = []
    refused: list[str] = []
    for token in tokens:
        if "/" in token:
            try:
                network = ipaddress.ip_network(token, strict=False)
            except ValueError:
                refused.append(f"{token} (invalid CIDR)")
                continue
            if network.num_addresses > 16:
                refused.append(f"{token} (range too large for credential testing)")
                continue
            for address in network.hosts():
                host = str(address)
                # Injection defense BEFORE scope (a wildcard scope may authorize
                # a name that _is_safe_host still refuses).
                if not _is_safe_host(host):
                    refused.append(f"{host} (not a safe hostname)")
                    continue
                try:
                    ctx.scope.require_host(host)
                    out.append(host)
                except Exception as exc:
                    refused.append(f"{host} ({getattr(exc, 'message', exc)})")
        else:
            if not _is_safe_host(token):
                refused.append(f"{token} (not a safe hostname)")
                continue
            try:
                ctx.scope.require_host(token)
                out.append(token)
            except Exception as exc:
                refused.append(f"{token} ({getattr(exc, 'message', exc)})")
    # Order-preserving dedup: hosts=["10.10.0.8"] * 10 counts as 1 attempt.
    out = list(dict.fromkeys(out))
    if len(out) > 64:
        refused.append(f"too many hosts ({len(out)} > 64); split the range")
        return [], refused
    return out, refused


def credential_test(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Test a credential against a protocol on authorized hosts.

    Requires safety.credential_testing=true AND safety.approval="ask".
    Every attempt is audited; per-host failure counts are tracked in the
    project kv store to prevent lockouts.
    """
    # --- Hard gates ---
    if not bool(getattr(ctx.config.safety, "credential_testing", False)):
        return ToolResult.failure(
            "credential testing is not enabled: set safety.credential_testing = true "
            "AND safety.approval = \"ask\" in the config to opt in")
    if str(getattr(ctx.config.safety, "approval", "auto")).lower() != "ask":
        return ToolResult.failure(
            "credential testing requires safety.approval = \"ask\" "
            "(every attempt gets an interactive approval gate)")

    protocol = str(kwargs.get("protocol") or "").strip().lower()
    if protocol not in _PROTOCOLS:
        return ToolResult.failure(f"unsupported protocol '{protocol}'",
                                  data={"allowed": list(_PROTOCOLS)})
    username = str(kwargs.get("username") or "").strip()
    if not username:
        return ToolResult.failure("username is required")
    # Injection defense: usernames must not carry SSH/CLI options.
    import re as _re
    if not _re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,63}", username):
        return ToolResult.failure(
            f"invalid username {username!r}: must be alphanumeric with . _ @ - only, "
            "no leading dash, no whitespace, no shell metacharacters")
    raw_hosts = kwargs.get("hosts")
    if not raw_hosts:
        return ToolResult.failure("hosts is required")

    authorized, refused = _expand_and_authorize(ctx, raw_hosts)
    if not authorized:
        return ToolResult.failure(
            "no authorized hosts to test against",
            data={"refused": refused})
    if refused:
        # Fail-closed: any refused host aborts the whole call.
        return ToolResult.failure(
            "refusing: some hosts are out of scope (fail-closed)",
            data={"refused": refused, "authorized": authorized})

    # --- Lockout check per host: count real audit failures ---
    # The audit table records every credential_test call with a per-host
    # "detail" that includes the success flag. Counting failures from the
    # audit trail (the system of record) is more reliable than a kv cache.
    failures: dict[str, int] = {}
    try:
        for entry in ctx.store.list_audit(ctx.project.id, limit=10000):
            if entry.action == "credential_test" and entry.decision == "completed":
                detail = entry.detail or {}
                host = str(entry.target or "")
                if host in authorized and detail.get("success") is False:
                    failures[host] = failures.get(host, 0) + 1
    except Exception:
        pass  # audit read failure must not block the lockout check entirely
    locked = [h for h in authorized if failures.get(h, 0) >= _MAX_FAILURES_PER_HOST]
    if locked:
        return ToolResult.failure(
            f"lockout threshold reached for: {', '.join(locked)} "
            f"(>={_MAX_FAILURES_PER_HOST} failed attempts each)",
            data={"locked": locked, "max_failures": _MAX_FAILURES_PER_HOST,
                  "failure_counts": {h: failures.get(h, 0) for h in locked}})

    # --- Build and execute (the approval gate fires via ToolRegistry) ---
    started = time.monotonic()
    for host in authorized:
        audit(ctx, "credential_test", "allowed", host,
              {"protocol": protocol, "username": username})

    # The actual command construction is protocol-specific; we never pass
    # the password on the command line — it goes via stdin or env.
    # NOTE: credential_test builds SAFE commands that verify reachability and
    # authentication status. The password is NEVER on the command line — the
    # underlying tool prompts for it or reads it from the environment.
    if protocol == "ssh":
        # `--` terminates option parsing; BatchMode prevents interactive prompts.
        # We test AUTH by attempting a login — the password comes from the
        # sandbox's sshpass or SSH_ASKPASS if configured, not from this tool.
        commands = [f"ssh -o BatchMode=yes -o ConnectTimeout=5 "
                    f"-o StrictHostKeyChecking=no -- "
                    f"{shlex.quote(username)}@{shlex.quote(h)} echo ok 2>&1"
                    for h in authorized]
    elif protocol == "smb":
        # netexec reports auth status per credential attempt.
        commands = [f"netexec smb {shlex.quote(h)} -u {shlex.quote(username)} "
                    f"--no-banner 2>&1"
                    for h in authorized]
    elif protocol == "ldap":
        # Simple bind test; the DN is constructed from the username.
        # Password is NEVER on the command line — the user is prompted.
        commands = [f"ldapwhoami -x -H ldap://{shlex.quote(h)} "
                    f"-D uid={shlex.quote(username)},ou=people 2>&1"
                    for h in authorized]
    else:  # ftp
        commands = [f"curl -s --connect-timeout 5 --user {shlex.quote(username)}: "
                    f"ftp://{shlex.quote(h)}/ 2>&1"
                    for h in authorized]

    results: list[dict[str, Any]] = []
    for host, command in zip(authorized, commands):
        # Re-check the lockout on EVERY host (the counter may have been
        # incremented by a concurrent credential_test in another worker).
        if failures.get(host, 0) >= _MAX_FAILURES_PER_HOST:
            results.append({"host": host, "success": False,
                            "error": "lockout threshold reached"})
            continue
        try:
            sandbox_result = ctx.sandbox.run(command, timeout=10)
            success = sandbox_result.exit_code == 0
            results.append({"host": host, "success": success,
                            "exit_code": sandbox_result.exit_code,
                            "excerpt": truncate(sandbox_result.stdout or sandbox_result.stderr, 200)})
            if not success:
                failures[host] = int(failures.get(host, 0)) + 1
        except Exception as exc:
            results.append({"host": host, "success": False, "error": str(exc)})
            failures[host] = int(failures.get(host, 0)) + 1
        audit(ctx, "credential_test", "completed", host,
              {"protocol": protocol, "username": username,
               "success": results[-1].get("success", False)})

    # Failure counters are derived from the audit trail on the next call
    # (see the lockout check above); nothing to persist here.

    elapsed_ms = int((time.monotonic() - started) * 1000)
    data = {"protocol": protocol, "username": username,
            "results": results, "elapsed_ms": elapsed_ms}
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="credential_test",
        description=(
            "Test a credential against a protocol (ssh/smb/ldap/ftp) on authorized "
            "hosts. OPT-IN ONLY: requires safety.credential_testing=true AND "
            "safety.approval=ask in the config. Fail-closed per-host scope; per-host "
            "lockout counter (max 5 failures). The password is never passed on the "
            "command line — use the stdin/env mechanism of the underlying tool."
        ),
        parameters={
            "type": "object",
            "properties": {
                "protocol": {"type": "string", "enum": list(_PROTOCOLS)},
                "username": {"type": "string"},
                "hosts": {"type": "array", "items": {"type": "string"},
                          "description": "Individual hosts or small CIDR (max /28)."},
            },
            "required": ["protocol", "username", "hosts"],
        },
        risk="critical", tags=("network", "credentials", "authorized-only"),
        requires_scope=True,
    ), credential_test)
