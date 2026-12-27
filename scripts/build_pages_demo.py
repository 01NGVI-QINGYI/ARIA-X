#!/usr/bin/env python3
"""Build a self-contained static GitHub Pages interactive demo of the ARIA-X Web Console.

Reuses the production frontend in ``src/aria_x/web/`` verbatim and pairs it with
``demo/demo-api.js`` plus a pre-rendered ``static/demo-seed.js`` generated directly
from the real ``Store``, ``Api``, and ``aria_x.report.render.write_report`` using
100% synthetic, zero-privacy local-lab data.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from aria_x.config import AriaXConfig
from aria_x.engine.engagement import Engagement
from aria_x.events import EventBus
from aria_x.models import Evidence, Node, Project, Run, Task, Todo, Trace
from aria_x.report.render import write_report
from aria_x.server.api import Api
from aria_x.store import Store


def _dispatch_json(api: Api, path: str, query: dict[str, list[str]] | None = None) -> Any:
    resp = api.dispatch("GET", path, query or {})
    assert getattr(resp, "status", 500) == 200, f"GET {path} failed: {resp}"
    return json.loads(resp.body.decode("utf-8"))


def _dispatch_text(api: Api, path: str, query: dict[str, list[str]] | None = None) -> str:
    resp = api.dispatch("GET", path, query or {})
    assert getattr(resp, "status", 500) == 200, f"GET {path} failed: {resp}"
    return resp.body.decode("utf-8")


def _seed_projects(store: Store, bus: EventBus, runs_dir: Path) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Seed two 100% synthetic isolated-lab projects and render real HTML/MD reports."""
    now = "2026-12-27T14:22:10Z"
    events_by_project: dict[str, list[dict[str, Any]]] = {}

    def record_event(pid: str, rid: str, etype: str, data: dict[str, Any]) -> None:
        ev = bus.emit(etype, project_id=pid, run_id=rid, data=data)
        events_by_project.setdefault(pid, []).append(ev.to_dict())

    # ------------------------------------------------------------------
    # Project 1: Local Lab — Web & AD Exposure (67% coverage, 2 findings, 4-step chain)
    # ------------------------------------------------------------------
    pid1 = "p_lab_ad_web"
    rid1 = "run_lab_ad_web"
    store.create_project(Project(
        id=pid1,
        name="Local Lab — Web & AD Exposure",
        goal="Validate web and directory exposure in the isolated local lab and record reproducible evidence.",
        scope={"authorized": True, "targets": ["127.0.0.1", "10.10.0.0/28", "*.lab.test"], "deny": ["10.99.0.0/24"]},
        config={"llm": {"provider": "openai", "model": "deepseek-flash"}},
        status="active",
        created_at="2026-12-27T14:15:00Z",
        updated_at=now,
    ))
    store.create_run(Run(
        id=rid1,
        project_id=pid1,
        status="completed",
        mode="auto",
        budget={
            "max_seconds": 1800,
            "max_llm_calls": 120,
            "max_tokens": 800000,
            "max_tool_calls": 200,
            "max_total_intents": 24,
            "elapsed_seconds": 142.4,
            "intents_started": 2,
        },
        usage={
            "elapsed_seconds": 142.4,
            "llm_calls": 28,
            "prompt_tokens": 94200,
            "completion_tokens": 18450,
            "total_tokens": 112650,
            "tool_calls": 34,
            "intents": 2,
        },
        started_at="2026-12-27T14:19:48Z",
        ended_at=now,
    ))
    for tid, ttype, agent_name in (
        ("t_boot_1", "bootstrap", "bootstrap"),
        ("t_reason_1", "reason", "planner"),
        ("t_explore_1", "explore", "worker"),
        ("t_report_1", "report", "reporter"),
    ):
        store.create_task(Task(
            id=tid, run_id=rid1, project_id=pid1, type=ttype, status="done",
            agent=agent_name, started_at="2026-12-27T14:19:50Z", ended_at=now,
        ))

    a_host = store.upsert_asset(pid1, "host", "10.10.0.7", meta={"os": "lab-linux-ad", "role": "web+dc"})
    a_files = store.upsert_asset(pid1, "endpoint", "http://10.10.0.7:8080/files", parent_id=a_host.id, meta={"status": 200})
    a_debug = store.upsert_asset(pid1, "endpoint", "http://10.10.0.7:8080/api/debug", parent_id=a_host.id, meta={"status": 200})
    a_sysvol = store.upsert_asset(pid1, "share", "//10.10.0.7/SYSVOL", parent_id=a_host.id, meta={"access": "READ"})
    a_redeem = store.upsert_asset(pid1, "endpoint", "http://10.10.0.7:8080/api/redeem", parent_id=a_host.id, meta={"status": 200})
    store.upsert_asset(pid1, "endpoint", "http://10.10.0.7:8080/admin", parent_id=a_host.id, meta={"status": 401})
    store.upsert_asset(pid1, "user", "svc_backup@lab.test", parent_id=a_host.id, meta={"source": "ad_scan"})

    n_goal = store.add_node(Node(
        id="n_goal_1", project_id=pid1, kind="goal", status="done",
        title="Validate web and directory exposure in the isolated local lab",
        body="Verify HTTP endpoints and SMB/Kerberos services inside 10.10.0.0/28 and produce auditable evidence.",
        created_at="2026-12-27T14:19:49Z", updated_at=now,
    ))
    n_int1 = store.add_node(Node(
        id="n_int_1", project_id=pid1, kind="intent", status="done", parent_id=n_goal.id,
        title="Enumerate web endpoints on 10.10.0.7:8080 and inspect /files path handling",
        body="Probe discovered endpoints with soft-404 baseline and check relative path normalization on /files.",
        created_at="2026-12-27T14:20:02Z", updated_at=now,
    ))
    n_fact1 = store.add_node(Node(
        id="n_fact_1", project_id=pid1, kind="fact", status="done", parent_id=n_int1.id,
        title="/files accepts unnormalized relative paths (200 OK, 312 B)",
        body="http_request against http://10.10.0.7:8080/files returned lab service config referencing SMB host 10.10.0.7.",
        created_at="2026-12-27T14:20:24Z", updated_at=now,
    ))
    n_fact2 = store.add_node(Node(
        id="n_fact_2", project_id=pid1, kind="fact", status="done", parent_id=n_int1.id,
        title="Loot: response matched high-precision JWT shape (value redacted)",
        body="Output from http://10.10.0.7:8080/api/debug matched a 3-segment JWT shape. Value redacted (sha256:8f4e2a19c0).",
        meta={"loot_kind": "jwt", "content_hash": "8f4e2a19c0"},
        created_at="2026-12-27T14:20:38Z", updated_at=now,
    ))
    n_find1 = store.add_finding(
        pid1,
        title="Unauthenticated path traversal in /files exposes lab service config",
        body="The /files handler resolves relative segments without root containment, disclosing lab service config and internal SMB share references.",
        severity="high", cvss=7.5, confidence="high",
        asset_ids=[a_files.id], intent_id=n_int1.id,
        meta={"cwe": "CWE-22", "remediation": "Canonicalize requested paths and enforce strict root-directory prefix containment."},
    )
    n_int2 = store.add_node(Node(
        id="n_int_2", project_id=pid1, kind="intent", status="done", parent_id=n_find1.id,
        title="Inspect SMB shares and Kerberos 88 on 10.10.0.7 following config leak",
        body="Run scoped ad_scan (smb + kerberos) against 10.10.0.7 to verify SYSVOL permissions and KDC reachability.",
        created_at="2026-12-27T14:21:05Z", updated_at=now,
    ))
    n_fact3 = store.add_node(Node(
        id="n_fact_3", project_id=pid1, kind="fact", status="done", parent_id=n_int2.id,
        title="SMB signing disabled on 10.10.0.7; SYSVOL share readable via netexec",
        body="ad_scan(smb) ingested host/share/user assets via JSON; Kerberos TCP/88 responded reachable.",
        created_at="2026-12-27T14:21:30Z", updated_at=now,
    ))
    n_find2 = store.add_finding(
        pid1,
        title="Legacy service credential in SYSVOL enables privileged lab session",
        body="Unrestricted READ permissions on //10.10.0.7/SYSVOL expose a legacy deployment policy referencing svc_backup@lab.test (secret value redacted).",
        severity="critical", cvss=9.1, confidence="high",
        asset_ids=[a_sysvol.id], intent_id=n_int2.id,
        meta={"cwe": "CWE-522", "remediation": "Enforce SMB signing, restrict SYSVOL ACLs, and rotate legacy service credentials."},
    )
    n_fact4 = store.add_node(Node(
        id="n_fact_4", project_id=pid1, kind="fact", status="done", parent_id=n_int1.id,
        title="Identity diff: confirmed_escalation on /api/profile/123 (user_a vs ops)",
        body="Offline dual-session evidence diff confirmed differing role fields (~role, +internal_flag) with zero network traffic.",
        meta={"source": "diff_identity", "verdict": "confirmed_escalation"},
        created_at="2026-12-27T14:20:52Z", updated_at=now,
    ))
    n_find3 = store.add_finding(
        pid1,
        title="Race condition detected on /api/redeem (5x concurrent barrier)",
        body="5 Barrier-synchronized requests split into 2 distinct valid response groups (2x 200 OK vs 3x 409 Conflict), indicating a TOCTOU window.",
        severity="medium", cvss=5.9, confidence="high",
        asset_ids=[a_redeem.id], intent_id=n_int1.id,
        meta={"cwe": "CWE-362", "source": "race_http", "remediation": "Serialize state transitions with an atomic database lock or idempotency key."},
    )
    store.add_node(Node(
        id="n_debrief_1", project_id=pid1, kind="hint", status="open",
        title="[DISPROVED] /api/health is static — not vulnerable to template injection",
        body="Worker debrief: tested and disproved",
        meta={"source": "debrief", "field": "falsified_claims", "task_id": "t_explore_1"},
        created_at="2026-12-27T14:21:48Z", updated_at=now,
    ))

    store.add_edge(pid1, n_goal.id, n_int1.id, "spawns")
    store.add_edge(pid1, n_int1.id, n_fact1.id, "yields")
    store.add_edge(pid1, n_int1.id, n_fact2.id, "yields")
    store.add_edge(pid1, n_int1.id, n_fact4.id, "yields")
    store.add_edge(pid1, n_int1.id, n_find3.id, "proves")
    store.add_edge(pid1, n_fact1.id, n_find1.id, "proves")
    store.add_edge(pid1, n_find1.id, n_int2.id, "yields")
    store.add_edge(pid1, n_int2.id, n_fact3.id, "yields")
    store.add_edge(pid1, n_int2.id, n_find2.id, "proves")
    store.add_edge(pid1, n_fact3.id, n_find2.id, "proves")

    store.anchor(n_fact1.id, a_files.id, "web traversal probe")
    store.anchor(n_fact2.id, a_debug.id, "loot jwt shape")
    store.anchor(n_fact3.id, a_sysvol.id, "ad_scan smb json")

    store.add_evidence(Evidence(
        id="ev_files_01", project_id=pid1, finding_id=n_find1.id, kind="http_response",
        path="/lab/work/ev_files_01.txt",
        sha256="a84c9e12f0b731d4e6a9c81270b4d11398fe3a120c4b71a2f8d9c01e4a5b2c10",
        excerpt="HTTP/1.1 200 OK\nContent-Type: text/plain\n\n[lab-service]\nsmb_host = 10.10.0.7\nshare = SYSVOL\n",
        created_at="2026-12-27T14:20:45Z",
    ))
    store.add_evidence(Evidence(
        id="ev_sysvol_02", project_id=pid1, finding_id=n_find2.id, kind="tool_output",
        path="/lab/work/ev_sysvol_02.json",
        sha256="f409bc7182a10e5593c2a1b470de8912fa44180c9d3e6f2108a7c45b91e0d3f2",
        excerpt='{"tool": "ad_scan", "module": "smb", "host": "10.10.0.7", "share": "SYSVOL", "signing": false, "credential": "[REDACTED]"}',
        created_at="2026-12-27T14:21:42Z",
    ))

    store.audit(pid1, "worker", "port_scan", "allowed", "10.10.0.7", {"ports": [80, 88, 445, 8080]})
    store.audit(pid1, "worker", "http_request", "allowed", "http://10.10.0.7:8080/files", {"status": 200, "session": "ops"})
    store.audit(pid1, "worker", "http_request", "allowed", "http://10.10.0.7:8080/api/debug", {"status": 200, "loot": "jwt"})
    store.audit(pid1, "worker", "ad_scan", "allowed", "//10.10.0.7/SYSVOL", {"module": "smb", "shares": 4})
    store.audit(pid1, "worker", "ad_scan", "allowed", "10.10.0.7", {"module": "kerberos", "port": 88, "reachable": True})
    store.audit(pid1, "worker", "diff_identity", "completed", "http://10.10.0.7:8080/api/profile/123", {"verdict": "confirmed_escalation", "creds_differ": True})
    store.audit(pid1, "worker", "race_http", "completed", "http://10.10.0.7:8080/api/redeem", {"race_detected": True, "concurrency": 5, "rounds": 1})
    store.audit(pid1, "worker", "http_replay", "completed", "http://10.10.0.7:8080/files", {"verdict": "identical", "orig_status": 200, "new_status": 200})
    store.audit(pid1, "worker", "notify_findings", "completed", "2 high/critical finding(s)", {"provider": "feishu", "ok": True})
    store.audit(pid1, "worker", "terminal_exec", "denied", "10.99.0.0/24", {"reason": "CIDR overlaps deny rule (fail-closed)"})

    store.request_approval(
        pid1, rid1, "t_explore_1",
        tool="credential_test",
        args={"protocol": "ssh", "hosts": ["10.10.0.7"], "username": "svc_backup"},
        risk="critical",
        reason="Opt-in credential verification against authorized lab host 10.10.0.7",
    )

    store.add_todo(Todo(id="td_1", project_id=pid1, position=1, title="Baseline HTTP probe on 10.10.0.7:8080", detail="Completed with soft-404 normalization", status="done", intent_id=n_int1.id, created_at="2026-12-27T14:19:55Z", updated_at=now))
    store.add_todo(Todo(id="td_2", project_id=pid1, position=2, title="Enumerate SMB shares & Kerberos port 88", detail="netexec JSON ingested 4 shares and 1 service user", status="done", depends_on=["td_1"], intent_id=n_int2.id, created_at="2026-12-27T14:21:00Z", updated_at=now))
    store.add_todo(Todo(id="td_3", project_id=pid1, position=3, title="Probe /admin endpoint with authenticated session", detail="Click 'Start run' or 'Resume' in this demo to watch /admin get probed live", status="pending", depends_on=["td_2"], created_at="2026-12-27T14:21:55Z", updated_at=now))

    store.add_trace(Trace(id="tr_1", project_id=pid1, run_id=rid1, task_id="t_explore_1", agent="worker", seq=1, kind="tool_result", content="Discovered /files, /api/debug, /admin, /api/redeem on 10.10.0.7:8080 (soft-404 baseline active)", tool_name="web_probe", tool_args={"url": "http://10.10.0.7:8080"}, tool_result={"ok": True, "endpoints": 4}, created_at="2026-12-27T14:20:15Z"))
    store.add_trace(Trace(id="tr_2", project_id=pid1, run_id=rid1, task_id="t_explore_1", agent="worker", seq=2, kind="tool_result", content="SMB signing disabled; SYSVOL share readable; Kerberos TCP/88 reachable", tool_name="ad_scan", tool_args={"module": "smb", "hosts": ["10.10.0.7"]}, tool_result={"ok": True, "shares": 4}, created_at="2026-12-27T14:21:32Z"))
    store.add_trace(Trace(id="tr_3", project_id=pid1, run_id=rid1, task_id="t_explore_1", agent="worker", seq=3, kind="tool_result", content="Offline dual-session evidence diff confirmed escalation (~role, +internal_flag) on /api/profile/123", tool_name="diff_identity", tool_args={"baseline": "ev_user_a.json", "comparison": "ev_ops.json"}, tool_result={"ok": True, "verdict": "confirmed_escalation"}, created_at="2026-12-27T14:20:52Z"))
    store.add_trace(Trace(id="tr_4", project_id=pid1, run_id=rid1, task_id="t_explore_1", agent="worker", seq=4, kind="tool_result", content="5 concurrent requests split into 2 valid response groups (2x 200 OK vs 3x 409 Conflict) on /api/redeem", tool_name="race_http", tool_args={"url": "http://10.10.0.7:8080/api/redeem", "concurrency": 5}, tool_result={"ok": True, "race_detected": True}, created_at="2026-12-27T14:21:46Z"))

    record_event(pid1, rid1, "run.started", {"summary": "Started lab verification run on 10.10.0.0/28 (noise_profile=balanced)"})
    record_event(pid1, rid1, "tool.result", {"tool": "web_probe", "summary": "Discovered 4 endpoints on 10.10.0.7:8080 (soft-404 baseline active)"})
    record_event(pid1, rid1, "finding.recorded", {"severity": "high", "title": "Unauthenticated path traversal in /files exposes lab service config"})
    record_event(pid1, rid1, "loot.detected", {"kind": "jwt", "summary": "Matched 3-segment JWT shape in /api/debug (value redacted)"})
    record_event(pid1, rid1, "tool.result", {"tool": "diff_identity", "summary": "Offline identity diff confirmed escalation (~role, +internal_flag) on /api/profile/123"})
    record_event(pid1, rid1, "finding.recorded", {"severity": "medium", "title": "Race condition detected on /api/redeem (5x concurrent barrier)"})
    record_event(pid1, rid1, "tool.result", {"tool": "http_replay", "summary": "Replayed /files evidence with [REDACTED] headers stripped — verdict: identical (200 OK)"})
    record_event(pid1, rid1, "scope.denied", {"tool": "terminal_exec", "target": "10.99.0.0/24", "reason": "CIDR overlaps deny rule (fail-closed)"})
    record_event(pid1, rid1, "tool.result", {"tool": "ad_scan", "summary": "Kerberos 88 reachable & SYSVOL readable on 10.10.0.7"})
    record_event(pid1, rid1, "finding.recorded", {"severity": "critical", "title": "Legacy service credential in SYSVOL enables privileged lab session"})
    record_event(pid1, rid1, "tool.result", {"tool": "notify_findings", "summary": "Dispatched redacted high/critical alert summary via feishu webhook"})
    record_event(pid1, rid1, "approval.requested", {"tool": "credential_test", "risk": "critical", "summary": "credential_test (critical) awaiting approval on ssh://10.10.0.7"})

    run_dir1 = runs_dir / rid1
    run_dir1.mkdir(parents=True, exist_ok=True)
    write_report(run_dir1, store.export_project(pid1), meta={"run_id": rid1, "status": "completed", "model": "deepseek-flash"}, language="en")

    # ------------------------------------------------------------------
    # Project 2: Offline Demo — Path Traversal Lab (classic ./aria-x demo)
    # ------------------------------------------------------------------
    pid2 = "p_lab_demo"
    rid2 = "run_lab_demo"
    store.create_project(Project(
        id=pid2,
        name="Offline Demo — Path Traversal Lab",
        goal="Verify whether the local demo web app exposes a path traversal flaw and produce reproducible evidence.",
        scope={"authorized": True, "targets": ["127.0.0.1"], "deny": []},
        config={"llm": {"provider": "mock", "model": "demo-policy"}},
        status="active",
        created_at="2026-12-27T13:50:00Z",
        updated_at="2026-12-27T13:51:12Z",
    ))
    store.create_run(Run(
        id=rid2,
        project_id=pid2,
        status="completed",
        mode="auto",
        budget={"max_seconds": 120, "max_llm_calls": 40, "max_tokens": 200000, "max_tool_calls": 60, "max_total_intents": 4, "elapsed_seconds": 3.2, "intents_started": 1},
        usage={"elapsed_seconds": 3.2, "llm_calls": 6, "prompt_tokens": 9200, "completion_tokens": 2510, "total_tokens": 11710, "tool_calls": 4, "intents": 1},
        started_at="2026-12-27T13:51:08Z",
        ended_at="2026-12-27T13:51:12Z",
    ))
    for tid, ttype, agent_name in (
        ("t_boot_2", "bootstrap", "bootstrap"),
        ("t_reason_2", "reason", "planner"),
        ("t_explore_2", "explore", "worker"),
        ("t_report_2", "report", "reporter"),
    ):
        store.create_task(Task(id=tid, run_id=rid2, project_id=pid2, type=ttype, status="done", agent=agent_name, started_at="2026-12-27T13:51:08Z", ended_at="2026-12-27T13:51:12Z"))

    d_host = store.upsert_asset(pid2, "host", "127.0.0.1")
    d_files = store.upsert_asset(pid2, "endpoint", "http://127.0.0.1:18080/files", parent_id=d_host.id)
    d_debug = store.upsert_asset(pid2, "endpoint", "http://127.0.0.1:18080/debug", parent_id=d_host.id)

    dg = store.add_node(Node(id="n_demo_goal", project_id=pid2, kind="goal", status="done", title="Verify path boundary controls on local demo web app", created_at="2026-12-27T13:51:08Z", updated_at="2026-12-27T13:51:12Z"))
    di = store.add_node(Node(id="n_demo_int", project_id=pid2, kind="intent", status="done", parent_id=dg.id, title="Test /files endpoint for relative traversal", created_at="2026-12-27T13:51:09Z", updated_at="2026-12-27T13:51:12Z"))
    df = store.add_node(Node(id="n_demo_fact", project_id=pid2, kind="fact", status="done", parent_id=di.id, title="/files returned demo flag outside document root", created_at="2026-12-27T13:51:10Z", updated_at="2026-12-27T13:51:12Z"))
    dfind = store.add_finding(pid2, title="Unauthenticated path traversal in demo /files handler", body="GET /files?name=../secret.txt returned the synthetic teaching flag outside the web root.", severity="high", cvss=7.5, confidence="high", asset_ids=[d_files.id], intent_id=di.id, meta={"cwe": "CWE-22"})
    store.add_edge(pid2, dg.id, di.id, "spawns")
    store.add_edge(pid2, di.id, df.id, "yields")
    store.add_edge(pid2, df.id, dfind.id, "proves")
    store.anchor(df.id, d_files.id, "demo probe")
    store.audit(pid2, "worker", "web_probe", "allowed", "127.0.0.1", {"endpoints": 2})
    store.audit(pid2, "worker", "http_request", "allowed", "http://127.0.0.1:18080/files", {"status": 200})
    store.audit(pid2, "worker", "http_request", "allowed", "http://127.0.0.1:18080/debug", {"status": 200})
    store.add_todo(Todo(id="td_d1", project_id=pid2, position=1, title="Probe local teaching target endpoints", status="done", intent_id=di.id, created_at="2026-12-27T13:51:09Z", updated_at="2026-12-27T13:51:12Z"))
    record_event(pid2, rid2, "run.started", {"summary": "Started deterministic offline demo on 127.0.0.1"})
    record_event(pid2, rid2, "finding.recorded", {"severity": "high", "title": "Unauthenticated path traversal in demo /files handler"})
    record_event(pid2, rid2, "run.completed", {"summary": "Completed offline demo with 1 verified finding"})

    run_dir2 = runs_dir / rid2
    run_dir2.mkdir(parents=True, exist_ok=True)
    write_report(run_dir2, store.export_project(pid2), meta={"run_id": rid2, "status": "completed", "model": "demo-policy"}, language="en")

    return [{"id": pid1, "run_id": rid1}, {"id": pid2, "run_id": rid2}], events_by_project


def build_pages_demo(out_dir: Path) -> Path:
    """Build the complete static GitHub Pages bundle into ``out_dir``."""
    out_dir = out_dir.resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    static_dir = out_dir / "static"
    static_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="aria-x-pages-") as tmp:
        tmp_path = Path(tmp)
        data_dir = tmp_path / "data"
        runs_dir = tmp_path / "runs"
        work_dir = tmp_path / "work"
        for d in (data_dir, runs_dir, work_dir):
            d.mkdir(parents=True, exist_ok=True)

        cfg = AriaXConfig(data_dir=str(data_dir), runs_dir=str(runs_dir))
        cfg.name = "Local Lab — Web & AD Exposure"
        cfg.scope.authorized = True
        cfg.scope.targets = ["127.0.0.1", "10.10.0.0/28", "*.lab.test"]
        cfg.scope.allow_private = True
        cfg.scope.allow_loopback = True
        cfg.scope.noise_profile = "balanced"
        cfg.llm.provider = "openai"
        cfg.llm.model = "deepseek-flash"
        cfg.llm.base_url = "https://api.deepseek.com/v1"
        cfg.llm.api_key = ""
        cfg.sandbox.backend = "docker"
        cfg.sandbox.image = "kalilinux/kali-rolling"
        cfg.sandbox.workdir = str(work_dir)
        cfg.safety.approval = "ask"
        cfg.safety.approval_rules = [
            {"match": "argv:nmap", "action": "allow", "name": "allow-recon"},
            {"match": "tool:credential_test", "action": "ask", "name": "gate-credtest"},
        ]
        cfg.safety.loot_hints = True
        cfg.safety.injection_markers = True
        cfg.safety.notify_provider = "feishu"
        cfg.safety.notify_webhook_url = "https://open.feishu.cn/open-apis/bot/v2/hook/demo-placeholder"
        cfg.server.host = "127.0.0.1"
        cfg.server.port = 8787
        cfg.server.auth_token = ""

        store = Store(str(data_dir / "aria-x.db"))
        bus = EventBus(log_path=str(data_dir / "events.jsonl"), replay=200)
        try:
            seeded_meta, events_by_project = _seed_projects(store, bus, runs_dir)
            eng = Engagement(cfg, store=store, events=bus)
            api = Api(cfg, eng, store=store, bus=bus)

            config_payload = _dispatch_json(api, "/api/config")
            # Sanitize ephemeral temp paths to clean synthetic /lab/* paths
            config_payload["data_dir"] = "/lab/data"
            config_payload["runs_dir"] = "/lab/runs"
            if isinstance(config_payload.get("sandbox"), dict):
                config_payload["sandbox"]["workdir"] = "/lab/work"
            if isinstance(config_payload.get("llm"), dict):
                config_payload["llm"]["api_key"] = ""
            config_payload["demo_mode"] = True

            projects_list = _dispatch_json(api, "/api/projects")
            details: dict[str, Any] = {}
            graphs: dict[str, Any] = {}
            coverages: dict[str, Any] = {}
            traces: dict[str, Any] = {}
            audits: dict[str, Any] = {}
            approvals: dict[str, Any] = {}
            runs: dict[str, Any] = {}
            reports_html: dict[str, str] = {}
            reports_md: dict[str, str] = {}

            for item in seeded_meta:
                pid = item["id"]
                rid = item["run_id"]
                details[pid] = _dispatch_json(api, f"/api/projects/{pid}")
                graphs[pid] = _dispatch_json(api, f"/api/projects/{pid}/graph")
                coverages[pid] = _dispatch_json(api, f"/api/projects/{pid}/coverage")
                traces[pid] = _dispatch_json(api, f"/api/projects/{pid}/traces")
                audits[pid] = _dispatch_json(api, f"/api/projects/{pid}/audit")
                approvals[pid] = _dispatch_json(api, "/api/approvals", {"project_id": [pid], "status": ["all"]})
                runs[rid] = _dispatch_json(api, f"/api/runs/{rid}")
                reports_html[rid] = _dispatch_text(api, f"/api/report/{rid}")
                reports_md[rid] = _dispatch_text(api, f"/api/report/{rid}", {"format": ["md"]})

            seed_bundle = {
                "demo": True,
                "config": config_payload,
                "projects": projects_list,
                "details": details,
                "graphs": graphs,
                "coverages": coverages,
                "traces": traces,
                "audits": audits,
                "approvals": approvals,
                "runs": runs,
                "reportsHtml": reports_html,
                "reportsMd": reports_md,
                "events": events_by_project,
            }
        finally:
            bus.close()
            store.close()

        seed_json = json.dumps(seed_bundle, ensure_ascii=False, separators=(",", ":"))
        # Escape </script> defensively so inline or script loads remain safe
        seed_json = seed_json.replace("</", "<\\/")

        # Fail fast if any host/temp path or secret pattern leaked into the bundle
        for forbidden in ("/Users/", "/Volumes/", str(tmp_path), "sk-live", "ghp_", "AKIA"):
            if forbidden in seed_json:
                raise RuntimeError(f"Privacy guard failed: found {forbidden!r} in demo-seed.js")
        if re.search(r"drug[-_ ]?x", seed_json, re.IGNORECASE):
            raise RuntimeError("Privacy guard failed: external project token detected in demo-seed.js")

    # Copy production web assets verbatim
    web_dir = SRC / "aria_x" / "web"
    for asset_name in ("style.css", "i18n.js", "app.js"):
        shutil.copy2(web_dir / asset_name, static_dir / asset_name)
    shutil.copy2(ROOT / "demo" / "demo-api.js", static_dir / "demo-api.js")
    shutil.copy2(ROOT / "assets" / "console-shield-logo.svg", out_dir / "favicon.svg")
    (static_dir / "demo-seed.js").write_text(
        f"window.__ARIA_X_DEMO_SEED__ = {seed_json};\n",
        encoding="utf-8",
    )

    # Rewrite index.html with relative paths (subpath-safe for GitHub Pages /ARIA-X/)
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/style.css"', 'href="static/style.css"')
    html = html.replace(
        '<link rel="stylesheet" href="static/style.css">',
        '<link rel="icon" type="image/svg+xml" href="favicon.svg">\n  <link rel="stylesheet" href="static/style.css">',
    )
    html = html.replace(
        '<script src="/static/i18n.js" defer></script>\n  <script src="/static/app.js" defer></script>',
        '<script src="static/demo-seed.js" defer></script>\n'
        '  <script src="static/demo-api.js" defer></script>\n'
        '  <script src="static/i18n.js" defer></script>\n'
        '  <script src="static/app.js" defer></script>',
    )
    html = html.replace(
        "<title>ARIA-X · Engagement Console</title>",
        "<title>ARIA-X v0.9.0 · Interactive Console Demo</title>",
    )
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build ARIA-X GitHub Pages interactive demo.")
    parser.add_argument("--out", default="_site", help="Output directory (default: _site)")
    args = parser.parse_args(argv)
    out = build_pages_demo(Path(args.out))
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    print(f"Built ARIA-X GitHub Pages demo at {out} ({len(files)} files): {', '.join(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
