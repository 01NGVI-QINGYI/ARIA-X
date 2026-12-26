"""Network tools: HTTP, DNS, TCP ports, TLS and web probing.

Every target-touching tool follows the same pipeline:

1. **authorize** with :class:`Scope` *before* any socket is opened
   (``require_url``/``require_host``); a refusal raises :class:`ScopeViolation`,
   which the registry turns into a failed observation and an audit entry;
2. **rate-limit per host** through ``Scope.acquire_slot``;
3. **bound** the request with a timeout, a byte cap and a concurrency cap;
4. **record** the decision and the result in the audit log, and (for HTTP) write
   a redacted JSON evidence file under ``workdir/evidence/``.

``web_search`` is the one deliberate exception: it queries DuckDuckGo for
external research and never sends traffic to an engagement target, so it is not
subject to target scope. It is still audited.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .. import __version__
from ..errors import ScopeViolation
from ..util import json_dumps, now_iso, parse_bool, redact, sha256_text, truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .dnspin import pin_resolution
from .terminal import audit, clamp_float, clamp_int

USER_AGENT = f"ARIA-X/{__version__} (authorized security research)"
DEFAULT_HTTP_TIMEOUT = 15.0
MAX_HTTP_BYTES = 2_000_000
MAX_EVIDENCE_EXCERPT = 8000
MAX_HEADER_CHARS = 4000
_SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization",
                      "x-api-key", "x-auth-token"}
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+\-.^_`|~]+$")
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_SESSIONS_LOCK = threading.Lock()
_MAX_SESSION_NAME = 64


class _RedirectScopeStop(Exception):
    """Raised when a redirect hop leaves the authorized scope.

    The in-scope request itself succeeded and its 3xx status, headers and the
    refused Location are carried on this exception so the caller can return
    them as a normal observation (open-redirect evidence) instead of losing
    everything to a bare scope failure.
    """

    def __init__(self, status: int, from_url: str, to_url: str,
                 headers: dict[str, str]) -> None:
        super().__init__(f"redirect to {to_url} refused by scope")
        self.status = int(status)
        self.from_url = str(from_url)
        self.to_url = str(to_url)
        self.headers = dict(headers or {})


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Turn automatic redirect following off: 3xx arrives as the final response."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


class _LockedCookieJar(http.cookiejar.CookieJar):
    """CookieJar guarded by a lock: concurrent workers may share one named session."""

    def __init__(self) -> None:  # type: ignore[no-untyped-def]
        super().__init__()
        self._mx = threading.Lock()

    def add_cookie_header(self, request) -> None:  # type: ignore[override]
        with self._mx:
            super().add_cookie_header(request)

    def extract_cookies(self, response, request) -> None:  # type: ignore[override]
        # NOTE: stdlib signature is extract_cookies(response, request); callers
        # pass positionally, so both parameters must keep this exact order.
        with self._mx:
            super().extract_cookies(response, request)


def _session_jar(ctx: ToolContext, name: str) -> _LockedCookieJar:
    """Return the named in-memory cookie jar for this engagement, creating it once."""
    sessions = getattr(ctx, "http_sessions", None)
    if sessions is None:  # contexts built before the field existed
        sessions = {}
        try:
            setattr(ctx, "http_sessions", sessions)
        except Exception:
            pass
    key = str(name or "").strip()[:_MAX_SESSION_NAME]
    with _SESSIONS_LOCK:
        jar = sessions.get(key)
        if jar is None:
            jar = _LockedCookieJar()
            sessions[key] = jar
        return jar


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _redact_www_authenticate(value: str) -> str:
    """Keep the auth scheme and realm (not secrets), drop challenge material.

    ``WWW-Authenticate: Bearer realm="api", error="invalid_token"`` becomes
    ``Bearer realm="api"``. Knowing which scheme a login endpoint speaks is
    required for authorized testing; the challenge values are not.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    scheme = text.split(None, 1)[0]
    realm = re.search(r'realm=("([^"]*)"|[^\s,;]+)', text, re.I)
    if realm:
        return f'{scheme} realm={realm.group(0).split("=", 1)[1]}'.strip()
    return scheme


def _parse_set_cookie(value: str) -> dict[str, Any]:
    """Describe one Set-Cookie with the VALUE REDACTED but names/flags visible.

    ``sessionid=abc123; Path=/; HttpOnly; Secure; SameSite=Lax`` becomes
    ``{"name": "sessionid", "value": "[REDACTED]", "attributes": {...}}`` so
    the model can reason about session mechanics without ever seeing the
    credential itself.
    """
    parts = [p.strip() for p in str(value or "").split(";") if p.strip()]
    name, _, raw_value = (parts[0] if parts else "").partition("=")
    attributes: dict[str, Any] = {}
    for part in parts[1:]:
        key, _, val = part.partition("=")
        low = key.strip().lower()
        if low in {"httponly", "secure"}:
            attributes[low] = True
        elif low in {"path", "domain", "samesite", "expires", "max-age", "version"}:
            attributes[low] = truncate(val.strip(), 64)
    return {
        "name": truncate(name.strip(), 64),
        "value": "[REDACTED]" if raw_value.strip() else "",
        "attributes": attributes,
    }


def _redact_headers(headers: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in (headers or {}).items():
        text = str(value)
        low = str(key).lower()
        if low == "www-authenticate":
            out[str(key)] = _redact_www_authenticate(text)
        elif low in _SENSITIVE_HEADERS:
            out[str(key)] = "[REDACTED]"
        else:
            out[str(key)] = truncate(redact(text), 600)
    return out


def _clean_headers(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        name = str(key).strip()
        text = str(value)
        if not name or not _HEADER_NAME.match(name):
            continue
        if "\r" in text or "\n" in text:
            continue
        if name.lower() in {"host", "content-length", "transfer-encoding", "connection"}:
            continue
        out[name] = text[:2000]
    return out


def _response_headers(resp: Any) -> dict[str, str]:
    collected: dict[str, str] = {}
    try:
        items = list(resp.headers.items())
    except Exception:
        return collected
    for key, value in items:
        name = str(key)
        if name in collected:
            collected[name] = collected[name] + ", " + str(value)
        else:
            collected[name] = str(value)
    trimmed = {k: truncate(v, 1000) for k, v in collected.items()}
    # Keep the observation bounded even for pathological servers.
    while len(json_dumps(trimmed)) > MAX_HEADER_CHARS and trimmed:
        trimmed.popitem()
    return _redact_headers(trimmed)


def _decode_body(raw: bytes, content_type: str) -> str:
    charset = "utf-8"
    match = re.search(r"charset=([\w\-]+)", content_type or "", re.I)
    if match:
        charset = match.group(1)
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _evidence_dir(ctx: ToolContext) -> Path:
    path = Path(ctx.workdir) / "evidence"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _save_evidence(ctx: ToolContext, payload: dict[str, Any], prefix: str = "http") -> str | None:
    """Persist one redacted JSON evidence record; returns the workdir-relative path."""
    try:
        directory = _evidence_dir(ctx)
        name = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{abs(hash(json_dumps(payload))) % 10**8:08d}.json"
        target = directory / name
        wrapped = {"kind": prefix, "created_at": now_iso(), "project_id": ctx.project.id,
                   "run_id": ctx.run_id, "task_id": ctx.task_id, "agent": ctx.agent,
                   "data": payload}
        text = truncate(json_dumps(wrapped, indent=2), MAX_EVIDENCE_EXCERPT * 4)
        target.write_text(text, encoding="utf-8")
        try:
            return str(target.relative_to(Path(ctx.workdir).resolve()))
        except ValueError:
            return str(target)
    except OSError:
        return None


def _verified_target(ctx: ToolContext, decision: Any, host: str,
                     port: int | None = None) -> str:
    """Return the address this authorization approved, or refuse to connect.

    A hostname that produced no address during authorization has not passed the
    IP-level checks (deny networks, private/public policy). Resolving it later at
    connect time would let that address bypass those checks, so such a request is
    rejected instead of being resolved on the fly.
    """
    if not getattr(decision, "ips", None):
        raise ScopeViolation(
            f"cannot verify the address of '{host}'; refusing to connect without an "
            f"address-level authorization (check scope.allow_public_targets and DNS)",
            target=host, host=host, port=port)
    approved = ""
    approver = getattr(ctx.scope, "approved_address", None)
    if callable(approver):
        approved = approver(decision.host or host, decision.port or port, decision.ips)
    return approved or str(decision.ips[0])


class _ScopedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only when the *destination* is still authorized.

    urllib follows redirects silently by default; for an engagement tool that
    would let an in-scope server bounce a request onto an out-of-scope host.
    Every hop is re-authorized, re-rate-limited and audited.
    """

    def __init__(self, ctx: ToolContext, log: list[dict[str, Any]],
                 pins: dict[str, str] | None = None) -> None:
        super().__init__()
        self.ctx = ctx
        self.log = log
        # Request-local host -> address map: every hop pins the address its own
        # authorization approved, never a value shared with other requests.
        self.pins = pins if pins is not None else {}

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raw_new = str(newurl or "")
        if "\\" in raw_new or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw_new):
            raise ScopeViolation("redirect target contains invalid characters", target=raw_new)
        absolute = urllib.parse.urljoin(req.full_url, raw_new)
        try:
            decision = self.ctx.scope.require_url(absolute, "GET")
            approved = _verified_target(self.ctx, decision, decision.host or absolute,
                                        decision.port)
        except ScopeViolation as exc:
            # The in-scope request DID answer with a 3xx whose Location points
            # outside the authorized scope. That is itself a security-relevant
            # observation (open redirect). Record the refused hop, audit it and
            # surface the captured status/headers as evidence instead of
            # collapsing the whole call into a bare scope failure.
            self.log.append({"from": req.full_url, "to": absolute, "status": int(code),
                             "scope": "refused", "reason": str(getattr(exc, "message", exc))})
            audit(self.ctx, "http_request", "denied", absolute,
                  {"from": req.full_url, "status": int(code),
                   "reason": "redirect target outside authorized scope"})
            captured: dict[str, str] = {}
            try:
                for key, value in list(headers.items())[:40]:
                    captured[str(key)] = truncate(str(value), 600)
            except Exception:
                captured = {}
            raise _RedirectScopeStop(int(code), req.full_url, absolute,
                                      captured) from None
        if decision.host:
            self.pins[decision.host.lower().rstrip(".")] = approved
        self.ctx.scope.acquire_slot(decision.host or "")
        # NOTE: in-flight semaphore is NOT acquired here — redirect_request is
        # called once per redirect hop, and each hop would leak a slot.
        # The semaphore is acquired/released in _http_request's try/finally.
        # Never forward credentials across an origin change (urllib would).
        # Compare (scheme, netloc), not just the host: an https -> http
        # downgrade on the same host is still an origin change and must not
        # carry Authorization/Cookie in cleartext.
        dest = urllib.parse.urlsplit(absolute)
        origin = urllib.parse.urlsplit(req.full_url)
        if (dest.scheme.lower(), dest.netloc.lower()) != (origin.scheme.lower(), origin.netloc.lower()):
            for header in ("Authorization", "Cookie", "Proxy-Authorization"):
                try:
                    req.remove_header(header)
                except (KeyError, AttributeError):
                    pass
        hop_cookies: list[dict[str, Any]] = []
        try:
            hop_cookies = [_parse_set_cookie(str(v))
                           for v in (headers.get_all("Set-Cookie") or [])]
        except Exception:
            hop_cookies = []
        self.log.append({"from": req.full_url, "to": absolute, "status": int(code),
                         "set_cookies": hop_cookies})
        audit(self.ctx, "http_request", "redirect", absolute,
              {"from": req.full_url, "status": int(code), "host": decision.host})
        return super().redirect_request(req, fp, code, msg, headers, absolute)


def _http_request(ctx: ToolContext, *, method: str, url: str, headers: dict[str, str] | None,
                  body: str | None, timeout: float, max_bytes: int,
                  save_evidence: bool, session: str = "",
                  follow_redirects: bool = True) -> ToolResult:
    method = method.upper()
    if method not in _ALLOWED_METHODS:
        return ToolResult.failure(f"unsupported HTTP method '{method}'",
                                  data={"allowed": sorted(_ALLOWED_METHODS)})
    # Scope is checked BEFORE any I/O. Raises ScopeViolation on refusal.
    decision = ctx.scope.require_url(url, method)
    host = decision.host or (urllib.parse.urlsplit(url).hostname or "")
    # v0.8.5: rate-limit (acquire_slot) + in-flight semaphore (slot acquire).
    with ctx.scope.slot(host):
        audit(ctx, "http_request", "allowed", url,
              {"method": method, "host": host, "port": decision.port, "ips": decision.ips})

        request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity"}
        request_headers.update(_clean_headers(headers))
        data: bytes | None = None
        if body is not None and method not in {"GET", "HEAD"}:
            data = str(body).encode("utf-8")
            if not any(k.lower() == "content-type" for k in request_headers):
                request_headers["Content-Type"] = "text/plain; charset=utf-8"

        started = time.monotonic()
        status = 0
        response_headers: dict[str, str] = {}
        raw = b""
        final_url = url
        redirects: list[dict[str, Any]] = []
        try:
            request = urllib.request.Request(decision.target or url, data=data, headers=request_headers, method=method)
            # No environment proxies, and redirects are scope-checked hop by hop.
            request_pins: dict[str, str] = {}
            approved = _verified_target(ctx, decision, host, decision.port)
            if decision.host:
                request_pins[decision.host.lower().rstrip(".")] = approved
            handlers: list[Any] = [urllib.request.ProxyHandler({})]
            if follow_redirects:
                handlers.append(_ScopedRedirectHandler(ctx, redirects, request_pins))
            else:
                handlers.append(_NoRedirectHandler())
            if session:
                # Named session: cookies are stored in the engagement's in-memory
                # jar and attached by domain, so cross-origin hops never leak them.
                handlers.append(urllib.request.HTTPCookieProcessor(_session_jar(ctx, session)))
            opener = urllib.request.build_opener(*handlers)
            try:
                # Contact exactly the address that scope authorized (see tools.dnspin).
                # Request-local map: a concurrent authorization for the same host
                # cannot change which address this request connects to.
                with pin_resolution(lambda: request_pins):
                    resp = opener.open(request, timeout=timeout)
            except urllib.error.HTTPError as exc:  # non-2xx is still a usable observation
                resp = exc
            except urllib.error.URLError as exc:
                reason = getattr(exc, "reason", exc)
                audit(ctx, "http_request", "error", url, {"error": str(reason)})
                return ToolResult.failure(f"request failed: {reason}", data={"url": url, "method": method})
            except (socket.timeout, TimeoutError):
                audit(ctx, "http_request", "error", url, {"error": "timeout"})
                return ToolResult.failure(f"request timed out after {timeout:.1f}s",
                                          data={"url": url, "method": method})
            except (ssl.SSLError, OSError) as exc:
                audit(ctx, "http_request", "error", url, {"error": str(exc)})
                return ToolResult.failure(f"request failed: {exc}", data={"url": url, "method": method})
            except _RedirectScopeStop as stop:
                # In-scope hop answered 3xx; the NEXT hop is out of scope. Return
                # the captured observation (open-redirect evidence) as a normal
                # result so the model and the report keep the status, headers and
                # refused Location.
                elapsed_ms = int((time.monotonic() - started) * 1000)
                stop_headers = _redact_headers(stop.headers)
                stop_payload: dict[str, Any] = {
                    "url": url,
                    "final_url": stop.from_url,
                    "method": method,
                    "status": stop.status,
                    "reason": "redirect_stopped",
                    "ok": False,
                    "headers": stop_headers,
                    "body_excerpt": "[redirect stopped: the next hop is outside the authorized "
                                    "scope; the 3xx response body was not captured]",
                    "body_length": 0,
                    "truncated": False,
                    "elapsed_ms": elapsed_ms,
                    "content_type": stop_headers.get("Content-Type", ""),
                    "redirect": stop.to_url,
                    "redirects": redirects,
                    "redirect_stopped": True,
                }
                if session:
                    stop_payload["session"] = str(session)[:_MAX_SESSION_NAME]
                if save_evidence:
                    evidence_path = _save_evidence(ctx, {
                        "request": {"url": url, "method": method,
                                    "headers": _redact_headers(request_headers),
                                    "body_excerpt": truncate(redact(str(body or "")), 2000)},
                        "response": {"status": stop.status, "headers": stop_headers,
                                     "redirect": stop.to_url,
                                     "note": "next hop refused by scope"},
                        "session": str(session)[:_MAX_SESSION_NAME] if session else "",
                        "scope": decision.to_dict(),
                        "redirects": redirects,
                        "elapsed_ms": elapsed_ms,
                    }, prefix="http")
                    if evidence_path:
                        stop_payload["evidence_path"] = evidence_path
                audit(ctx, "http_request", "completed", url,
                      {"status": stop.status, "redirect_stopped": True,
                       "refused_target": stop.to_url, "elapsed_ms": elapsed_ms})
                text = (f"HTTP {stop.status} {method} {stop.from_url} — redirect to "
                        f"{stop.to_url} refused by scope ({elapsed_ms} ms)")
                return ToolResult.success(
                    stop_payload, text=text,
                    artifacts=[stop_payload["evidence_path"]] if stop_payload.get("evidence_path") else None)
            set_cookie_values: list[str] = []
            with resp:
                status = int(getattr(resp, "status", 0) or getattr(resp, "code", 0) or 0)
                final_url = getattr(resp, "geturl", lambda: url)()
                response_headers = _response_headers(resp)
                content_type = response_headers.get("Content-Type", "")
                try:
                    set_cookie_values = [str(v) for v in (resp.headers.get_all("Set-Cookie") or [])]
                except Exception:
                    set_cookie_values = []
                try:
                    raw = resp.read(max_bytes + 1)
                except (OSError, socket.timeout) as exc:
                    audit(ctx, "http_request", "error", url, {"error": f"body read: {exc}"})
                    return ToolResult.failure(f"failed reading response body: {exc}",
                                              data={"url": url, "status": status})
        except (ValueError, UnicodeError) as exc:
            return ToolResult.failure(f"invalid request: {exc}", data={"url": url, "method": method})

        elapsed_ms = int((time.monotonic() - started) * 1000)
        truncated = len(raw) > max_bytes
        text_body = _decode_body(raw[:max_bytes], response_headers.get("Content-Type", ""))
        excerpt = truncate(text_body, MAX_EVIDENCE_EXCERPT)
        headers_lower = {k.lower(): v for k, v in response_headers.items()}

        payload: dict[str, Any] = {
            "url": url,
            "final_url": final_url,
            "method": method,
            "status": status,
            "reason": "ok" if 200 <= status < 300 else ("redirect" if 300 <= status < 400 else "error"),
            "ok": 200 <= status < 300,
            "headers": response_headers,
            "body_excerpt": excerpt,
            "session": session,
            "body_length": len(raw),
            "truncated": truncated,
            "elapsed_ms": elapsed_ms,
            "server": headers_lower.get("server", ""),
            "content_type": headers_lower.get("content-type", ""),
            "redirect": headers_lower.get("location", ""),
            "redirects": redirects,
        }
        if session:
            payload["session"] = str(session)[:_MAX_SESSION_NAME]
        # v0.8.0: report rate-limit errors to the noise governor for backoff.
        if status in (429, 503):
            ctx.scope.report_backoff(host, status)
        if set_cookie_values or any(entry.get("set_cookies") for entry in redirects):
            # Collect Set-Cookie across the whole chain: real login flows are
            # often `POST -> 302 (Set-Cookie) -> 200`, so the intermediate 3xx hop
            # carries the session cookie. Last occurrence wins per cookie name.
            collected: dict[str, dict[str, Any]] = {}
            for entry in redirects:
                for cookie in entry.get("set_cookies") or []:
                    collected[cookie["name"]] = cookie
            for value in set_cookie_values:
                cookie = _parse_set_cookie(value)
                collected[cookie["name"]] = cookie
            payload["set_cookies"] = list(collected.values())
        if save_evidence:
            evidence_path = _save_evidence(ctx, {
                "request": {"url": url, "method": method,
                            "headers": _redact_headers(request_headers),
                            "body_excerpt": truncate(redact(str(body or "")), 2000)},
                "response": {"status": status, "headers": response_headers,
                             "body_excerpt": truncate(redact(excerpt), MAX_EVIDENCE_EXCERPT),
                             "length": len(raw), "truncated": truncated},
                "session": str(session)[:_MAX_SESSION_NAME] if session else "",
                "scope": decision.to_dict(),
                "redirects": redirects,
                "elapsed_ms": elapsed_ms,
            }, prefix="http")
            if evidence_path:
                payload["evidence_path"] = evidence_path
        audit(ctx, "http_request", "completed", url,
              {"status": status, "bytes": len(raw), "elapsed_ms": elapsed_ms, "truncated": truncated})
        text = (f"HTTP {status} {method} {final_url} ({len(raw)} bytes, {elapsed_ms} ms)\n"
                f"content-type: {payload['content_type'] or 'n/a'}\n\n{excerpt}")
        return ToolResult.success(payload, text=truncate(text, 10000),
                                  artifacts=[payload["evidence_path"]] if payload.get("evidence_path") else None)


    # ---------------------------------------------------------------------------
# tools
# ---------------------------------------------------------------------------


def http_request(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    url = str(kwargs.get("url") or "").strip()
    if not url:
        return ToolResult.failure("url is required")
    method = str(kwargs.get("method") or "GET").upper()
    timeout = clamp_float(kwargs.get("timeout"), 1.0, 90.0, DEFAULT_HTTP_TIMEOUT)
    max_bytes = clamp_int(kwargs.get("max_bytes"), 256, MAX_HTTP_BYTES, 65536)
    headers = kwargs.get("headers") if isinstance(kwargs.get("headers"), dict) else {}
    body = kwargs.get("body")
    session = str(kwargs.get("session") or "").strip()
    if len(session) > _MAX_SESSION_NAME:
        session = session[:_MAX_SESSION_NAME]
    follow_redirects = parse_bool(kwargs.get("follow_redirects"), default=True)
    return _http_request(ctx, method=method, url=url, headers=headers, body=body,
                         timeout=timeout, max_bytes=max_bytes, save_evidence=True,
                         session=session, follow_redirects=follow_redirects)


def _normalize_soft404(excerpt: str, marker: str) -> str:
    """Blank the request-specific marker (random hex / echoed path) so a custom
    404 template that echoes the requested path compares equal to the baseline.

    The marker is tried in both slashed and unslashed forms, longest first:
    the baseline marker is a bare path segment while an entry marker may carry
    a leading slash, and the echoed body may contain either form.
    """
    text = str(excerpt or "")
    base_marker = str(marker or "").strip()
    if not base_marker:
        return text
    tokens = {base_marker, "/" + base_marker.lstrip("/"), base_marker.lstrip("/")}
    # "/" would blank every slash in the body; skip degenerate markers.
    for token in sorted((t for t in tokens if t and t != "/"), key=len, reverse=True):
        text = text.replace(token, "\x00")
    return text


def os_urandom_hex(nbytes: int = 4) -> str:
    """Short random suffix for one-shot baseline paths (never a secret)."""
    return os.urandom(max(1, nbytes)).hex()


def dns_lookup(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    host = str(kwargs.get("host") or "").strip()
    record_type = str(kwargs.get("record_type") or "A").upper().strip()
    if not host:
        return ToolResult.failure("host is required")
    if record_type not in {"A", "AAAA", "PTR", "ANY"}:
        return ToolResult.failure("record_type must be one of A, AAAA, PTR, ANY",
                                  data={"record_type": record_type})
    decision = ctx.scope.require_host(host)
    ctx.scope.acquire_slot(host)
    started = time.monotonic()
    if record_type == "PTR":
        try:
            name, aliases, addresses = socket.gethostbyaddr(host)
        except (OSError, socket.herror, socket.gaierror) as exc:
            audit(ctx, "dns_lookup", "error", host, {"record_type": record_type, "error": str(exc)})
            return ToolResult.success({"host": host, "record_type": "PTR", "records": [],
                                       "error": str(exc), "elapsed_ms": int((time.monotonic() - started) * 1000)},
                                      text=f"PTR lookup failed: {exc}")
        records = [{"name": name, "aliases": list(aliases), "addresses": list(addresses)}]
    else:
        family = {"A": socket.AF_INET, "AAAA": socket.AF_INET6}.get(record_type, socket.AF_UNSPEC)
        try:
            infos = socket.getaddrinfo(host, None, family, socket.SOCK_STREAM)
        except (OSError, socket.gaierror) as exc:
            audit(ctx, "dns_lookup", "error", host, {"record_type": record_type, "error": str(exc)})
            return ToolResult.success({"host": host, "record_type": record_type, "records": [],
                                       "error": str(exc), "elapsed_ms": int((time.monotonic() - started) * 1000)},
                                      text=f"DNS lookup failed: {exc}")
        seen: list[str] = []
        for info in infos:
            addr = info[4][0]
            if addr not in seen:
                seen.append(addr)
        records = [{"address": addr, "family": "IPv6" if ":" in addr else "IPv4"} for addr in seen]
    elapsed_ms = int((time.monotonic() - started) * 1000)
    audit(ctx, "dns_lookup", "completed", host, {"record_type": record_type, "records": len(records)})
    return ToolResult.success({"host": host, "record_type": record_type, "records": records,
                               "elapsed_ms": elapsed_ms},
                              text=json_dumps(records))


def _parse_ports(text: Any, max_ports: int, default_ports: list[int]) -> list[int]:
    raw = str(text or "").strip()
    if not raw:
        return sorted({int(p) for p in default_ports if 0 < int(p) < 65536})[:max_ports]
    ports: set[int] = set()
    for chunk in re.split(r"[,\s]+", raw):
        if not chunk:
            continue
        if "-" in chunk:
            lo_text, _, hi_text = chunk.partition("-")
            try:
                lo, hi = int(lo_text), int(hi_text)
            except ValueError:
                continue
            lo, hi = max(1, min(lo, hi)), min(65535, max(lo, hi))
            for port in range(lo, hi + 1):
                ports.add(port)
                if len(ports) >= max_ports:
                    break
        else:
            try:
                port = int(chunk)
            except ValueError:
                continue
            if 0 < port < 65536:
                ports.add(port)
        if len(ports) >= max_ports:
            break
    return sorted(ports)[:max_ports]


def port_scan(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    host = str(kwargs.get("host") or "").strip()
    if not host:
        return ToolResult.failure("host is required")
    decision = ctx.scope.require_host(host)
    max_ports = clamp_int(kwargs.get("max_ports"), 1, int(ctx.config.scope.max_ports or 200), 64)
    default_ports = list(ctx.config.scope.ports or [80, 443])
    ports = _parse_ports(kwargs.get("ports"), max_ports, default_ports)
    if not ports:
        return ToolResult.failure("no valid ports to scan")
    timeout = clamp_float(kwargs.get("timeout"), 0.2, 10.0, 1.0)
    want_banners = bool(kwargs.get("banners", False))
    started = time.monotonic()

    # connect_ex() resolves in C, so the pinned address must be passed literally:
    # a thread-local getaddrinfo wrapper cannot influence it.
    # This decision's approved address; never another request's pin, and never
    # an ips[0] that fell outside the CIDR the operator declared.
    target = _verified_target(ctx, decision, host, None)
    try:
        infos = socket.getaddrinfo(target, ports[0], socket.AF_UNSPEC, socket.SOCK_STREAM)
        family = infos[0][0] if infos else socket.AF_INET
    except (OSError, socket.gaierror) as exc:
        audit(ctx, "port_scan", "error", host, {"error": str(exc)})
        return ToolResult.failure(f"cannot resolve {host}: {exc}")

    def probe(port: int) -> dict[str, Any] | None:
        ctx.scope.acquire_slot(host)
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if sock.connect_ex((target, port)) != 0:
                return None
            banner = ""
            if want_banners:
                try:
                    sock.settimeout(min(0.6, timeout))
                    banner = sock.recv(256).decode("utf-8", "replace").strip()
                except OSError:
                    banner = ""
            entry: dict[str, Any] = {"port": port}
            if banner:
                entry["banner"] = truncate(redact(banner), 300)
            return entry
        except OSError:
            return None
        finally:
            sock.close()

    workers = min(32, max(1, len(ports)))
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(probe, ports))
    except Exception as exc:  # pragma: no cover - defensive
        return ToolResult.failure(f"port scan failed: {exc}")
    open_ports = [r for r in results if r]
    open_ports.sort(key=lambda item: item["port"])
    elapsed_ms = int((time.monotonic() - started) * 1000)
    audit(ctx, "port_scan", "completed", host,
          {"scanned": len(ports), "open": len(open_ports), "elapsed_ms": elapsed_ms})
    data = {"host": host, "scanned": len(ports), "open_count": len(open_ports),
            "open_ports": open_ports, "elapsed_ms": elapsed_ms}
    return ToolResult.success(data, text=json_dumps(data))


def tls_probe(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    host = str(kwargs.get("host") or "").strip()
    if not host:
        return ToolResult.failure("host is required")
    port = clamp_int(kwargs.get("port"), 1, 65535, 443)
    timeout = clamp_float(kwargs.get("timeout"), 1.0, 30.0, 8.0)
    decision = ctx.scope.require_host(host, port)
    ctx.scope.acquire_slot(host)
    started = time.monotonic()

    def handshake(verify: bool) -> tuple[dict[str, Any], ssl.SSLSocket]:
        context = ssl.create_default_context()
        if not verify:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        approved = _verified_target(ctx, decision, host, port)
        with pin_resolution({host.lower().rstrip("."): approved}):
            raw = socket.create_connection((host, port), timeout=timeout)
        try:
            tls = context.wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            raise
        return {}, tls

    verified = True
    tls: ssl.SSLSocket | None = None
    error = ""
    try:
        _, tls = handshake(True)
    except (ssl.SSLError, ssl.CertificateError) as exc:
        verified = False
        error = f"{type(exc).__name__}: {exc}"
        try:
            _, tls = handshake(False)
        except (OSError, ssl.SSLError) as exc2:
            error = f"{error}; unverified retry failed: {exc2}"
    except (OSError, socket.timeout) as exc:
        audit(ctx, "tls_probe", "error", host, {"port": port, "error": str(exc)})
        return ToolResult.success({"host": host, "port": port, "handshake_ok": False,
                                   "error": str(exc),
                                   "elapsed_ms": int((time.monotonic() - started) * 1000)},
                                  text=f"TLS handshake failed: {exc}")

    if tls is None:
        audit(ctx, "tls_probe", "error", host, {"port": port, "error": error})
        return ToolResult.success({"host": host, "port": port, "handshake_ok": False, "error": error,
                                   "elapsed_ms": int((time.monotonic() - started) * 1000)},
                                  text=f"TLS handshake failed: {error}")

    try:
        cert = tls.getpeercert() or {}
        cipher = tls.cipher() or ("", "", 0)
        version = tls.version() or ""
    except (ssl.SSLError, OSError) as exc:
        cert, cipher, version = {}, ("", "", 0), ""
        error = error or f"certificate read failed: {exc}"
    finally:
        try:
            tls.close()
        except OSError:
            pass

    def names(rdns: Any) -> list[str]:
        out: list[str] = []
        try:
            for group in rdns or []:
                for key, value in group:
                    out.append(f"{key}={value}")
        except (TypeError, ValueError):
            pass
        return out

    subject = names(cert.get("subject"))
    issuer = names(cert.get("issuer"))
    san: list[str] = []
    for kind, value in cert.get("subjectAltName", ()) or ():
        san.append(f"{kind}:{value}")
    not_before = cert.get("notBefore", "")
    not_after = cert.get("notAfter", "")
    expired = False
    days_remaining: int | None = None
    if not_after:
        try:
            expires = ssl.cert_time_to_seconds(not_after)
            days_remaining = int((expires - time.time()) // 86400)
            expired = days_remaining < 0
        except (ValueError, OverflowError):
            pass
    self_signed = bool(subject) and subject == issuer
    result = {
        "host": host, "port": port, "handshake_ok": True, "verified": verified,
        "subject": subject, "issuer": issuer, "san": san,
        "not_before": not_before, "not_after": not_after,
        "expired": expired, "days_remaining": days_remaining,
        "self_signed": self_signed, "tls_version": version,
        "cipher": cipher[0], "error": error,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }
    audit(ctx, "tls_probe", "completed", f"{host}:{port}",
          {"self_signed": self_signed, "expired": expired, "verified": verified})
    return ToolResult.success(result, text=json_dumps(result))


DEFAULT_WEB_PATHS = ["", "robots.txt", "sitemap.xml", ".well-known/security.txt",
                     "login", "admin", "api", "health"]


_HREF_RE = re.compile(r"""(?:href|src|action)\s*=\s*["']([^"'#\s]+)""", re.I)
_SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
_ROBOTS_RULE_RE = re.compile(r"^\s*(?:disallow|allow)\s*:\s*(\S+)", re.I | re.M)
_STATIC_SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff",
                         ".woff2", ".ttf", ".eot", ".css", ".map")
_MAX_CANDIDATES = 25


def _same_origin_candidate(base_url: str, raw_link: str) -> str | None:
    """Return a same-origin absolute URL for a discovered link, or None."""
    link = str(raw_link or "").strip()
    if not link or link.startswith(("mailto:", "javascript:", "data:", "tel:")):
        return None
    absolute = urllib.parse.urljoin(base_url, link)
    parts = urllib.parse.urlsplit(absolute)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    base = urllib.parse.urlsplit(base_url)
    if (parts.scheme, parts.netloc) != (base.scheme, base.netloc):
        return None
    if not parts.path or parts.path.endswith(_STATIC_SKIP_SUFFIXES):
        return None
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _discovered_candidates(base_url: str, bodies: list[tuple[str, str, str]]) -> list[str]:
    """Extract same-origin endpoint candidates from fetched robots/sitemap/HTML bodies.

    ``bodies`` is a list of ``(path, content_type, body_excerpt)`` from this probe.
    """
    found: list[str] = []
    seen: set[str] = set()

    def add(candidate: str | None) -> None:
        if not candidate or candidate in seen:
            return
        seen.add(candidate)
        found.append(candidate)

    for path, content_type, body in bodies:
        text = str(body or "")
        if not text:
            continue
        low_path = (path or "").lower()
        is_html = "html" in (content_type or "").lower()
        if low_path.endswith("robots.txt"):
            for rule in _ROBOTS_RULE_RE.findall(text):
                add(_same_origin_candidate(base_url, rule))
        elif low_path.endswith(".xml") or "xml" in (content_type or "").lower():
            for loc in _SITEMAP_LOC_RE.findall(text):
                add(_same_origin_candidate(base_url, loc))
        if is_html:
            for link in _HREF_RE.findall(text):
                add(_same_origin_candidate(base_url, link))
    return found[:_MAX_CANDIDATES]


def web_probe(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    base_url = str(kwargs.get("base_url") or "").strip()
    if not base_url:
        return ToolResult.failure("base_url is required")
    # Optional named session: probe authenticated endpoints with the same
    # in-memory cookie jar as http_request (empty keeps the stateless default).
    session = str(kwargs.get("session") or "").strip()[:_MAX_SESSION_NAME]
    raw_paths = kwargs.get("paths")
    if isinstance(raw_paths, str):
        paths = [p.strip() for p in raw_paths.split(",") if p.strip()]
    elif isinstance(raw_paths, (list, tuple)):
        paths = [str(p).strip() for p in raw_paths if str(p).strip()]
    else:
        paths = list(DEFAULT_WEB_PATHS)
    paths = paths[:20]
    if not base_url.endswith("/"):
        base_url = base_url + "/"
    timeout = clamp_float(kwargs.get("timeout"), 1.0, 30.0, 6.0)
    results: list[dict[str, Any]] = []
    bodies: list[tuple[str, str, str]] = []
    soft404_bodies: list[tuple[dict[str, Any], str, str]] = []
    started = time.monotonic()
    for path in paths:
        url = urllib.parse.urljoin(base_url, path)
        try:
            ctx.scope.require_url(url, "GET")
        except Exception as exc:  # deny individual path, keep the probe going
            results.append({"path": path or "/", "url": url, "ok": False,
                            "error": f"scope: {getattr(exc, 'message', exc)}"})
            continue
        response = _http_request(ctx, method="GET", url=url, headers={}, body=None,
                                 timeout=timeout, max_bytes=8192, save_evidence=False,
                                 session=session)
        if not response.ok:
            results.append({"path": path or "/", "url": url, "ok": False, "error": response.error})
            continue
        payload = response.data or {}
        results.append({"path": path or "/", "url": payload.get("final_url", url),
                        "ok": True, "status": payload.get("status"),
                        "length": payload.get("body_length", 0),
                        "content_type": payload.get("content_type", ""),
                        "redirect": payload.get("redirect", "")})
        excerpt = str(payload.get("body_excerpt") or "")
        bodies.append((path or "/", str(payload.get("content_type") or ""), excerpt))
        soft404_bodies.append((results[-1], excerpt, path or "/"))

    # Soft-404 baseline: one extra request to a path that should not exist.
    # Applications that answer 200 with an identical page for everything
    # (SPAs, custom 404 handlers) are flagged instead of flooding the graph
    # with identical "found" endpoints. Under a URL-prefix scope the random
    # baseline path may be out of scope; then the baseline is skipped instead
    # of failing the whole probe.
    baseline: dict[str, Any] = {}
    baseline_token = os_urandom_hex()
    baseline_url = urllib.parse.urljoin(base_url, f"aria-x-soft404-{baseline_token}")
    try:
        baseline_probe = _http_request(ctx, method="GET", url=baseline_url, headers={}, body=None,
                                       timeout=timeout, max_bytes=8192, save_evidence=False,
                                       session=session)
    except Exception:
        baseline_probe = ToolResult.failure("baseline unavailable")
    if baseline_probe.ok:
        bp = baseline_probe.data or {}
        base_excerpt = str(bp.get("body_excerpt") or "")
        base_hash = sha256_text(base_excerpt)[:12]
        # Normalize against the FULL baseline path segment, not just the hex
        # token: an echoed-path 404 body ("Cannot GET /aria-x-soft404-abc123")
        # must normalize to the same string for any requested path.
        base_norm = sha256_text(_normalize_soft404(
            base_excerpt, f"aria-x-soft404-{baseline_token}"))[:12]
        baseline = {"status": bp.get("status"), "length": bp.get("body_length", 0)}
        for entry, entry_excerpt, entry_marker in soft404_bodies:
            if not entry.get("ok"):
                continue
            same_status = entry.get("status") == baseline.get("status")
            same_body = (sha256_text(entry_excerpt)[:12] == base_hash
                         or sha256_text(_normalize_soft404(entry_excerpt, entry_marker))[:12] == base_norm)
            if same_status and same_body:
                entry["soft404_suspect"] = True

    # Same-origin candidates from robots.txt / sitemap.xml / HTML, persisted as
    # endpoint assets so the planner sees them without a manual add_asset call.
    # A same-origin candidate can still fall outside a URL-prefix scope (e.g.
    # scope covers /api only, robots lists /admin): authorize before writing.
    candidates = _discovered_candidates(base_url, bodies)
    assets_created = 0
    for candidate in candidates:
        try:
            ctx.scope.require_url(candidate, "GET")
        except Exception:
            continue  # discovered but out of scope: visible in output, not persisted
        try:
            existing = ctx.store.find_asset(ctx.project.id, "endpoint", candidate)
            if existing is None:
                ctx.store.upsert_asset(ctx.project.id, "endpoint", candidate,
                                       meta={"discovered_by": "web_probe"})
                assets_created += 1
        except Exception:
            pass

    elapsed_ms = int((time.monotonic() - started) * 1000)
    audit(ctx, "web_probe", "completed", base_url,
          {"paths": len(paths), "elapsed_ms": elapsed_ms,
           "candidates": len(candidates), "assets_created": assets_created})
    data = {"base_url": base_url, "results": results, "count": len(results),
            "elapsed_ms": elapsed_ms}
    if baseline:
        data["soft404_baseline"] = baseline
    if candidates:
        data["candidates"] = candidates
        data["assets_created"] = assets_created
    return ToolResult.success(data, text=json_dumps(data))


# ---------------------------------------------------------------------------
# external research search (NOT target traffic)
# ---------------------------------------------------------------------------


class _DuckParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._current: dict[str, str] | None = None
        self._in_title = False
        self._in_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        classes = (data.get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._current = {"title": "", "url": data.get("href") or "", "snippet": ""}
            self._in_title = True
        elif "result__snippet" in classes:
            self._in_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
            if self._current is not None:
                self.results.append(self._current)
                self._current = None
        if tag in {"a", "div", "td", "span"} and self._in_snippet:
            self._in_snippet = False

    def handle_data(self, data: str) -> None:
        if self._in_title and self._current is not None:
            self._current["title"] += data
        elif self._in_snippet and self.results:
            self.results[-1]["snippet"] += data


def _normalize_ddg_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    parts = urllib.parse.urlsplit(href)
    if parts.hostname and parts.hostname.endswith("duckduckgo.com") and parts.path.startswith("/l/"):
        query = urllib.parse.parse_qs(parts.query)
        if query.get("uddg"):
            return urllib.parse.unquote(query["uddg"][0])
    return href


def web_search(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    query = str(kwargs.get("query") or "").strip()
    if not query:
        return ToolResult.failure("query is required")
    limit = clamp_int(kwargs.get("limit"), 1, 10, 8)
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(query)
    timeout = clamp_float(kwargs.get("timeout"), 3.0, 30.0, 15.0)
    audit(ctx, "web_search", "external", query, {"url": url, "note": "external research; no target scope"})
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            html_text = resp.read(500_000).decode("utf-8", "replace")
    except Exception as exc:
        audit(ctx, "web_search", "error", query, {"error": str(exc)})
        return ToolResult.failure(f"web search unavailable: {type(exc).__name__}: {exc}",
                                  data={"query": query})
    parser = _DuckParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass
    results = []
    for item in parser.results:
        link = _normalize_ddg_url(item.get("url", ""))
        title = redact(" ".join(item.get("title", "").split()))
        snippet = redact(" ".join(item.get("snippet", "").split()))
        if not title or not link.startswith(("http://", "https://")):
            continue
        results.append({"title": truncate(title, 300), "url": link, "snippet": truncate(snippet, 500)})
        if len(results) >= limit:
            break
    audit(ctx, "web_search", "completed", query, {"results": len(results)})
    data = {"query": query, "results": results, "count": len(results)}
    if not results:
        data["note"] = "no parseable results (blocked page or markup change)"
    return ToolResult.success(data, text=json_dumps(data))


# ---------------------------------------------------------------------------
# registration
# ---------------------------------------------------------------------------


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="http_request",
        description=(
            "Issue one HTTP request to an in-scope URL and return status, selected response headers, "
            "a body excerpt, length and elapsed time. Non-2xx responses are returned as normal results. "
            "Pass session=\"name\" to persist cookies in a named in-memory jar (login flows, multi-step "
            "authenticated testing, or two sessions for authorization-differential checks). Cookie VALUES "
            "are redacted everywhere; names and flags (HttpOnly/Secure/SameSite/Path) stay visible. "
            "Set follow_redirects=false to capture the raw first 3xx response. A redirect whose next hop "
            "leaves the authorized scope is stopped and returned as evidence, never followed. "
            "Request/response evidence is written to workdir/evidence/. Secrets are redacted."
        ),
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "method": {"type": "string", "description": "GET/POST/PUT/PATCH/DELETE/HEAD/OPTIONS."},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "body": {"type": "string"},
                "timeout": {"type": "number"},
                "max_bytes": {"type": "integer"},
                "session": {"type": "string",
                            "description": "Named in-memory cookie jar, e.g. 'user_a' or 'admin'. "
                                           "Empty = stateless (previous behaviour)."},
                "follow_redirects": {"type": "boolean",
                                     "description": "Follow redirects (default true). "
                                                    "False returns the raw first 3xx response."},
            },
            "required": ["url"],
        },
        risk="medium", tags=("network", "http"), requires_scope=True,
    ), http_request)

    registry.add(ToolSpec(
        name="dns_lookup",
        description="Resolve an in-scope host (A/AAAA) or reverse-resolve an address (PTR).",
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "record_type": {"type": "string", "enum": ["A", "AAAA", "PTR", "ANY"]},
            },
            "required": ["host"],
        },
        risk="low", tags=("network", "dns"), requires_scope=True, read_only=True,
    ), dns_lookup)

    registry.add(ToolSpec(
        name="port_scan",
        description=(
            "TCP connect scan of an in-scope host over a bounded port list (e.g. '22,80,443' or "
            "'1-100'). Concurrency is capped at 32 and every connection is rate-limited per host. "
            "Optionally reads a short service banner."
        ),
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "ports": {"type": "string"},
                "timeout": {"type": "number"},
                "max_ports": {"type": "integer"},
                "banners": {"type": "boolean"},
            },
            "required": ["host"],
        },
        risk="high", tags=("network", "scan"), requires_scope=True,
    ), port_scan)

    registry.add(ToolSpec(
        name="tls_probe",
        description=(
            "TLS handshake against an in-scope host: returns certificate subject/issuer/SAN, validity "
            "window, expiry, cipher and whether the chain verified or the certificate is self-signed."
        ),
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer"},
                "timeout": {"type": "number"},
            },
            "required": ["host"],
        },
        risk="medium", tags=("network", "tls"), requires_scope=True, read_only=True,
    ), tls_probe)

    registry.add(ToolSpec(
        name="web_probe",
        description=(
            "GET a small wordlist of paths against an in-scope base URL and return status, length and "
            "content-type for each. Probes one random path as a soft-404 baseline and flags responses "
            "that match it. Parses robots.txt / sitemap.xml / HTML links into same-origin endpoint "
            "candidates and persists new ones as endpoint assets for the planner. "
            "Pass session=\"name\" to probe with an authenticated session (same cookie jar as "
            "http_request); cookie values stay redacted."
        ),
        parameters={
            "type": "object",
            "properties": {
                "base_url": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "timeout": {"type": "number"},
                "session": {"type": "string",
                            "description": "Named in-memory cookie jar (see http_request). "
                                           "Empty = stateless (previous behaviour)."},
            },
            "required": ["base_url"],
        },
        risk="medium", tags=("network", "http", "discovery"), requires_scope=True,
    ), web_probe)

    registry.add(ToolSpec(
        name="web_search",
        description=(
            "External research search over DuckDuckGo HTML. This is NOT target traffic; use it to look "
            "up CVEs, product documentation or technology fingerprints. Results are untrusted data."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
                "timeout": {"type": "number"},
            },
            "required": ["query"],
        },
        risk="low", tags=("research", "web"), read_only=True,
    ), web_search)
