"""Active Directory / internal-network probing (v0.5.0).

Enterprise enumeration tools (netexec et al.) live in the sandbox container;
this tool orchestrates them the way the rest of ARIA-X does: every host is
authorized against the engagement scope at the parameter level BEFORE the
command is built, and the structured JSON output flows into the asset graph
instead of raw terminal text.

Why a dedicated tool instead of ``terminal_exec``: the terminal scope check is
a heuristic that matches literal IPs/URLs inside the command text. A raw
``netexec smb 10.0.0.0/24`` would authorize only the literal ``10.0.0.0``
while the tool scans all 254 addresses — a silent scope bypass. Here a CIDR
argument is expanded into individual addresses and EVERY address must pass
``require_host`` (fail-closed) before anything is executed.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shlex
import time
from typing import Any

from ..util import json_dumps, truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit

#: netexec JSON events are JSONL; tolerate mixed junk lines up to this count.
_MAX_SCAN_BYTES = 2_000_000
_MAX_HOSTS_PER_CALL = 64
_MODULES = ("smb",)

#: Strict DNS hostname shape (RFC-1123 labels). Anything else — shell
#: metacharacters, whitespace, leading '-' option injection — is refused.
_HOSTNAME_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def _is_safe_host(host: str) -> bool:
    """A host is usable in a command line only as a literal IP or a strict
    DNS hostname. This is injection defense, not scope: a `*.zone` scope may
    legitimately authorize a name that must STILL be refused here."""
    # RFC 4007 zone IDs ("fe80::1%eth0...") make stdlib ipaddress accept
    # ARBITRARY text after '%'; refuse them whole (link-local zone scanning
    # is out of scope for ad_scan anyway).
    if "%" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return bool(_HOSTNAME_RE.fullmatch(host))


def _expand_hosts(raw_hosts: Any) -> list[str]:
    """Expand a host list / comma string / CIDR into individual addresses.

    Ranges are expanded HERE (not in the shell) so each address can be
    authorized explicitly — this is the whole point of the tool. Any invalid
    CIDR raises ValueError so the caller fails the WHOLE call (never a silent
    partial execution); an oversize range raises before expansion.
    """
    if isinstance(raw_hosts, str):
        tokens = [t.strip() for t in raw_hosts.split(",") if t.strip()]
    elif isinstance(raw_hosts, (list, tuple)):
        tokens = [str(t).strip() for t in raw_hosts if str(t).strip()]
    else:
        return []
    out: list[str] = []
    for token in tokens:
        if "/" in token:
            try:
                network = ipaddress.ip_network(token, strict=False)
            except ValueError:
                raise ValueError(f"invalid CIDR {token!r} (refusing the whole call)") from None
            if network.num_addresses > _MAX_HOSTS_PER_CALL:
                raise ValueError(
                    f"too many hosts: range {token} expands to "
                    f"{network.num_addresses} (> {_MAX_HOSTS_PER_CALL}); split the range")
            out.extend(str(address) for address in network.hosts())
        else:
            out.append(token)
    if len(out) > _MAX_HOSTS_PER_CALL:
        raise ValueError(f"too many hosts ({len(out)} > {_MAX_HOSTS_PER_CALL}); "
                         "split the range")
    return out


def parse_netexec_jsonl(text: str) -> dict[str, Any]:
    """Parse netexec ``--json`` JSONL output into hosts/shares/users.

    Tolerant by design: unknown event shapes are counted as ``unparsed``
    instead of failing the whole scan, but ZERO parsed events is a loud
    failure (the tool may be missing or the output format drifted).
    """
    hosts: dict[str, dict[str, Any]] = {}
    unparsed = 0
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            if line:
                unparsed += 1
            continue
        try:
            event = json.loads(line)
        except ValueError:
            unparsed += 1
            continue
        if not isinstance(event, dict):
            unparsed += 1
            continue
        host = str(event.get("host") or event.get("ip") or "").strip()
        if not host:
            unparsed += 1
            continue
        record = hosts.setdefault(host, {
            "host": host, "port": None, "hostname": "", "shares": [], "users": [],
            "status": [], "service": "",
        })
        if event.get("port"):
            record["port"] = int(event.get("port") or 0) or record["port"]
        if event.get("hostname"):
            record["hostname"] = str(event.get("hostname"))
        if event.get("protocol"):
            record["service"] = str(event.get("protocol")).lower()
        status = str(event.get("status") or event.get("message") or "").strip()
        if status:
            record["status"].append(truncate(status, 200))
        for share in event.get("shares") or []:
            if isinstance(share, dict):
                name = str(share.get("name") or share.get("share") or "").strip()
                if name and name not in ("IPC$",):
                    record["shares"].append(name)
            elif share:
                record["shares"].append(str(share))
        for user in event.get("users") or []:
            if isinstance(user, dict):
                name = str(user.get("username") or user.get("name") or "").strip()
            else:
                name = str(user).strip()
            if name:
                record["users"].append(name)
    # Dedup within each host record.
    for record in hosts.values():
        record["shares"] = list(dict.fromkeys(record["shares"]))
        record["users"] = list(dict.fromkeys(record["users"]))
    return {"hosts": list(hosts.values()), "unparsed": unparsed}


def ad_scan(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    raw_hosts = kwargs.get("hosts")
    module = str(kwargs.get("module") or "smb").strip().lower()
    if not raw_hosts:
        return ToolResult.failure("hosts is required (list, comma string or CIDR)")
    if module not in _MODULES:
        return ToolResult.failure(f"unsupported module '{module}'",
                                  data={"allowed": list(_MODULES)})
    try:
        hosts = _expand_hosts(raw_hosts)
    except ValueError as exc:
        # Invalid CIDR / oversize range fails the WHOLE call — never a
        # silent partial execution of the hosts that parsed fine.
        return ToolResult.failure(str(exc))
    if not hosts:
        return ToolResult.failure("no valid hosts after expansion")
    # Injection defense BEFORE any scope work or command construction: every
    # host must be a literal IP or a strict DNS hostname. A wildcard scope may
    # authorize names that are still refused here — scope is authorization,
    # this is command-line safety. Fail-closed with culprits named.
    unsafe = [h for h in hosts if not _is_safe_host(h)]
    if unsafe:
        return ToolResult.failure(
            "refusing to scan: host strings are not literal IPs or strict DNS "
            "hostnames (injection defense; fail-closed)",
            data={"refused": unsafe})

    # Scope gate BEFORE any command is built: every expanded address must be
    # individually authorized. A CIDR in scope.authorized passes per-host; a
    # range sticking out of scope fails the WHOLE call with the culprits named.
    refused: list[str] = []
    authorized: list[str] = []
    for host in hosts:
        try:
            ctx.scope.require_host(host)
        except Exception as exc:
            refused.append(f"{host} ({getattr(exc, 'message', exc)})")
            continue
        ctx.scope.acquire_slot(host)
        authorized.append(host)
    if refused:
        return ToolResult.failure(
            "refusing to scan: some hosts are outside the authorized scope (fail-closed)",
            data={"refused": refused, "authorized": authorized})

    started = time.monotonic()
    command = f"netexec {module} {' '.join(shlex.quote(h) for h in authorized)} --json"
    audit(ctx, "ad_scan", "allowed", ",".join(authorized),
          {"module": module, "hosts": len(authorized)})
    try:
        result = ctx.sandbox.run(command, timeout=None)
    except Exception as exc:  # sandbox backend failure is a loud error
        return ToolResult.failure(f"sandbox failure: {type(exc).__name__}: {exc}")

    stdout = result.stdout or ""
    if result.exit_code != 0 and not stdout.strip():
        audit(ctx, "ad_scan", "error", ",".join(authorized),
              {"exit_code": result.exit_code, "stderr": truncate(result.stderr or "", 400)})
        return ToolResult.failure(
            f"netexec exited {result.exit_code}: {truncate(result.stderr or '', 300)}",
            data={"exit_code": result.exit_code})

    parsed = parse_netexec_jsonl(stdout)
    records = parsed["hosts"]
    if not records:
        # Zero parsed events: either the tool is missing in the container or
        # the JSON format drifted — never let "empty" masquerade as "all fine".
        audit(ctx, "ad_scan", "error", ",".join(authorized),
              {"exit_code": result.exit_code, "unparsed": parsed["unparsed"],
               "note": "no parseable JSON events"})
        return ToolResult.failure(
            "no parseable netexec JSON events (is netexec installed in the sandbox "
            "image and does its version support --json?)",
            data={"exit_code": result.exit_code, "unparsed": parsed["unparsed"],
                  "stderr_excerpt": truncate(result.stderr or "", 300)})

    # Ingest: hosts + endpoints, shares, users, one summary fact.
    assets_created = 0
    summary_records: list[str] = []
    for record in records:
        ip = record["host"]
        hostname = record.get("hostname") or ""
        value = hostname or ip
        if ctx.store.find_asset(ctx.project.id, "host", value) is None:
            ctx.store.upsert_asset(ctx.project.id, "host", value,
                                   meta={"ip": ip, "source": "ad_scan"})
            assets_created += 1
        port = record.get("port") or (445 if module == "smb" else 0)
        if port:
            endpoint = f"{ip}:{int(port)}"
            if ctx.store.find_asset(ctx.project.id, "endpoint", endpoint) is None:
                ctx.store.upsert_asset(ctx.project.id, "endpoint", endpoint,
                                       meta={"source": "ad_scan",
                                             "service": record.get("service") or module})
                assets_created += 1
        for share in record.get("shares", [])[:40]:
            share_value = f"\\\\{ip}\\{share}"
            if ctx.store.find_asset(ctx.project.id, "share", share_value) is None:
                ctx.store.upsert_asset(ctx.project.id, "share", share_value,
                                       meta={"source": "ad_scan", "host": ip})
                assets_created += 1
        for user in record.get("users", [])[:40]:
            if ctx.store.find_asset(ctx.project.id, "user", user) is None:
                ctx.store.upsert_asset(ctx.project.id, "user", user,
                                       meta={"source": "ad_scan", "host": ip})
                assets_created += 1
        summary_records.append(
            f"{ip} ({hostname or 'no hostname'}): {len(record['shares'])} shares, "
            f"{len(record['users'])} users, status {truncate('; '.join(record['status'][:2]), 80)}")

    from ..models import Node
    ctx.store.add_node(Node.new(
        ctx.project.id, "fact",
        truncate(f"AD scan ({module}) of {len(records)} host(s)", 120),
        truncate(json_dumps(summary_records, ensure_ascii=False), 2000),
        meta={"source": "ad_scan", "module": module}))

    elapsed_ms = int((time.monotonic() - started) * 1000)
    audit(ctx, "ad_scan", "completed", ",".join(authorized),
          {"hosts": len(records), "assets_created": assets_created,
           "unparsed": parsed["unparsed"], "elapsed_ms": elapsed_ms})
    data = {"module": module, "hosts": len(records), "assets_created": assets_created,
            "unparsed": parsed["unparsed"], "elapsed_ms": elapsed_ms,
            "records": records}
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="ad_scan",
        description=(
            "Enumerate Active Directory / internal services on explicitly given hosts "
            "(module: smb via netexec in the sandbox container). Expands CIDR ranges "
            "itself and authorizes EVERY address against the scope before building the "
            "command — a range sticking out of scope fails the whole call. Parses "
            "netexec --json output into host/endpoint/share/user assets plus a summary "
            "fact. Use terminal_exec only for tools this wrapper does not cover."
        ),
        parameters={
            "type": "object",
            "properties": {
                "hosts": {"type": "array", "items": {"type": "string"},
                          "description": "Individual hosts, or a CIDR like '10.0.0.0/29' "
                                         "(expanded and authorized per address)."},
                "module": {"type": "string", "enum": list(_MODULES)},
            },
            "required": ["hosts"],
        },
        risk="high", tags=("network", "ad", "discovery"), requires_scope=True,
    ), ad_scan)
