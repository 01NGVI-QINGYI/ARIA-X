"""Structured scan-result importers.

Heavy scanning belongs to mature external tools (run inside the sandbox
container); ARIA-X orchestrates and keeps the evidence graph. This module
turns three common machine-readable outputs into blackboard records:

* ``nmap -oX``        -> host/endpoint assets + one summary fact
* ``nuclei -jsonl``   -> findings (scanner-verified, confidence=low) + assets
* ``ffuf -of json``   -> endpoint assets with status/length metadata

Every record keeps its source and raw position so the planner can decide what
to verify next instead of re-reading raw tool output by eye.
"""

from __future__ import annotations

import json
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping

from ..models import Node
from ..util import json_dumps, redact, truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit, resolve_in_workdir

MAX_IMPORT_BYTES = 5_000_000
MAX_ASSETS_PER_IMPORT = 200
MAX_FINDINGS_PER_IMPORT = 50
_SEVERITIES = {"critical", "high", "medium", "low", "info"}

# ---------------------------------------------------------------------------
# parsers (pure, no I/O — unit-testable)
# ---------------------------------------------------------------------------


def parse_nmap_xml(text: str) -> dict[str, Any]:
    """Parse ``nmap -oX`` output into host/port records."""
    root = ET.fromstring(text)
    hosts: list[dict[str, Any]] = []
    for host in root.iter("host"):
        # Prefer the ipv4/ipv6 address; a host can also carry a MAC address
        # element, which must never be ingested as the host identifier.
        ip = ""
        for address in host.findall("address"):
            if str(address.get("addrtype", "")).lower() in {"ipv4", "ipv6"}:
                ip = str(address.get("addr", "")) or ip
                if ip:
                    break
        if not ip:
            continue
        hostname = ""
        hostname_el = host.find("hostnames/hostname")
        if hostname_el is not None:
            hostname = str(hostname_el.get("name", ""))
        ports: list[dict[str, Any]] = []
        for port in host.iter("port"):
            state_el = port.find("state")
            state = str(state_el.get("state", "")) if state_el is not None else ""
            if state != "open":
                continue
            service_el = port.find("service")
            service = {}
            if service_el is not None:
                service = {"name": str(service_el.get("name", "") or ""),
                           "product": str(service_el.get("product", "") or ""),
                           "version": str(service_el.get("version", "") or "")}
            record = {"port": int(port.get("portid", "0") or 0)}
            if service:
                record["service"] = service
            ports.append(record)
        hosts.append({"ip": ip, "hostname": hostname, "ports": ports})
    return {"kind": "nmap", "hosts": hosts}


def parse_nuclei_jsonl(text: str) -> dict[str, Any]:
    """Parse ``nuclei -jsonl`` output into finding records."""
    findings: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        info = item.get("info") if isinstance(item.get("info"), dict) else {}
        severity = str(info.get("severity", "info") or "info").lower()
        if severity not in _SEVERITIES:
            severity = "info"
        extracted = item.get("extracted-results")
        if isinstance(extracted, list):
            extract_text = "; ".join(str(part) for part in extracted[:8])
        else:
            extract_text = str(item.get("extract") or "")
        findings.append({
            "template_id": str(item.get("template-id") or item.get("templateID") or ""),
            "name": str(info.get("name", "") or item.get("template-id", "")),
            "severity": severity,
            "host": str(item.get("host", "") or ""),
            "matched_at": str(item.get("matched-at", "") or item.get("matched_at", "") or ""),
            "extract": extract_text,
            "type": str(item.get("type", "") or ""),
        })
    return {"kind": "nuclei", "findings": findings}


def parse_ffuf_json(text: str) -> dict[str, Any]:
    """Parse ``ffuf -of json`` output into endpoint records."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"invalid ffuf JSON: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("ffuf JSON must be an object")
    results: list[dict[str, Any]] = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        results.append({
            "url": str(item.get("url", "") or ""),
            "status": int(item.get("status", 0) or 0),
            "length": int(item.get("length", 0) or 0),
            "words": int(item.get("words", 0) or 0),
        })
    return {"kind": "ffuf", "results": results}


_PARSERS = {
    "nmap": parse_nmap_xml,
    "nuclei": parse_nuclei_jsonl,
    "ffuf": parse_ffuf_json,
}


# ---------------------------------------------------------------------------
# blackboard ingestion
# ---------------------------------------------------------------------------


def _ingest_nmap(ctx: ToolContext, parsed: Mapping[str, Any]) -> dict[str, Any]:
    assets: list[str] = []
    created = 0
    for host in parsed.get("hosts", []):
        if created >= MAX_ASSETS_PER_IMPORT:
            break
        ip = str(host.get("ip", "")).strip()
        if not ip:
            continue
        hostname = str(host.get("hostname", "")).strip()
        value = hostname or ip
        if ctx.store.find_asset(ctx.project.id, "host", value) is None:
            ctx.store.upsert_asset(ctx.project.id, "host", value,
                                   meta={"ip": ip, "source": "import:nmap"})
            created += 1
        assets.append(value)
        for port in host.get("ports", []):
            if created >= MAX_ASSETS_PER_IMPORT:
                break
            endpoint = f"{ip}:{int(port.get('port', 0))}"
            if ctx.store.find_asset(ctx.project.id, "endpoint", endpoint) is None:
                ctx.store.upsert_asset(ctx.project.id, "endpoint", endpoint,
                                       meta={"source": "import:nmap",
                                             **(port.get("service") or {})})
                created += 1
    open_ports = sum(len(h.get("ports", [])) for h in parsed.get("hosts", []))
    return {"assets_created": created, "hosts": len(parsed.get("hosts", [])),
            "open_ports": open_ports, "assets": assets}


def _ingest_nuclei(ctx: ToolContext, parsed: Mapping[str, Any]) -> dict[str, Any]:
    findings_created = 0
    assets_created = 0
    skipped = 0
    for record in parsed.get("findings", []):
        # Resolve the asset for THIS record only: the previous record's asset
        # must never leak into the next finding (a host-less record falls back
        # to the matched-at origin, or stays unanchored).
        current_asset_id: str | None = None
        host = str(record.get("host", "")).strip()
        if not host:
            matched = str(record.get("matched_at", "")).strip()
            if matched:
                parts = urllib.parse.urlsplit(matched)
                if parts.scheme and parts.netloc:
                    host = f"{parts.scheme}://{parts.netloc}"
        if host:
            if ctx.store.find_asset(ctx.project.id, "endpoint", host) is None:
                ctx.store.upsert_asset(ctx.project.id, "endpoint", host,
                                       meta={"source": "import:nuclei"})
                assets_created += 1
            asset = ctx.store.find_asset(ctx.project.id, "endpoint", host)
            if asset is not None:
                current_asset_id = asset.id
        if findings_created >= MAX_FINDINGS_PER_IMPORT:
            skipped += 1
            continue
        template_id = str(record.get("template_id", "")).strip()
        name = str(record.get("name", "")).strip() or template_id or "nuclei match"
        body = (f"Scanner report: {name} (template {template_id}). Host: {host}. "
                f"Matched at: {record.get('matched_at', '')}. "
                f"Extract: {record.get('extract', '') or 'n/a'}. "
                f"Source: nuclei import; verify before reporting severity.")
        ctx.store.add_finding(
            ctx.project.id, truncate(name, 300), redact(body),
            severity=str(record.get("severity", "info")),
            confidence="low",  # scanner-verified, not yet verified by this engagement
            asset_ids=[current_asset_id] if current_asset_id else (),
            meta={"source": "import:nuclei", "template_id": template_id,
                  "type": record.get("type", "")})
        findings_created += 1
    return {"findings_created": findings_created, "assets_created": assets_created,
            "skipped": skipped, "total": len(parsed.get("findings", []))}


def _ingest_ffuf(ctx: ToolContext, parsed: Mapping[str, Any]) -> dict[str, Any]:
    created = 0
    seen: set[str] = set()
    for record in parsed.get("results", []):
        url = redact(str(record.get("url", "")).strip())
        if not url or url in seen:
            continue
        seen.add(url)
        if created >= MAX_ASSETS_PER_IMPORT:
            break
        if ctx.store.find_asset(ctx.project.id, "endpoint", url) is None:
            ctx.store.upsert_asset(ctx.project.id, "endpoint", url,
                                   meta={"source": "import:ffuf",
                                         "status": record.get("status", 0),
                                         "length": record.get("length", 0),
                                         "words": record.get("words", 0)})
            created += 1
    return {"assets_created": created, "total": len(parsed.get("results", [])),
            "unique": len(seen)}


# ---------------------------------------------------------------------------
# tool
# ---------------------------------------------------------------------------


def import_scan(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    source = str(kwargs.get("source") or "").strip().lower()
    if source not in _PARSERS:
        return ToolResult.failure("source must be one of nmap, nuclei, ffuf",
                                  data={"allowed": sorted(_PARSERS)})
    path = str(kwargs.get("path") or "").strip()
    text = str(kwargs.get("text") or "").strip()
    if bool(path) == bool(text):
        return ToolResult.failure("provide exactly one of path (file inside the engagement "
                                  "workdir) or text (the raw scan output)")
    if path:
        try:
            resolved = resolve_in_workdir(ctx, path, must_exist=True)
        except Exception as exc:
            return ToolResult.failure(f"cannot read '{path}': {getattr(exc, 'message', exc)}")
        try:
            # Streamed read with a hard cap: a huge scan file must not be
            # fully loaded into memory just to be sliced afterwards.
            with open(resolved, "rb") as fh:
                raw_bytes = fh.read(MAX_IMPORT_BYTES + 1)
            if len(raw_bytes) > MAX_IMPORT_BYTES:
                return ToolResult.failure(f"scan output exceeds {MAX_IMPORT_BYTES} bytes")
            text = raw_bytes.decode("utf-8", "replace")
        except OSError as exc:
            return ToolResult.failure(f"cannot read '{path}': {exc}")
    if not text:
        return ToolResult.failure("scan output is empty")
    if len(text.encode("utf-8", "replace")) > MAX_IMPORT_BYTES:
        return ToolResult.failure(f"scan output exceeds {MAX_IMPORT_BYTES} bytes")

    try:
        parsed = _PARSERS[source](text)
    except ValueError as exc:
        return ToolResult.failure(f"cannot parse {source} output: {exc}")
    except ET.ParseError as exc:
        return ToolResult.failure(f"cannot parse nmap XML: {exc}")

    if source == "nmap":
        summary = _ingest_nmap(ctx, parsed)
    elif source == "nuclei":
        summary = _ingest_nuclei(ctx, parsed)
    else:
        summary = _ingest_ffuf(ctx, parsed)

    # One summary fact so the planner sees the import in the blackboard.
    if summary.get("hosts") or summary.get("total") or summary.get("findings_created"):
        title = truncate(f"Imported {source} scan results", 120)
        body = truncate(json_dumps(summary, ensure_ascii=False), 2000)
        ctx.store.add_node(Node.new(ctx.project.id, "fact", title, body,
                                    meta={"source": f"import:{source}"}))

    audit(ctx, "import_scan", "completed", source,
          {"bytes": len(text), **{k: v for k, v in summary.items() if isinstance(v, int)}})
    data = {"source": source, "bytes": len(text), "summary": summary}
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="import_scan",
        description=(
            "Import machine-readable scan output into the blackboard: nmap (-oX XML), "
            "nuclei (-jsonl) or ffuf (-of json). Creates assets and, for nuclei, findings "
            "(confidence=low, verify before promoting). Reads a file inside the engagement "
            "workdir via path= or raw output via text=. This tool performs NO network "
            "traffic; run the scanner separately (e.g. terminal_exec) and import the result."
        ),
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string", "enum": ["nmap", "nuclei", "ffuf"]},
                "path": {"type": "string",
                         "description": "Scan output file inside the engagement workdir."},
                "text": {"type": "string", "description": "Raw scan output inline."},
            },
            "required": ["source"],
        },
        risk="medium", tags=("import", "recon", "blackboard"),
    ), import_scan)
