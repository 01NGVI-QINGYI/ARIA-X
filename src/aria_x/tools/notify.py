"""Webhook notifications (v0.9.0).

Sends real-time notifications to 飞书/钉钉/企业微信/Slack/Telegram/generic
webhooks when high-severity findings are created or approval requests are
pending. Uses only urllib.request (pure standard library).

Configuration (config.toml):
    [notify]
    provider = "feishu"           # feishu | dingtalk | wecom | slack | telegram | generic
    webhook_url = "https://open.feishu.cn/open-apis/bot/v2/hook/xxx"
    # telegram also needs: chat_id = "123456"

Triggers:
    - High/critical severity findings (auto)
    - Approval requests pending human decision (auto)
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from ..util import truncate
from .base import ToolContext, ToolRegistry, ToolResult, ToolSpec
from .terminal import audit


def _feishu_payload(title: str, body: str) -> dict[str, Any]:
    """飞书/Lark webhook format."""
    return {"msg_type": "text", "content": {"text": f"[ARIA-X] {title}\n{body}"}}


def _dingtalk_payload(title: str, body: str) -> dict[str, Any]:
    """钉钉 webhook format."""
    return {"msgtype": "text", "text": {"content": f"[ARIA-X] {title}\n{body}"}}


def _wecom_payload(title: str, body: str) -> dict[str, Any]:
    """企业微信 webhook format."""
    return {"msgtype": "text", "text": {"content": f"[ARIA-X] {title}\n{body}"}}


def _slack_payload(title: str, body: str) -> dict[str, Any]:
    """Slack webhook format."""
    return {"text": f"*[ARIA-X] {title}*\n{body}"}


def _telegram_payload(title: str, body: str, chat_id: str) -> dict[str, Any]:
    """Telegram webhook format (uses sendMessage API)."""
    import html as _html
    return {"chat_id": chat_id,
            "text": f"[ARIA-X] {_html.escape(title)}\n{_html.escape(body)}",
            "parse_mode": "HTML"}


def _generic_payload(title: str, body: str) -> dict[str, Any]:
    """Generic JSON webhook."""
    return {"source": "aria-x", "title": title, "body": body,
            "timestamp": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ",
                                                       __import__("time").gmtime())}


def _validate_webhook_url(url: str) -> str | None:
    """Validate a webhook URL. Returns error message or None if OK."""
    import ipaddress
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(url)
    except Exception:
        return "invalid URL"
    # Only https in production; http only for localhost/127.0.0.1 (testing)
    if parts.scheme == "https":
        pass  # OK
    elif parts.scheme == "http":
        host = parts.hostname or ""
        if host not in ("127.0.0.1", "localhost", "::1"):
            return "http:// webhooks are only allowed for localhost (use https://)"
    else:
        return f"scheme '{parts.scheme}' not allowed (use https://)"
    # Block link-local and cloud metadata IPs
    try:
        addr = ipaddress.ip_address(parts.hostname or "")
        # Unwrap IPv4-mapped IPv6 (::ffff:169.254.x.x) before checking
        if addr.version == 6 and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if (addr.version == 4 and (addr in ipaddress.ip_network("169.254.0.0/16")
                                    or addr in ipaddress.ip_network("100.64.0.0/10"))):
            return "link-local / cloud metadata IPs not allowed"
        if addr.version == 6 and addr in ipaddress.ip_network("fe80::/10"):
            return "link-local IPv6 not allowed"
    except ValueError:
        pass  # hostname, not IP — OK
    return None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects — prevent webhook SSRF via 302."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _send_webhook(url: str, payload: dict[str, Any], timeout: float = 5.0) -> bool:
    """Send a JSON POST to a webhook. Returns True on 2xx. No redirects, no proxy."""
    # Validate URL first
    err = _validate_webhook_url(url)
    if err:
        return False
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        # No proxy, no redirects — prevent SSRF
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler())
        with opener.open(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def notify_findings(ctx: ToolContext, kwargs: dict[str, Any]) -> ToolResult:
    """Manually send a notification about current findings (or a specific one).

    When called without finding_id, summarizes all high/critical findings.
    When called with finding_id, sends the details of that specific finding.
    """
    from ..config import AriaXConfig
    config = ctx.config

    # Check notification is configured
    notify_url = str(getattr(config.safety, "notify_webhook_url", "") or "").strip()
    if not notify_url:
        return ToolResult.failure(
            "webhook not configured: set safety.notify_webhook_url in config.toml")

    provider = str(getattr(config.safety, "notify_provider", "generic") or "generic").lower()

    finding_id = str(kwargs.get("finding_id") or "").strip()
    chat_id = str(kwargs.get("chat_id") or
                  getattr(config.safety, "notify_chat_id", "") or "").strip()

    # Gather findings to report
    if finding_id:
        finding = ctx.store.get_node(finding_id)
        if finding is None or finding.kind != "finding":
            return ToolResult.failure(f"finding '{finding_id}' not found")
        if finding.project_id != ctx.project.id:
            return ToolResult.failure("finding belongs to a different project")
        title = f"Finding: {finding.title}"
        body = f"Severity: {finding.meta.get('severity', 'unknown')}\n{truncate(finding.body, 500)}"
        findings_to_notify = [finding]
    else:
        # All high/critical findings
        all_findings = ctx.store.list_nodes(ctx.project.id, kind="finding", limit=100)
        findings_to_notify = [f for f in all_findings
                               if str(f.meta.get("severity", "")).lower() in ("high", "critical")]
        if not findings_to_notify:
            return ToolResult.success(
                {"notified": 0, "message": "no high/critical findings to notify"},
                text="No high/critical findings to notify.")
        title = f"{len(findings_to_notify)} high/critical finding(s)"
        body = "\n".join(
            f"• [{f.meta.get('severity', '?')}] {f.title}" for f in findings_to_notify[:10])

    # v0.9.0 fix: redact secrets before sending to external webhook
    from ..util import redact
    body = redact(body)
    title = redact(title)

    # Build provider-specific payload
    if provider == "feishu":
        payload = _feishu_payload(title, body)
    elif provider == "dingtalk":
        payload = _dingtalk_payload(title, body)
    elif provider == "wecom":
        payload = _wecom_payload(title, body)
    elif provider == "slack":
        payload = _slack_payload(title, body)
    elif provider == "telegram":
        if not chat_id:
            return ToolResult.failure("telegram requires chat_id in [notify]")
        payload = _telegram_payload(title, body, chat_id)
    else:
        payload = _generic_payload(title, body)

    # Send
    ok = _send_webhook(notify_url, payload)
    audit(ctx, "notify_findings", "completed" if ok else "failed",
          truncate(title, 80), {"provider": provider, "ok": ok})

    data = {"provider": provider, "sent": ok, "findings": len(findings_to_notify)}
    if not ok:
        return ToolResult.failure("webhook delivery failed (check URL and network)")
    return ToolResult.success(data, text=f"Notification sent via {provider}: {title}")


def register(registry: ToolRegistry) -> None:
    registry.add(ToolSpec(
        name="notify_findings",
        description=(
            "Send a webhook notification about high/critical findings. "
            "Supports 飞书(feishu)/钉钉(dingtalk)/企业微信(wecom)/Slack/Telegram/generic. "
            "Without finding_id: summarizes all high/critical findings. "
            "With finding_id: sends that specific finding's details. "
            "Configure via safety.notify_webhook_url + safety.notify_provider in config.toml."
        ),
        parameters={
            "type": "object",
            "properties": {
                "finding_id": {"type": "string",
                                "description": "Optional: specific finding to notify."},
                "chat_id": {"type": "string",
                             "description": "Telegram chat_id (if provider=telegram)."},
            },
        },
        risk="low", tags=("notify", "webhook", "reporting"),
    ), notify_findings)
