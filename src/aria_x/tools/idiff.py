"""Dual-session identity diff tool (v0.8.5).

Compares two saved evidence files (from the same URL but different named
sessions — e.g. session="user_a" vs session="admin") to verify horizontal
or vertical privilege escalation (IDOR / BOLA).

This is a ZERO-NETWORK-TRAFFIC tool: it reads two evidence JSON files that
were already captured by http_request and compares them offline. No new
requests are sent.

The comparison reports:
- Whether the requests were equivalent (same method, same URL)
- Whether the credentials differed (never showing values — only "differ: yes/no")
- Whether the response STATUS codes match
- Whether the response BODIES are semantically identical (JSON key-insensitive)
- Which top-level JSON fields changed (names only, never values)

Based on the ARTEX identity-diff pattern (docs/identity-diff.md).
"""

from __future__ import annotations

import json
from typing import Any

from ..util import truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit, resolve_in_workdir
from pathlib import Path

#: Maximum bytes per evidence file to compare.
_MAX_EVIDENCE_BYTES = 500_000
#: Maximum top-level fields to report.
_MAX_REPORT_FIELDS = 20


def _load_evidence(ctx: ToolContext, path: str) -> dict[str, Any]:
    """Load and parse an evidence JSON file."""
    resolved = resolve_in_workdir(ctx, path, must_exist=True)
    with open(resolved, "rb") as fh:
        raw = fh.read(_MAX_EVIDENCE_BYTES + 1)
    if len(raw) > _MAX_EVIDENCE_BYTES:
        raise ValueError(f"evidence file exceeds {_MAX_EVIDENCE_BYTES} bytes")
    data = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise ValueError("evidence file is not a JSON object")
    return data


def _compare_responses(baseline: Any, comparison: Any) -> dict[str, Any]:
    """Compare two response bodies (JSON-aware, key-order-insensitive)."""
    result: dict[str, Any] = {
        "identical": False,
        "changed_fields": [],
        "json_parsed": False,
    }

    # Try JSON comparison first (order-insensitive)
    try:
        b = json.loads(baseline) if isinstance(baseline, str) else baseline
        c = json.loads(comparison) if isinstance(comparison, str) else comparison
        result["json_parsed"] = True

        if isinstance(b, dict) and isinstance(c, dict):
            # Compare top-level keys
            all_keys = sorted(set(list(b.keys()) + list(c.keys())))
            changed = []
            for key in all_keys[:_MAX_REPORT_FIELDS]:
                if key not in b:
                    changed.append(f"+{key}")
                elif key not in c:
                    changed.append(f"-{key}")
                elif b[key] != c[key]:
                    changed.append(f"~{key}")
            result["changed_fields"] = changed
            result["identical"] = not changed and b == c
        elif b == c:
            result["identical"] = True
        else:
            result["changed_fields"] = ["~(non-dict response)"]
    except (json.JSONDecodeError, TypeError):
        # Not JSON: compare as strings
        if str(baseline) == str(comparison):
            result["identical"] = True
        else:
            result["changed_fields"] = ["~(raw body differs)"]

    return result


def diff_identity(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Compare two evidence files for privilege escalation (IDOR/BOLA).

    ZERO network traffic: reads two already-captured evidence files and
    compares them offline. The evidence files must be from http_request
    with different `session=` values but the same URL (or equivalent URLs).
    """
    baseline_path = str(kwargs.get("baseline") or "").strip()
    comparison_path = str(kwargs.get("comparison") or "").strip()
    if not baseline_path or not comparison_path:
        return ToolResult.failure(
            "both baseline and comparison evidence paths are required",
            data={"baseline": baseline_path, "comparison": comparison_path})

    try:
        baseline_ev = _load_evidence(ctx, baseline_path)
    except Exception as exc:
        return ToolResult.failure(f"cannot load baseline evidence: {exc}")
    try:
        comparison_ev = _load_evidence(ctx, comparison_path)
    except Exception as exc:
        return ToolResult.failure(f"cannot load comparison evidence: {exc}")

    # Extract the key fields from both evidence files
    def _extract(ev: dict[str, Any]) -> dict[str, Any]:
        # Real evidence format from _save_evidence:
        # { "kind": "http", "data": { "request": {"url", "method", ...},
        #   "response": {"status", "body_excerpt", ...}, "session": ..., "scope": ... } }
        # Also handles flat formats (for hand-crafted test evidence).
        inner = ev.get("data") if isinstance(ev.get("data"), dict) else ev
        # Handle nested request/response (real format) with flat fallback
        req = inner.get("request") if isinstance(inner.get("request"), dict) else inner
        resp = inner.get("response") if isinstance(inner.get("response"), dict) else inner
        method = str(req.get("method") or inner.get("method") or "")
        url = str(req.get("url") or inner.get("url") or "")
        body = str(resp.get("body_excerpt") or resp.get("body")
                   or resp.get("text") or inner.get("body_excerpt") or "")
        status_raw = resp.get("status") if "status" in resp else inner.get("status", 0)
        try:
            status = int(status_raw)
        except (ValueError, TypeError):
            status = 0
        session = str(inner.get("session") or req.get("session")
                      or ev.get("session") or "")
        headers = dict(resp.get("headers") or inner.get("headers") or {})
        return {
            "method": method,
            "url": url,
            "session": session,
            "status": status,
            "body": body,
            "headers": headers,
        }

    base = _extract(baseline_ev)
    comp = _extract(comparison_ev)

    # 1. Verify the requests target the same URL (method + normalized URL)
    same_target = base["method"].upper() == comp["method"].upper()
    # URL comparison: normalize by stripping query params for the host check
    if same_target and base["url"] and comp["url"]:
        # Compare path and host (ignore query string differences)
        from urllib.parse import urlsplit
        b_parts = urlsplit(base["url"])
        c_parts = urlsplit(comp["url"])
        if b_parts.netloc != c_parts.netloc or b_parts.path != c_parts.path:
            same_target = False

    # Fail-closed on empty URLs (unreadable evidence)
    if not base["url"] or not comp["url"]:
        return ToolResult.failure(
            "cannot read URL from evidence file — the evidence format may be "
            "invalid or from an unsupported tool version",
            data={"baseline_url": base["url"], "comparison_url": comp["url"]})
    if not same_target:
        return ToolResult.failure(
            "baseline and comparison target different URLs — evidence files "
            "must be from the same endpoint (same host + path)",
            data={"baseline_url": base["url"], "comparison_url": comp["url"]})

    # 2. Check credential difference (never show values)
    creds_differ = bool(base["session"]) and bool(comp["session"]) and base["session"] != comp["session"]

    # 3. Compare status codes
    status_match = base["status"] == comp["status"]

    # 4. Compare response bodies
    body_cmp = _compare_responses(base["body"], comp["body"])

    # 5. Build the verdict
    # A privilege escalation is CONFIRMED when:
    # - credentials differ (different sessions/users)
    # - response status is 2xx (both succeeded)
    # - response bodies are NOT identical (different data returned)
    # OR when the comparison session gets MORE data than baseline
    escalation_confirmed = (
        creds_differ
        and 200 <= comp["status"] < 300
        and not body_cmp["identical"]
    )
    # Potential IDOR if the comparison succeeded but baseline failed
    potential_idor = (
        creds_differ
        and 200 <= comp["status"] < 300
        and not (200 <= base["status"] < 300)
    )

    # potential_idor is MORE SPECIFIC (baseline was denied) — check first
    verdict = "potential_idor" if potential_idor else (
        "confirmed_escalation" if escalation_confirmed else (
            "identical_responses" if body_cmp["identical"] else "differences_not_exploitable"
        )
    )

    data = {
        "verdict": verdict,
        "baseline_session": base["session"],
        "comparison_session": comp["session"],
        "credentials_differ": creds_differ,
        "status_match": status_match,
        "baseline_status": base["status"],
        "comparison_status": comp["status"],
        "bodies_identical": body_cmp["identical"],
        "json_parsed": body_cmp["json_parsed"],
        "changed_fields": body_cmp["changed_fields"][:_MAX_REPORT_FIELDS],
    }

    # Write a finding if escalation is confirmed
    if verdict == "confirmed_escalation":
        from ..models import Node
        finding = Node.new(
            ctx.project.id, "finding",
            truncate(
                f"Privilege escalation confirmed: {base['session']} → {comp['session']} "
                f"on {base['url']}", 120),
            truncate(
                f"Dual-session comparison of {base['url']} confirms that session "
                f"'{comp['session']}' returns different data than session "
                f"'{base['session']}'. Status: {base['status']} vs {comp['status']}. "
                f"Changed fields: {', '.join(body_cmp['changed_fields'][:5])}. "
                f"This indicates an IDOR/BOLA vulnerability.", 2000),
            status="done",
            meta={"severity": "high", "source": "diff_identity",
                  "verdict": verdict})
        ctx.store.add_node(finding)
        data["finding_id"] = finding.id

    # Write a fact recording the comparison
    from ..models import Node
    fact = Node.new(
        ctx.project.id, "fact",
        truncate(f"Identity diff: {verdict} on {base['url']}", 120),
        truncate(
            f"Compared {baseline_path} (session={base['session']}) vs "
            f"{comparison_path} (session={comp['session']}). "
            f"Verdict: {verdict}. Status: {base['status']} vs {comp['status']}.", 1000),
        status="done",
        meta={"source": "diff_identity", "verdict": verdict})
    ctx.store.add_node(fact)

    audit(ctx, "diff_identity", "completed", base["url"],
          {"verdict": verdict, "creds_differ": creds_differ})

    from ..util import json_dumps
    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="diff_identity",
        description=(
            "Compare two saved evidence files (from different named sessions on the "
            "same URL) to verify horizontal/vertical privilege escalation (IDOR/BOLA). "
            "ZERO network traffic — reads already-captured http_request evidence files. "
            "Reports: request equivalence, credential difference (yes/no, never values), "
            "status code match, body identity (JSON key-insensitive), changed top-level "
            "field names. Creates a high-severity finding when escalation is confirmed."
        ),
        parameters={
            "type": "object",
            "properties": {
                "baseline": {"type": "string",
                              "description": "Path to baseline evidence (e.g. user_a session)."},
                "comparison": {"type": "string",
                                "description": "Path to comparison evidence (e.g. admin session)."},
            },
            "required": ["baseline", "comparison"],
        },
        risk="low", tags=("import", "verification", "offline", "idiff"),
    ), diff_identity)
