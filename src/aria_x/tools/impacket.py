"""Impacket text-output wrapper (v0.6.0).

Impacket tools (secretsdump.py, GetUserSPNs.py, wmiexec.py, etc.) emit
semi-structured text. This module ingests their output into the asset graph
the same way import_scan does for nmap/nuclei/ffuf — zero network traffic,
structured flowback only.

Supported tools and their parsing strategies:
- secretsdump.py: extract hashes (``user:hash:...`` lines) as credential assets
- GetUserSPNs.py: extract SPN entries as service assets + user assets
"""

from __future__ import annotations

import re
from typing import Any

from ..util import truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit, resolve_in_workdir
from pathlib import Path

#: Max lines to parse per invocation.
_MAX_LINES = 5000
#: Max assets per import.
_MAX_ASSETS = 200

_SECRETS_HASH_RE = re.compile(
    r"^((?:[\w.-]+\\)?[\w.$-]+):\d+:[a-f0-9]{32}:[a-f0-9]{32}:::$", re.I)
# Two-column format: SPN (left) then username (right), separated by whitespace.
_SPN_RE = re.compile(r"^(\S+\S*?\S)\s{2,}(\S+)\s*$")


def parse_secretsdump(text: str) -> dict[str, Any]:
    """Parse secretsdump.py output into hash/credential entries."""
    entries: list[dict[str, Any]] = []
    unparsed = 0
    for line in str(text or "").splitlines()[:_MAX_LINES]:
        stripped = line.strip()
        if not stripped or stripped.startswith("[*]") or stripped.startswith("[-]"):
            continue
        match = _SECRETS_HASH_RE.match(stripped)
        if match:
            entries.append({
                "username": match.group(1),
                # The raw line (containing the actual hash) is NEVER stored.
            })
        else:
            unparsed += 1
    return {"entries": entries, "unparsed": unparsed}


def parse_getuserspns(text: str) -> dict[str, Any]:
    """Parse GetUserSPNs.py output into SPN entries."""
    entries: list[dict[str, Any]] = []
    unparsed = 0
    for line in str(text or "").splitlines()[:_MAX_LINES]:
        stripped = line.strip()
        if not stripped or stripped.startswith("[*]") or stripped.startswith("[-]"):
            continue
        if stripped.startswith("---") or stripped.lower().startswith("serviceprincipalname"):
            continue  # header/separator lines
        match = _SPN_RE.match(stripped)
        if match:
            entries.append({
                "spn": match.group(1),
                "user": match.group(2),
            })
        else:
            unparsed += 1
    return {"entries": entries, "unparsed": unparsed}


_PARSERS = {
    "secretsdump": parse_secretsdump,
    "getuserspns": parse_getuserspns,
}


def import_impacket(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Ingest impacket tool output into the asset graph. Zero network traffic."""
    source = str(kwargs.get("source") or "").strip().lower()
    if source not in _PARSERS:
        return ToolResult.failure("source must be one of secretsdump, getuserspns",
                                  data={"allowed": sorted(_PARSERS)})
    path = str(kwargs.get("path") or "").strip()
    text = str(kwargs.get("text") or "").strip()
    if bool(path) == bool(text):
        return ToolResult.failure("provide exactly one of path or text")

    if path:
        try:
            resolved = resolve_in_workdir(ctx, path, must_exist=True)
        except Exception as exc:
            return ToolResult.failure(f"cannot read '{path}': {getattr(exc, 'message', exc)}")
        try:
            with open(resolved, "rb") as fh:
                raw_bytes = fh.read(500_001)
            if len(raw_bytes) > 500_000:
                return ToolResult.failure("impacket output exceeds 500000 bytes")
            content = raw_bytes.decode("utf-8", "replace")
        except OSError as exc:
            return ToolResult.failure(f"cannot read '{path}': {exc}")
    else:
        if len(text.encode("utf-8", "replace")) > 500_000:
            return ToolResult.failure("impacket output exceeds 500000 bytes")
        content = text
    if not content.strip():
        return ToolResult.failure("impacket output is empty")

    parsed = _PARSERS[source](content)
    entries = parsed["entries"]
    if not entries:
        audit(ctx, "import_impacket", "error", source,
              {"note": "no parseable entries"})
        return ToolResult.failure(
            f"no parseable {source} entries (is the output from the right tool?)",
            data={"unparsed": parsed["unparsed"]})

    assets_created = 0
    summary: list[str] = []
    for entry in entries[:_MAX_ASSETS]:
        if source == "secretsdump":
            username = entry["username"]
            if ctx.store.find_asset(ctx.project.id, "credential", username) is None:
                ctx.store.upsert_asset(ctx.project.id, "credential", username,
                                       meta={"source": "import:impacket",
                                             "tool": "secretsdump",
                                             "note": "NTLM hash found (value redacted)"})
                assets_created += 1
            summary.append(f"credential: {username} (NTLM)")
        elif source == "getuserspns":
            spn = entry["spn"]
            user = entry["user"]
            if ctx.store.find_asset(ctx.project.id, "service", spn) is None:
                ctx.store.upsert_asset(ctx.project.id, "service", spn,
                                       meta={"source": "import:impacket",
                                             "tool": "getuserspns", "user": user})
                assets_created += 1
            if user and ctx.store.find_asset(ctx.project.id, "user", user) is None:
                ctx.store.upsert_asset(ctx.project.id, "user", user,
                                       meta={"source": "import:impacket",
                                             "tool": "getuserspns"})
                assets_created += 1
            summary.append(f"SPN: {spn} → {user}")

    from ..models import Node
    ctx.store.add_node(Node.new(
        ctx.project.id, "fact",
        truncate(f"Impacket {source} import: {len(entries)} entries", 120),
        truncate("\n".join(summary), 2000),
        meta={"source": f"import:impacket:{source}"}))

    audit(ctx, "import_impacket", "completed", source,
          {"entries": len(entries), "assets_created": assets_created,
           "unparsed": parsed["unparsed"]})
    data = {"source": source, "entries": len(entries),
            "assets_created": assets_created, "unparsed": parsed["unparsed"],
            "summary": summary[:20]}
    from ..util import json_dumps
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="import_impacket",
        description=(
            "Ingest impacket tool output into the asset graph: secretsdump "
            "(NTLM hashes → credential assets, values REDACTED) or getuserspns "
            "(SPNs → service/user assets). Zero network traffic — run the impacket "
            "tool separately (terminal_exec) and import its output here via path= "
            "(workdir-jailed) or text=. Hash VALUES are never stored or logged."
        ),
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string", "enum": ["secretsdump", "getuserspns"]},
                "path": {"type": "string",
                         "description": "Output file inside the engagement workdir."},
                "text": {"type": "string", "description": "Raw output inline."},
            },
            "required": ["source"],
        },
        risk="medium", tags=("import", "ad", "recon", "blackboard"),
    ), import_impacket)
