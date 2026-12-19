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
_MODULES = ("smb", "ldap", "kerberos")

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


def parse_ldapsearch_output(text: str) -> dict[str, Any]:
    """Parse ldapsearch -o ldif-output text into user/group entries (v0.6.0).

    ldapsearch emits LDIF (RFC 2849). We extract dn entries and classify
    them into user/group/ou assets. Unknown lines are counted unparsed.
    """
    entries: list[dict[str, Any]] = []
    unparsed = 0
    current_dn: str | None = None  # None = not inside an entry yet
    current_attrs: dict[str, list[str]] = {}
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            if current_dn is not None:
                entries.append({"dn": current_dn or "<RootDSE>", "attrs": current_attrs})
                current_dn = None
                current_attrs = {}
            continue
        if stripped.startswith("#"):
            continue
        if stripped.lower().startswith("dn:"):
            current_dn = stripped[3:].strip()
            # An empty dn: is the RootDSE — a valid entry.
            current_attrs = {}
        elif ":" in stripped and current_dn is not None:
            key, _, value = stripped.partition(":")
            current_attrs.setdefault(key.strip().lower(), []).append(value.strip())
        else:
            unparsed += 1
    if current_dn is not None:
        entries.append({"dn": current_dn or "<RootDSE>", "attrs": current_attrs})
    return {"entries": entries, "unparsed": unparsed}


def _ldap_entry_kind(entry: dict[str, Any]) -> tuple[str, str]:
    """Classify an LDIF entry into (asset_kind, asset_value) for the graph."""
    dn = str(entry.get("dn") or "")
    attrs = entry.get("attrs") or {}
    # RootDSE is a directory service descriptor, not a user.
    if dn == "<RootDSE>":
        naming = attrs.get("namingcontexts", attrs.get("defaultnamingcontext", [""]))
        return "service", f"ldap-rootdse:{naming[0]}" if naming and naming[0] else dn
    object_classes = [c.lower() for c in attrs.get("objectclass", [])]
    if any("organizationalunit" in oc for oc in object_classes):
        return "service", dn
    if any("group" in oc for oc in object_classes):
        return "service", dn
    # Default to user
    cn_values = attrs.get("cn", [])
    uid_values = attrs.get("uid", [])
    if cn_values:
        return "user", cn_values[0]
    if uid_values:
        return "user", uid_values[0]
    return "user", dn


def parse_kerberos_probe(text: str) -> dict[str, Any]:
    """Parse kerberos service probe output (kinit -S or similar).

    Returns reachable/unreachable + service details per host.
    """
    lines = str(text or "").splitlines()
    results: list[dict[str, Any]] = []
    unparsed = 0
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "kdc" in stripped.lower() or "88/tcp" in stripped or "88/udp" in stripped:
            parts = stripped.split()
            results.append({"raw": truncate(stripped, 200),
                            "reachable": "open" in stripped.lower() or "success" in stripped.lower()})
        else:
            unparsed += 1
    return {"results": results, "unparsed": unparsed}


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
    decisions: dict[str, Any] = {}  # host -> scope Decision (for DNS pinning)
    for host in hosts:
        try:
            decision = ctx.scope.require_host(host)
        except Exception as exc:
            refused.append(f"{host} ({getattr(exc, 'message', exc)})")
            continue
        ctx.scope.acquire_slot(host)
        decisions[host] = decision
        authorized.append(host)
    if refused:
        return ToolResult.failure(
            "refusing to scan: some hosts are outside the authorized scope (fail-closed)",
            data={"refused": refused, "authorized": authorized})

    started = time.monotonic()
    if module == "smb":
        command = f"netexec smb {' '.join(shlex.quote(h) for h in authorized)} --json"
    elif module == "ldap":
        # ldapsearch with anonymous bind against each host
        command = (f"for h in {' '.join(shlex.quote(h) for h in authorized)}; do "
                   f"ldapsearch -x -H ldap://$h -b '' -s base '(objectclass=*)' 2>&1; done")
    elif module == "kerberos":
        # Pure Python socket probe for Kerberos KDC (port 88) — no bash
        # quoting pitfalls, works everywhere the sandbox runs.
        import socket as _socket
        kerberos_results: list[dict[str, Any]] = []
        for h in authorized:
            # Reuse the decision saved during the authorization loop —
            # no second require_host/acquire_slot (single rate-limit slot).
            decision = decisions.get(h)
            _addr = str(decision.ips[0]) if decision and decision.ips else h
            reachable = False
            try:
                conn = _socket.create_connection((_addr, 88), timeout=5)
                conn.close()
                reachable = True
            except (OSError, _socket.timeout):
                reachable = False
            kerberos_results.append({"host": h, "reachable": reachable})
        # Build the summary fact and return directly (no sandbox execution).
        from ..models import Node
        for r in kerberos_results:
            if r["reachable"]:
                _endpoint = f"{r['host']}:88"
                if ctx.store.find_asset(ctx.project.id, "endpoint", _endpoint) is None:
                    ctx.store.upsert_asset(ctx.project.id, "endpoint", _endpoint,
                                           meta={"source": "ad_scan:kerberos",
                                                 "service": "kerberos"})
        ctx.store.add_node(Node.new(
            ctx.project.id, "fact",
            truncate(f"Kerberos KDC probe: {sum(1 for r in kerberos_results if r['reachable'])}"
                    f"/{len(kerberos_results)} reachable", 120),
            truncate(json.dumps(kerberos_results), 2000),
            meta={"source": "ad_scan:kerberos"}))
        audit(ctx, "ad_scan", "completed", ",".join(authorized),
              {"module": "kerberos", "reachable": sum(1 for r in kerberos_results if r["reachable"]),
               "total": len(kerberos_results)})
        data = {"module": "kerberos", "entries": len(kerberos_results),
                "reachable": sum(1 for r in kerberos_results if r["reachable"]),
                "results": kerberos_results}
        return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))
    else:
        return ToolResult.failure(f"unsupported module '{module}'",
                                  data={"allowed": list(_MODULES)})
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
        tool_label = {"smb": "netexec", "ldap": "ldapsearch",
                      "kerberos": "KDC probe"}.get(module, module)
        return ToolResult.failure(
            f"{tool_label} exited {result.exit_code}: {truncate(result.stderr or '', 300)}",
            data={"exit_code": result.exit_code})

    if module == "smb":
        parsed = parse_netexec_jsonl(stdout)
        records = parsed["hosts"]
    elif module == "ldap":
        parsed = parse_ldapsearch_output(stdout)
        records = parsed["entries"]
    elif module == "kerberos":
        parsed = parse_kerberos_probe(stdout)
        records = parsed["results"]
    else:
        return ToolResult.failure(f"unsupported module '{module}'")

    if not records:
        # Zero parsed events: either the tool is missing in the container or
        # the JSON format drifted — never let "empty" masquerade as "all fine".
        audit(ctx, "ad_scan", "error", ",".join(authorized),
              {"exit_code": result.exit_code, "unparsed": parsed["unparsed"],
               "note": "no parseable JSON events"})
        module_hint = {
            "smb": "is netexec installed and does it support --json?",
            "ldap": "is ldapsearch installed and did it return LDIF?",
            "kerberos": "did the KDC probe produce results?",
        }.get(module, "is the tool available in the sandbox image?")
        return ToolResult.failure(
            f"no parseable {module} results ({module_hint})",
            data={"exit_code": result.exit_code, "unparsed": parsed["unparsed"],
                  "stderr_excerpt": truncate(result.stderr or "", 300)})

    # Ingest: hosts + endpoints, shares, users, one summary fact.
    assets_created = 0
    summary_records: list[str] = []
    if module == "ldap":
        for entry in records:
            kind, value = _ldap_entry_kind(entry)
            if ctx.store.find_asset(ctx.project.id, kind, value) is None:
                ctx.store.upsert_asset(ctx.project.id, kind, value,
                                       meta={"source": "ad_scan:ldap", "dn": entry.get("dn", "")})
                assets_created += 1
            summary_records.append(truncate(f"{kind}: {value}", 120))
    elif module == "kerberos":
        for record in records:
            raw = record.get("raw", "")
            summary_records.append(truncate(f"KDC probe: {raw}", 120))
    else:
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
        truncate(f"AD scan ({module}) of {len(records)} entries", 120),
        truncate(json_dumps(summary_records, ensure_ascii=False), 2000),
        meta={"source": "ad_scan", "module": module}))

    elapsed_ms = int((time.monotonic() - started) * 1000)
    audit(ctx, "ad_scan", "completed", ",".join(authorized),
          {"hosts": len(records), "assets_created": assets_created,
           "unparsed": parsed["unparsed"], "elapsed_ms": elapsed_ms})
    data = {"module": module, "entries": len(records),
            **({"hosts": len(records)} if module == "smb" else {}),
            "assets_created": assets_created,
            "unparsed": parsed["unparsed"], "elapsed_ms": elapsed_ms,
            "records": records}
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="ad_scan",
        description=(
            "Enumerate Active Directory / internal services on explicitly given hosts "
            "(modules: smb/ldap/kerberos). SMB uses netexec in the sandbox; LDAP uses ldapsearch; Kerberos uses a pure-Python socket probe on port 88. Expands CIDR ranges "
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
