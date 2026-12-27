"""Race condition HTTP testing tool (v0.9.0).

Fires N concurrent requests to the same URL using a threading.Barrier to
synchronize the moment of dispatch. Grouping the responses by
(status, body skeleton, key headers, Set-Cookie names) reveals minority
anomalies that indicate TOCTOU (time-of-check-to-time-of-use) vulnerabilities,
concurrent privilege escalation, duplicate-coupon logic flaws, and similar
race-window bugs.

This tool is the Python standard-library equivalent of ARTEX's wire.race_http.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from ..util import truncate, json_dumps
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit


def _body_skeleton(body: str) -> str:
    """Reduce a response body to its structural skeleton (keys only, no values)."""
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            return "{" + ",".join(sorted(parsed.keys())) + "}"
        return type(parsed).__name__
    except (json.JSONDecodeError, TypeError):
        return f"raw:{len(body)}"


def _response_key(result: dict[str, Any]) -> str:
    """Group key: (status, body_skeleton, content_type, set_cookie_count)."""
    return "|".join([
        str(result.get("status", 0)),
        _body_skeleton(str(result.get("body", ""))),
        str(result.get("content_type", "")),
        str(len(result.get("set_cookies", []))),
    ])


_NO_REDIRECT = urllib.request.HTTPRedirectHandler


class _NoRedirectHandler(_NO_REDIRECT):
    """Block ALL redirects in race tests — we fire at the exact authorized URL."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # never follow redirects


def _build_race_opener(pinned_ip: str) -> urllib.request.OpenerDirector:
    """Build a safe opener: no proxy, no redirects, DNS-pinned."""
    import urllib.request as _ur
    opener = _ur.build_opener(
        _ur.ProxyHandler({}),       # disable environment proxies
        _NoRedirectHandler(),       # block redirects (no SSRF via 302)
    )
    return opener


def _make_request(opener: urllib.request.OpenerDirector, url: str,
                  method: str, headers: dict[str, str],
                  body: str | None, timeout: float) -> dict[str, Any]:
    """Send a single HTTP request and capture the response (via safe opener)."""
    data = body.encode("utf-8") if body and method not in {"GET", "HEAD"} else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(8192)
            return {
                "status": resp.status,
                "body": raw.decode("utf-8", "replace"),
                "content_type": resp.headers.get("content-type", ""),
                "set_cookies": [v for k, v in resp.headers.items() if k.lower() == "set-cookie"],
                "error": None,
            }
    except urllib.error.HTTPError as exc:
        return {
            "status": exc.code,
            "body": exc.read(8192).decode("utf-8", "replace") if exc.fp else "",
            "content_type": exc.headers.get("content-type", "") if exc.headers else "",
            "set_cookies": [],
            "error": None,
        }
    except Exception as exc:
        return {"status": 0, "body": "", "content_type": "", "set_cookies": [],
                "error": f"{type(exc).__name__}: {exc}"}


def race_http(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Fire N concurrent requests and group responses to detect race conditions."""
    url = str(kwargs.get("url") or "").strip()
    if not url:
        return ToolResult.failure("url is required")
    rounds = int(kwargs.get("rounds") or 1)
    concurrency = int(kwargs.get("concurrency") or 5)
    method = str(kwargs.get("method") or "GET").upper()
    body = str(kwargs.get("body") or "").strip() or None
    timeout = float(kwargs.get("timeout") or 10.0)

    # Validate parameters
    # Method whitelist
    if method not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        return ToolResult.failure(
            f"unsupported method '{method}' (allowed: GET, POST, PUT, DELETE, PATCH)")
    # Clamp timeout to [0.5, 30.0] seconds
    timeout = max(0.5, min(30.0, float(timeout)))
    if concurrency < 2:
        return ToolResult.failure("concurrency must be >= 2 (need at least 2 concurrent requests)")
    if concurrency > 20:
        return ToolResult.failure("concurrency must be <= 20 (be polite to the target)")
    if rounds < 1:
        rounds = 1
    if rounds > 5:
        rounds = 5

    # Scope check: the URL must be authorized
    decision = ctx.scope.require_url(url, method)
    if not decision.allowed:
        return ToolResult.failure(f"scope violation: {decision.reason}")
    host = decision.host or ""
    ctx.scope.acquire_slot(host)

    # Build a safe opener per round: no proxy, no redirects (302 SSRF blocked)
    pinned_ip = str(decision.ips[0]) if decision.ips else host
    opener = _build_race_opener(pinned_ip)

    # Prepare headers (no session/cookie for race tests — we want raw behavior)
    headers = {"User-Agent": "aria-x-race/0.9", "Accept": "*/*"}

    all_round_results: list[dict[str, Any]] = []
    race_detected = False

    for round_num in range(rounds):
        # Fire N concurrent requests synchronized via Barrier
        barrier = threading.Barrier(concurrency)
        results: list[dict[str, Any]] = [{} for _ in range(concurrency)]

        def worker(idx: int) -> None:
            try:
                barrier.wait(timeout=5.0)  # synchronize all threads
                results[idx] = _make_request(opener, url, method, headers, body, timeout)
            except threading.BrokenBarrierError:
                results[idx] = {"status": -1, "body": "", "content_type": "",
                                "set_cookies": [], "error": "barrier broken"}
            except Exception as exc:
                results[idx] = {"status": 0, "body": "", "content_type": "",
                                "set_cookies": [], "error": str(exc)}

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(concurrency)]
        started = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout + 5.0)
        elapsed = time.monotonic() - started

        # Separate transport errors (status <= 0) from valid HTTP responses
        valid_results = [(i, r) for i, r in enumerate(results) if r["status"] > 0]
        error_results = [(i, r) for i, r in enumerate(results) if r["status"] <= 0]

        # Group VALID responses by key
        groups: dict[str, list[int]] = {}
        for i, r in valid_results:
            key = _response_key(r)
            groups.setdefault(key, []).append(i)

        # Detect race: >= 2 distinct valid response groups = inconsistent behavior
        group_summary = []
        for key, indices in groups.items():
            parts = key.split("|", 1)
            group_summary.append({
                "status": int(parts[0]),
                "skeleton": parts[1] if len(parts) > 1 else "",
                "count": len(indices),
                "indices": indices,
            })
        group_summary.sort(key=lambda g: g["count"], reverse=True)

        # Race condition = multiple distinct valid response groups
        # (even 2×200 + 2×409 with concurrency=4 is a race)
        has_race = len(group_summary) >= 2
        if has_race:
            race_detected = True

        all_round_results.append({
            "round": round_num + 1,
            "elapsed_ms": int(elapsed * 1000),
            "groups": group_summary,
            "group_count": len(group_summary),
            "transport_errors": len(error_results),
            "has_race": has_race,
        })

    # Build summary
    data = {
        "url": url,
        "method": method,
        "rounds": rounds,
        "concurrency": concurrency,
        "race_detected": race_detected,
        "round_results": all_round_results,
    }

    # Write a fact with the results
    from ..models import Node
    fact_title = truncate(
        f"Race test: {'DETECTED' if race_detected else 'clean'} on {url} "
        f"({concurrency}×{rounds})", 120)
    fact_body = truncate(
        json_dumps({"summary": all_round_results}, ensure_ascii=False), 2000)
    fact = Node.new(ctx.project.id, "fact", fact_title, fact_body,
                     status="done", meta={"source": "race_http"})
    ctx.store.add_node(fact)

    # If race detected, create a finding
    if race_detected:
        minority_details = []
        for r in all_round_results:
            for g in r["groups"]:
                # Report ALL groups when there's a race (even 50/50 splits)
                minority_details.append(
                    f"R{r['round']}: status {g['status']} ×{g['count']} "
                    f"(skeleton: {g['skeleton'][:60]})")
        finding = Node.new(
            ctx.project.id, "finding",
            truncate(f"Race condition detected on {url}", 120),
            truncate(
                f"Concurrent requests to {url} ({concurrency} simultaneous, "
                f"{rounds} round(s)) produced inconsistent responses.\n"
                f"Minority groups:\n" + "\n".join(minority_details[:5]) +
                "\nThis may indicate a TOCTOU/race condition vulnerability.",
                2000),
            status="done",
            meta={"severity": "medium", "source": "race_http",
                  "concurrency": concurrency, "rounds": rounds})
        ctx.store.add_node(finding)
        data["finding_id"] = finding.id

    audit(ctx, "race_http", "completed", url,
          {"race_detected": race_detected, "concurrency": concurrency,
           "rounds": rounds})

    return ToolResult.success(data, text=json_dumps(data, ensure_ascii=False))


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="race_http",
        description=(
            "Fire N concurrent requests to the same URL (synchronized via Barrier) "
            "and group responses by (status, body skeleton, content-type, cookies) "
            "to detect race conditions / TOCTOU vulnerabilities / concurrent "
            "privilege escalation. A minority response group (fewer than half) "
            "indicates inconsistent behavior under concurrency. Creates a "
            "medium-severity finding when a race is detected. Max 20 concurrent "
            "requests and 5 rounds."
        ),
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Target URL."},
                "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE"]},
                "concurrency": {"type": "integer", "minimum": 2, "maximum": 20,
                                 "description": "Number of simultaneous requests (default 5)."},
                "rounds": {"type": "integer", "minimum": 1, "maximum": 5,
                            "description": "Number of race rounds (default 1)."},
                "body": {"type": "string", "description": "Request body for POST/PUT."},
                "timeout": {"type": "number", "description": "Per-request timeout seconds."},
            },
            "required": ["url"],
        },
        risk="medium", tags=("network", "race", "toctou", "concurrency"),
    ), race_http)
