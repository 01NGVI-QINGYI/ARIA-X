"""Blackboard context renderer.

The planner and workers never see the raw database. They see a *bounded*
digest of the graph: the goal, scope, hard counts, the highest-value facts and
findings, the asset surface, open intents, the shared todo chain, pending human
hints and a short window of cross-worker traces. Context construction is a
correctness boundary for three reasons:

1. **Cost** — a runaway graph must not blow the model window. The renderer
   enforces a hard character budget and truncates at a line boundary.
2. **Attention** — facts and findings are ordered by decision relevance
   (severity, recency, kind), not insertion accident.
3. **Determinism** — the same store produces the same string. Replay and tests
   depend on that; we never inject timestamps or random ordering.
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Mapping, Sequence

from ..models import ASSET_KINDS, SEVERITIES, SEVERITY_RANK, Node, Todo
from ..store import Store
from ..util import first_line, truncate
from ..memory.retrieval import SearchHit, search as retrieve

#: Hard ceiling for a rendered context string (characters, not tokens).
DEFAULT_CONTEXT_CHARS = 12000

_MAX_FACTS = 24
_MAX_FINDINGS = 24
_MAX_ASSETS = 10
_MAX_INTENTS = 30
_MAX_TODOS = 16
_MAX_HINTS = 8
_MAX_HITS = 8
_MAX_TRACES = 12
_MAX_BODY_CHARS = 150
_MAX_COVERAGE_ITEMS = 10


def scope_note(scope: Mapping[str, Any] | str | None) -> str:
    """One-line, human-auditable scope summary used in prompts and reports."""
    if isinstance(scope, str):
        return scope.strip()
    data = dict(scope or {})
    if not data:
        return "scope: (not configured - no target traffic is permitted)"
    authorized = bool(data.get("authorized"))
    targets = list(data.get("targets") or [])
    deny = list(data.get("deny") or [])
    shown = ", ".join(str(item) for item in targets[:12])
    if len(targets) > 12:
        shown += f", … (+{len(targets) - 12} more)"
    note = f"scope: authorized={'true' if authorized else 'false'}; targets=[{shown or '(none)'}]"
    if deny:
        note += f"; deny=[{', '.join(str(item) for item in deny[:6])}]"
    return note


def render_context(store: Store, project_id: str, *, goal: str | None = None,
                   scope: Mapping[str, Any] | str | None = None,
                   hints: Sequence[Node | str] | None = None,
                   query: str = "", max_chars: int = DEFAULT_CONTEXT_CHARS,
                   include_traces: bool = True,
                   include_retrieval: bool = True) -> str:
    """Render a bounded, deterministic blackboard digest.

    ``hints`` are passed in by the orchestrator so that *consuming* a hint is an
    explicit orchestration decision; when omitted, open hint nodes are shown
    read-only. ``query`` enables a TF-IDF "relevant memory" section for worker
    contexts; it never changes the rest of the ordering.
    """
    limit = max(512, int(max_chars or DEFAULT_CONTEXT_CHARS))
    project = None
    try:
        project = store.get_project(project_id)
    except Exception:  # a missing project must still render a usable prompt header
        project = None
    goal_text = (goal if goal is not None else (project.goal if project else "")) or ""
    goal_text = goal_text.strip()
    counts = _safe_counts(store, project_id)

    facts = _safe_nodes(store, project_id, "fact")
    findings = _safe_nodes(store, project_id, "finding")
    intents = [n for n in _safe_nodes(store, project_id, "intent") if n.status in {"open", "active"}]
    todos = _safe_todos(store, project_id)
    hint_items = list(hints) if hints is not None else [
        n for n in _safe_nodes(store, project_id, "hint") if n.status == "open"]

    parts: list[str] = ["# BLACKBOARD CONTEXT", f"goal: {goal_text or '(no goal set)'}"]
    parts.append(scope_note(scope if scope is not None else (project.scope if project else None)))
    parts.append("counts: " + _format_counts(counts))
    parts.append("")

    # -- hints (OPERATOR CHANNEL — rendered FIRST among the sections so the
    # hard-character _clip() can never drop an operator instruction; the
    # orchestrator consumes hints after the planner sees them) --------------
    def _hint_rank(item: Any) -> tuple[int, int]:
        if isinstance(item, Node):
            return (1 if str(item.meta.get("source", "")) == "loot" else 0, item.seq)
        return (0, 0)

    # v0.8.5: split hints into debrief (structured intelligence) vs regular
    def _hint_source(h: Any) -> str:
        """Safely get the source from a hint (Node or raw string)."""
        meta = getattr(h, "meta", None)
        if isinstance(meta, dict):
            return str(meta.get("source") or "")
        return ""

    debrief_hints = [h for h in hint_items if _hint_source(h) == "debrief"]
    regular_hints = [h for h in hint_items if _hint_source(h) != "debrief"]
    parts.append(f"## HINTS ({len(regular_hints)})")
    if regular_hints:
        regular_hints = sorted(regular_hints, key=_hint_rank)
    for item in regular_hints[:_MAX_HINTS]:
        if isinstance(item, Node):
            parts.append(f"- {item.id} {first_line(item.body or item.title, 300)}")
        else:
            parts.append(f"- {first_line(str(item), 300)}")
    parts.append("")

    # -- facts (tiered: all findings, then linked facts, then recent) -------
    # v0.6.0: instead of a flat cap, prioritize facts that are part of the
    # active investigation (anchored to assets or producing findings) and
    # compress the remainder into a single "older observations" summary.
    # v0.8.5: DEBRIEF — structured worker intelligence for the planner.
    if debrief_hints:
        parts.append(f"## DEBRIEF ({len(debrief_hints)})")
        parts.append("Disproved hypotheses and adjacent directions from prior workers:")
        for hint in debrief_hints[-10:]:
            title = getattr(hint, "title", None) or str(hint)
            parts.append(f"- {title}")
        parts.append("")

    parts.append(f"## FACTS ({len(facts)})")
    # Tier 1: facts anchored to assets or with downstream findings (keep all)
    anchored_fact_ids: set[str] = set()
    try:
        for row in store.list_anchors(project_id):
            anchored_fact_ids.add(str(row.get("node_id")))
    except Exception:
        pass
    tier1 = [f for f in facts if f.id in anchored_fact_ids]
    tier2 = [f for f in facts if f.id not in anchored_fact_ids]
    # Cap tier1 first, then fill remaining slots from tier2. When tier1
    # already exceeds _MAX_FACTS, tier2 gets ZERO slots (the old
    # tier2[-0:] was the full list — a slice bug).
    remaining = max(0, _MAX_FACTS - len(tier1))
    selected_facts = tier1[:_MAX_FACTS] + (tier2[-remaining:] if remaining > 0 else [])
    if not selected_facts:
        parts.append("(none)")
    compressed = len(facts) - len(selected_facts)
    for node in selected_facts:
        line = f"- {node.id} {first_line(node.title, 140)}"
        body = first_line(node.body, _MAX_BODY_CHARS)
        if body and body.lower() != node.title.lower():
            line += f" :: {body}"
        parts.append(line)
    if compressed > 0:
        parts.append(f"…[+{compressed} older fact(s) compressed — anchored/linked facts shown first]")
    parts.append("")

    # -- findings (severity, then recency) -----------------------------------
    parts.append(f"## FINDINGS ({len(findings)})")
    ordered_findings = sorted(
        findings,
        key=lambda n: (SEVERITY_RANK.get(n.severity, len(SEVERITIES)), -n.seq),
    )[:_MAX_FINDINGS]
    if not ordered_findings:
        parts.append("(none)")
    for node in ordered_findings:
        line = f"- [{node.severity}] {node.id} {first_line(node.title, 140)}"
        body = first_line(node.body, _MAX_BODY_CHARS)
        if body and body.lower() != node.title.lower():
            line += f" :: {body}"
        parts.append(line)
    parts.append("")

    # -- assets grouped by kind ---------------------------------------------
    assets = _safe_assets(store, project_id)
    parts.append(f"## ASSETS ({len(assets)})")
    if not assets:
        parts.append("(none)")
    else:
        # Coverage-aware ordering: assets WITHOUT any anchored node have never
        # been observed by a fact/finding, so they get the limited slots first.
        # v0.4.0's web_probe/import_scan can create dozens of endpoints per run;
        # the old first-10 cut hid exactly the unprobed ones behind (+N more).
        anchored = _safe_anchored_asset_ids(store, project_id)
        by_kind: dict[str, list[tuple[str, bool]]] = {}
        for asset in assets:
            by_kind.setdefault(asset.kind, []).append((asset.value, asset.id in anchored))
        has_unprobed = any(not probed for entries in by_kind.values()
                           for _, probed in entries)
        if has_unprobed:
            parts.append("(* = no recorded observation yet; prefer probing unprobed assets)")

        def _kind_line(kind: str, entries: list[tuple[str, bool]]) -> str:
            unprobed = [entry for entry in entries if not entry[1]]
            probed = [entry for entry in entries if entry[1]]
            shown = [f"{truncate(value, 80)}{'*' if not probed_flag else ''}"
                     for value, probed_flag in (unprobed + probed)[:_MAX_ASSETS]]
            hidden = len(entries) - len(shown)
            suffix = f" (+{hidden} more)" if hidden > 0 else ""
            return f"- {kind}: {', '.join(shown)}{suffix}"

        for kind in ASSET_KINDS:
            entries = by_kind.get(kind) or []
            if entries:
                parts.append(_kind_line(kind, entries))
        for kind in sorted(by_kind):
            if kind not in ASSET_KINDS:
                parts.append(_kind_line(kind, by_kind[kind]))
    parts.append("")

    # -- open intents --------------------------------------------------------
    parts.append(f"## OPEN INTENTS ({len(intents)})")
    if not intents:
        parts.append("(none)")
    ordered_intents = sorted(intents, key=lambda n: (_priority(n), n.seq))[:_MAX_INTENTS]
    for node in ordered_intents:
        marker = "active" if node.status == "active" else "open"
        parts.append(f"- [{marker}] {node.id} {first_line(node.title, 200)}")
    parts.append("")

    # -- todo chain ----------------------------------------------------------
    parts.append(f"## TODO CHAIN ({len(todos)})")
    if not todos:
        parts.append("(none)")
    for todo in todos[:_MAX_TODOS]:
        detail = first_line(todo.detail, 100)
        line = f"- #{todo.position} [{todo.status}] {first_line(todo.title, 160)} ({todo.id})"
        if detail:
            line += f" :: {detail}"
        parts.append(line)
    parts.append("")

    # -- coverage view (assets never touched by any probe) ------------------
    # One grouped audit query per render (no N+1). Shows the planner which
    # assets have zero recorded probe attempts so blind spots get intents
    # instead of repeat scans of what is already done.
    coverage = _safe_probe_coverage(store, project_id)
    covered_keys: set[str] = set()
    for target in coverage:
        covered_keys.update(_target_coverage_keys(target))
    never_probed = []
    for asset in assets:
        keys = _asset_coverage_keys(asset.value, asset.kind)
        if keys and not (keys & covered_keys):
            never_probed.append(asset.value)
    parts.append(f"## COVERAGE ({len(never_probed)} unprobed / {len(assets)} assets)")
    if never_probed:
        for value in never_probed[:_MAX_COVERAGE_ITEMS]:
            parts.append(f"- {truncate(value, 70)} — no probe on record yet")
        hidden = len(never_probed) - _MAX_COVERAGE_ITEMS
        if hidden > 0:
            parts.append(f"- (+{hidden} more unprobed)")
    else:
        parts.append("(every recorded asset has at least one probe attempt)")
    parts.append("")


    # -- relevant memory (optional) -----------------------------------------
    rendered_ids = {node.id for node in selected_facts} | {node.id for node in ordered_findings}
    if include_retrieval and query and query.strip():
        hits = _safe_retrieve(store, project_id, query)
        hits = [hit for hit in hits if hit.id not in rendered_ids]
        if hits:
            parts.append(f"## RELEVANT MEMORY ({len(hits)})")
            for hit in hits[:_MAX_HITS]:
                parts.append(f"- {hit.kind} {hit.id} {first_line(hit.title, 120)} :: "
                             f"{truncate(hit.snippet, 200)} (score {hit.score:.2f})")
            parts.append("")

    # -- recent traces -------------------------------------------------------
    if include_traces:
        traces = _safe_traces(store, project_id, _MAX_TRACES)
        parts.append(f"## RECENT TRACES ({len(traces)})")
        if not traces:
            parts.append("(none)")
        for trace in traces:
            content = first_line(trace.content, 200) if trace.content else ""
            line = f"- {trace.task_id} {trace.agent} {trace.kind}"
            if trace.tool_name:
                line += f" ({trace.tool_name})"
            if content:
                line += f": {content}"
            parts.append(line)
        parts.append("")

    parts.append("# end of context")
    text = "\n".join(parts)
    return _clip(text, limit)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut_at = max(0, limit - 96)
    chunk = text[:cut_at]
    newline = chunk.rfind("\n")
    if newline > max(0, cut_at // 2):
        chunk = chunk[:newline]
    marker = f"\n…[context truncated: {len(text)} chars total]"
    return chunk + marker


def _format_counts(counts: Mapping[str, Any]) -> str:
    nodes = dict(counts.get("nodes") or {})
    assets = dict(counts.get("assets") or {})
    node_text = ", ".join(f"{kind}={nodes.get(kind, 0)}" for kind in
                          ("goal", "intent", "fact", "finding", "hint", "note"))
    asset_total = sum(int(value or 0) for value in assets.values())
    return (f"{node_text}; assets={asset_total}; edges={counts.get('edges', 0)}; "
            f"todos={counts.get('todos', 0)}; tasks={counts.get('tasks', 0)}; "
            f"traces={counts.get('traces', 0)}")


def _priority(node: Node) -> int:
    try:
        return int(node.meta.get("priority", 50))
    except (TypeError, ValueError):
        return 50


def _safe_counts(store: Store, project_id: str) -> dict[str, Any]:
    try:
        return store.counts(project_id)
    except Exception:
        return {}


def _safe_nodes(store: Store, project_id: str, kind: str, limit: int = 5000) -> list[Node]:
    try:
        return store.list_nodes(project_id, kind=kind, limit=limit)
    except Exception:
        return []


def _safe_assets(store: Store, project_id: str, limit: int = 2000) -> list[Any]:
    try:
        return store.list_assets(project_id, limit=limit)
    except Exception:
        return []


def _safe_anchored_asset_ids(store: Store, project_id: str) -> set[str]:
    """Asset ids with at least one anchored node (observed by a fact/finding)."""
    try:
        return {str(row.get("asset_id")) for row in store.list_anchors(project_id)}
    except Exception:
        return set()


def _safe_probe_coverage(store: Store, project_id: str) -> dict[str, dict[str, int]]:
    """Probe attempts per audit target; empty when the audit trail is unusable."""
    try:
        return dict(store.probe_coverage(project_id))
    except Exception:
        return {}


def _asset_coverage_keys(value: str, kind: str) -> set[str]:
    """Audit-target spellings this asset may legitimately be covered by.

    Granularity is per-kind (review fix): a bare-host probe must NOT mark
    every URL/port endpoint on that host as covered — a single request to
    ``http://h/`` used to hide ``http://h/admin`` and ``h:3306`` forever.

    - ``host``/``ip``/``subdomain``/``root_domain``: broad — any audit target
      mentioning this bare host (bare, ``host:port``, or inside a URL) counts.
    - URL ``endpoint``: only the same URL (query and trailing slash stripped).
    - ``ip:port`` ``endpoint``: only that exact ``host:port`` spelling (or a
      URL/TLS audit on the same host:port).
    - any other kind (share/user/service/...): exact value only.
    """
    text = str(value or "").strip()
    if not text:
        return set()
    if str(kind or "") in ("host", "ip", "subdomain", "root_domain"):
        return {text}
    if "://" in text:
        try:
            parts = urllib.parse.urlsplit(text)
        except ValueError:
            return set()
        normalized = urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, parts.path.rstrip("/") or "/", "", ""))
        return {normalized} if normalized else set()
    host, sep, port_text = text.rpartition(":")
    if sep and port_text.isdigit() and host and ":" not in host:
        return {text}
    return {text}


def _target_coverage_keys(target: str) -> set[str]:
    """Granularities an audit target genuinely refers to.

    A bare-host audit target only asserts the host itself; a ``host:port``
    target asserts that endpoint; a URL asserts the URL plus its host and
    host:port (an HTTP probe did reach that origin). Comma-joined targets
    are already split by ``probe_coverage``.
    """
    text = str(target or "").strip()
    if not text:
        return set()
    if "://" in text:
        try:
            parts = urllib.parse.urlsplit(text)
        except ValueError:
            return {text}
        keys = {text}
        path = parts.path.rstrip("/") or "/"
        keys.add(urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", "")))
        host = parts.hostname or ""
        if host:
            keys.add(host)
            port = parts.port
            if port is not None:
                keys.add(f"{host}:{port}")
        return {k for k in keys if k}
    return {text}


def _safe_todos(store: Store, project_id: str) -> list[Todo]:
    try:
        return store.list_todos(project_id)
    except Exception:
        return []


def _safe_traces(store: Store, project_id: str, limit: int) -> list[Any]:
    try:
        traces = store.list_traces(project_id, limit=80, newest_first=True)
    except Exception:
        return []
    # list_traces gives newest-first; reverse to oldest-first and keep a short
    # tail so the planner reads a timeline rather than a random sample.
    traces.reverse()
    return traces[-limit:]


def _safe_retrieve(store: Store, project_id: str, query: str) -> list[SearchHit]:
    try:
        return retrieve(store, project_id, query, kinds=("fact", "finding", "note", "trace"),
                        limit=_MAX_HITS, max_traces=200)
    except Exception:
        return []


def summarize_coverage(store: Store, project_id: str) -> dict[str, Any]:
    """Compute per-asset probe coverage reusing the planner's exact granularity.

    Read-only helper shared with the HTTP control plane
    (``GET /api/projects/{project_id}/coverage``) so the console and planner
    never disagree on whether an asset has been probed.
    """
    assets = _safe_assets(store, project_id)
    coverage = _safe_probe_coverage(store, project_id)

    # Map each normalized coverage key to the aggregated probe counts that hit it.
    key_to_probes: dict[str, dict[str, int]] = {}
    for target, action_counts in coverage.items():
        for key in _target_coverage_keys(target):
            bucket = key_to_probes.setdefault(key, {})
            for action, count in action_counts.items():
                bucket[action] = bucket.get(action, 0) + int(count)

    by_kind: dict[str, dict[str, int]] = {}
    items: list[dict[str, Any]] = []
    probed_count = 0
    for asset in assets:
        keys = _asset_coverage_keys(asset.value, asset.kind)
        matched: dict[str, int] = {}
        for key in keys:
            for action, count in key_to_probes.get(key, {}).items():
                matched[action] = matched.get(action, 0) + int(count)
        probed = bool(matched)
        if probed:
            probed_count += 1
        kind_entry = by_kind.setdefault(asset.kind, {"total": 0, "probed": 0})
        kind_entry["total"] += 1
        if probed:
            kind_entry["probed"] += 1
        items.append({
            "id": asset.id,
            "kind": asset.kind,
            "value": asset.value,
            "probed": probed,
            "probes": matched,
            "first_seen": asset.first_seen,
            "last_seen": asset.last_seen,
        })

    # Show unprobed assets first (matching ## ASSETS & ## COVERAGE priority).
    items.sort(key=lambda item: (1 if item["probed"] else 0, str(item["kind"]), str(item["value"])))
    total = len(assets)
    unprobed_count = total - probed_count
    ratio = round(probed_count / total, 4) if total > 0 else 0.0
    return {
        "total_assets": total,
        "probed_count": probed_count,
        "unprobed_count": unprobed_count,
        "coverage_ratio": ratio,
        "by_kind": by_kind,
        "assets": items,
    }


__all__ = ["DEFAULT_CONTEXT_CHARS", "render_context", "scope_note", "summarize_coverage"]
