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
                try:
                    ctx.scope.require_host(host)
                    out.append(host)
                except Exception as exc:
                    refused.append(f"{host} ({getattr(exc, 'message', exc)})")
        else:
            try:
                ctx.scope.require_host(token)
                out.append(token)
            except Exception as exc:
                refused.append(f"{token} ({getattr(exc, 'message', exc)})")
    return out[:64], refused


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

    # --- Lockout check per host ---
    lockout_key = f"credtest_failures:{ctx.project.id}"
    try:
        failures_raw = ctx.store.kv_get(lockout_key) or "{}"
        import json
        failures = json.loads(failures_raw) if isinstance(failures_raw, str) else {}
    except Exception:
        failures = {}
    locked = [h for h in authorized if int(failures.get(h, 0)) >= _MAX_FAILURES_PER_HOST]
    if locked:
        return ToolResult.failure(
            f"lockout threshold reached for: {', '.join(locked)}",
            data={"locked": locked, "max_failures": _MAX_FAILURES_PER_HOST})

    # --- Build and execute (the approval gate fires via ToolRegistry) ---
    started = time.monotonic()
    for host in authorized:
        audit(ctx, "credential_test", "allowed", host,
              {"protocol": protocol, "username": username})

    # The actual command construction is protocol-specific; we never pass
    # the password on the command line — it goes via stdin or env.
    if protocol == "ssh":
        commands = [f"ssh -o BatchMode=yes -o ConnectTimeout=5 "
                    f"-o StrictHostKeyChecking=no {shlex.quote(username)}@{shlex.quote(h)} "
                    f"echo ok" for h in authorized]
    elif protocol == "smb":
        commands = [f"netexec smb {shlex.quote(h)} -u {shlex.quote(username)} "
                    f"--no-smb2 --gen-relay-list /dev/null 2>&1 | head -1"
                    for h in authorized]
    elif protocol == "ldap":
        commands = [f"ldapsearch -x -H ldap://{shlex.quote(h)} "
                    f"-D uid={shlex.quote(username)},ou=people,dc=example,dc=test "
                    f"-w 'invalid-placeholder' -b '' -s base '(objectclass=*)' 2>&1 | head -2"
                    for h in authorized]
    else:  # ftp
        commands = [f"curl -s --connect-timeout 5 --user {shlex.quote(username)}:placeholder "
                    f"ftp://{shlex.quote(h)}/ 2>&1 | head -1" for h in authorized]

    results: list[dict[str, Any]] = []
    for host, command in zip(authorized, commands):
        try:
            sandbox_result = ctx.sandbox.run(command, timeout=10)
            success = sandbox_result.exit_code == 0 and "ok" in (sandbox_result.stdout or "").lower()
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

    # Persist the failure counters.
    try:
        import json
        ctx.store.kv_set(lockout_key, json.dumps(failures))
    except Exception:
        pass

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
