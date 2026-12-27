"""HTTP evidence replay tool (v0.9.0).

Replays a previously captured http_request evidence file, comparing the new
response with the original. Handles [REDACTED] credentials by stripping them
and optionally hooking into an active named session's CookieJar.

This closes the loop: capture → replay → compare = verify if a vulnerability
is still reproducible (retargeting) or if the target behavior changed.
"""

from __future__ import annotations

import json
import urllib.request
import urllib.error
from typing import Any

from ..util import truncate, json_dumps
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit, resolve_in_workdir
from pathlib import Path

#: Header names that are stripped when [REDACTED] is found (never replayed).
_REDACTED_MARK = "[REDACTED]"


def _load_evidence(path: str) -> dict[str, Any]:
    """Load and parse an evidence JSON file."""
    with open(path, "rb") as fh:
        raw = fh.read(500_001)
    if len(raw) > 500_000:
        raise ValueError("evidence file exceeds 500000 bytes")
    data = json.loads(raw.decode("utf-8", "replace"))
    return data if isinstance(data, dict) else {}


def http_replay(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Replay a captured HTTP request from an evidence file and compare responses.

    Delegates the actual HTTP call to net._http_request, inheriting the full
    security stack: scope-checked redirects, DNS pinning, proxy isolation,
    session CookieJar, and [REDACTED] credential stripping.
    """
    evidence_path = str(kwargs.get("evidence") or "").strip()
    if not evidence_path:
        return ToolResult.failure("evidence path is required")

    # Optional: hook into an active session for cookies
    session_name = str(kwargs.get("session") or "").strip()

    # Optional: override headers
    header_overrides = kwargs.get("headers") or {}

    # Load the evidence
    try:
        resolved = resolve_in_workdir(ctx, evidence_path, must_exist=True)
        ev = _load_evidence(str(resolved))
    except Exception as exc:
        return ToolResult.failure(f"cannot load evidence: {exc}")

    # Extract the original request/response from the evidence structure
    inner = ev.get("data") if isinstance(ev.get("data"), dict) else ev
    orig_req = inner.get("request") if isinstance(inner.get("request"), dict) else {}
    orig_resp = inner.get("response") if isinstance(inner.get("response"), dict) else {}

    url = str(orig_req.get("url") or "").strip()
    method = str(orig_req.get("method") or "GET").upper()
    orig_headers = dict(orig_req.get("headers") or {})
    orig_status = int(orig_resp.get("status") or 0)
    orig_body_excerpt = str(orig_resp.get("body_excerpt") or "")

    if not url:
        return ToolResult.failure("evidence file has no URL — cannot replay")

    # Build replay headers: strip REDACTED and stale headers
    from .net import _clean_headers
    replay_headers: dict[str, str] = {}
    _SKIP_HEADERS = {"host", "content-length", "connection"}
    for key, value in orig_headers.items():
        low = key.lower()
        if low in _SKIP_HEADERS:
            continue  # never replay stale Host/Content-Length
        if _REDACTED_MARK in str(value) or "***" in str(value):
            continue  # never replay redacted credentials
        replay_headers[key] = str(value)
    # Apply user overrides (through _clean_headers for CRLF safety)
    if header_overrides:
        cleaned = _clean_headers({str(k): str(v) for k, v in header_overrides.items()})
        replay_headers.update(cleaned)

    # v0.9.0 fix: never replay bodies containing redacted credentials
    raw_body = str(orig_req.get("body_excerpt") or "").strip()
    if raw_body and (_REDACTED_MARK in raw_body or "***" in raw_body):
        raw_body = ""  # body contains redacted secrets — don't replay

    # Delegate to net._http_request — inherits ALL security layers:
    # scope-checked redirects, DNS pinning, proxy isolation, session CookieJar
    from .net import _http_request
    result = _http_request(
        ctx, method=method, url=url, headers=replay_headers,
        body=raw_body or None,
        timeout=10.0, max_bytes=8192,
        session=session_name, save_evidence=False)

    if not result.ok:
        return ToolResult.failure(f"replay request failed: {result.error}")

    new_status = int(result.data.get("status") or 0)
    new_body = str(result.data.get("body_excerpt") or "")

    # Compare original vs new
    status_match = orig_status == new_status

    # Body comparison (JSON-aware skeleton)
    def _skeleton(text: str) -> str:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return "{" + ",".join(sorted(parsed.keys())) + "}"
            return type(parsed).__name__
        except (json.JSONDecodeError, TypeError):
            return f"raw:{len(text)}"

    orig_skeleton = _skeleton(orig_body_excerpt)
    new_skeleton = _skeleton(new_body)
    body_match = orig_skeleton == new_skeleton

    verdict = "identical" if (status_match and body_match) else (
        "status_changed" if not status_match else "body_changed"
    )

    data_result = {
        "url": url,
        "method": method,
        "original_status": orig_status,
        "new_status": new_status,
        "status_match": status_match,
        "body_match": body_match,
        "original_skeleton": orig_skeleton,
        "new_skeleton": new_skeleton,
        "verdict": verdict,
    }

    # Write a fact recording the replay result
    from ..models import Node
    fact = Node.new(
        ctx.project.id, "fact",
        truncate(f"Replay {verdict}: {method} {url}", 120),
        truncate(
            f"Replayed evidence {evidence_path}. "
            f"Original status: {orig_status}, new status: {new_status}. "
            f"Body match: {body_match}. Verdict: {verdict}.", 1000),
        status="done",
        meta={"source": "http_replay", "verdict": verdict})
    ctx.store.add_node(fact)

    audit(ctx, "http_replay", "completed", url,
          {"verdict": verdict, "orig_status": orig_status, "new_status": new_status})

    return ToolResult.success(data_result, text=json_dumps(data_result, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="http_replay",
        description=(
            "Replay a captured HTTP request from an evidence file and compare "
            "the response with the original. Delegates to net._http_request for "
            "full security (scope-checked redirects, DNS pinning, proxy isolation, "
            "session CookieJar). [REDACTED] credentials are stripped and never "
            "replayed. Verdicts: identical, status_changed, body_changed."
        ),
        parameters={
            "type": "object",
            "properties": {
                "evidence": {"type": "string",
                              "description": "Path to the evidence file to replay."},
                "session": {"type": "string",
                             "description": "Optional: named session for fresh cookies."},
                "headers": {"type": "object",
                              "description": "Optional: header overrides."},
            },
            "required": ["evidence"],
        },
        risk="medium", tags=("network", "replay", "retest", "evidence"),
    ), http_replay)
