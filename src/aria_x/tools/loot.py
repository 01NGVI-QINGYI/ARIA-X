"""Loot pipeline (v0.5.0): evidence-driven fact + hint, never direct intents.

When a tool RESULT contains high-precision credential-like data (a key shape,
not a loose ``password=`` string), the pipeline records one fact and files one
hint so the planner can decide to follow up. Three hard rules, enforced here
and by the caller:

1. **Outputs only.** Tool arguments are never loot-scanned, and a result is
   skipped when its own INPUT already matched — a login test the model just
   performed must not be "discovered" as loot again (circular self-trigger).
2. **No values.** The fact/hint carry the pattern kind and a pointer to the
   evidence; the secret value is never copied into node text or the event log.
3. **Hint channel, not intent injection.** The planner keeps its monopoly on
   intent generation; loot hints are ranked after operator hints in the
   rendered context (see engine.context).
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from ..models import Node
from ..util import sha256_text, truncate

#: High-precision shapes only: loose "password=" / "token=" strings are far too
#: noisy for auto-facts. Detection is deliberately a strict subset of the
#: redaction patterns (over-matching is safe for redaction, not for detection).
LOOT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{12,})\b"), "api_key"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "aws_key"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,})\b"), "github_token"),
    (re.compile(r"(?:^|[^A-Za-z0-9])(Bearer\s+[A-Za-z0-9._~+/=-]{16,})"), "bearer_token"),
    (re.compile(r"(-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----)"), "private_key"),
)

#: Only observation tools whose RESULT text can legitimately carry evidence.
LOOTABLE_TOOLS: frozenset[str] = frozenset({
    "http_request", "file_read", "terminal_exec", "session_read", "web_probe",
})

_MAX_LOOT_HINTS = 16  # total per project; stops pathological flood


def loot_kinds(text: str) -> list[str]:
    """Return the distinct loot kinds present in *text* (high precision)."""
    found: list[str] = []
    for pattern, kind in LOOT_PATTERNS:
        if pattern.search(text or ""):
            found.append(kind)
    return found


def loot_scan(ctx: Any, tool_name: str, args: dict[str, Any], result: Any) -> None:
    """Post-success hook called by ToolRegistry.execute. Best-effort, silent."""
    try:
        _loot_scan_inner(ctx, tool_name, args, result)
    except Exception:
        pass  # the loot pipeline must never break a tool call


def _loot_scan_inner(ctx: Any, tool_name: str, args: dict[str, Any], result: Any) -> None:
    from ..util import json_dumps
    if not bool(getattr(ctx.config.safety, "loot_hints", False)):
        return
    if tool_name not in LOOTABLE_TOOLS or not getattr(result, "ok", False):
        return
    text = str(getattr(result, "text", "") or "")
    if not text:
        return
    # Self-trigger guard: if the tool's own INPUT carried credential-like data,
    # the model is actively testing that credential — its echoed result is not
    # a fresh discovery.
    try:
        args_text = json_dumps(args or {}, ensure_ascii=False)
    except Exception:
        args_text = ""
    if loot_kinds(args_text):
        return

    kinds = loot_kinds(text)
    if not kinds:
        return

    content_hash = sha256_text(text)[:16]
    existing = {str(n.meta.get("loot_hash")) for n in
                ctx.store.list_nodes(ctx.project.id, kind="fact", limit=2000)
                if str(n.meta.get("source")) == "loot"}
    hints = [n for n in
             ctx.store.list_nodes(ctx.project.id, kind="hint", limit=2000)
             if str(n.meta.get("source")) == "loot"]
    if len(hints) >= _MAX_LOOT_HINTS:
        return

    evidence = ""
    artifacts = getattr(result, "artifacts", None) or []
    if artifacts:
        evidence = str(artifacts[0])
    new_kinds = [k for k in kinds if content_hash not in existing]
    if not new_kinds:
        return  # same evidence already recorded

    title = truncate(f"Credential-like data observed via {tool_name}", 120)
    body = (f"Automated loot detection matched {', '.join(new_kinds)} pattern(s) in the "
            f"{tool_name} output (content hash {content_hash}). "
            f"{'Evidence file: ' + evidence if evidence else 'Value retained only in the tool result; not copied here.'} "
            f"Source: loot pipeline. Decide whether to verify relevance in scope.")
    ctx.store.add_node(Node.new(ctx.project.id, "fact", title, body, status="open",
                                meta={"source": "loot", "loot_kind": ",".join(new_kinds),
                                      "loot_hash": content_hash, "loot_tool": tool_name}))
    hint = Node.new(
        ctx.project.id, "hint",
        truncate(f"Verify the {', '.join(new_kinds)} match found via {tool_name}", 120),
        (f"An automated loot hint: {tool_name} returned data matching high-precision "
         f"credential patterns ({', '.join(new_kinds)}). If it is relevant, plan an "
         f"in-scope verification; ignore it otherwise."),
        status="open", meta={"source": "loot", "loot_hash": content_hash})
    ctx.store.add_node(hint)
