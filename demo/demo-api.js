/* ARIA-X GitHub Pages Interactive Demo API Shim — vanilla ES2020, zero CDN, DOM-safe. */
(() => {
  "use strict";

  const SEED = window.__ARIA_X_DEMO_SEED__;
  if (!SEED || typeof SEED !== "object") return;

  const clone = (value) => JSON.parse(JSON.stringify(value));
  const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  const encoder = typeof TextEncoder === "function" ? new TextEncoder() : null;

  const db = {
    config: clone(SEED.config || {}),
    projects: clone(SEED.projects || []),
    details: clone(SEED.details || {}),
    graphs: clone(SEED.graphs || {}),
    coverages: clone(SEED.coverages || {}),
    traces: clone(SEED.traces || {}),
    audits: clone(SEED.audits || {}),
    approvals: clone(SEED.approvals || {}),
    runs: clone(SEED.runs || {}),
    reportsHtml: clone(SEED.reportsHtml || {}),
    reportsMd: clone(SEED.reportsMd || {}),
    events: clone(SEED.events || {}),
  };

  let seqCounter = 500;
  const nextId = (prefix) => `${prefix}_demo_${(++seqCounter).toString(36)}`;

  // Per-project active SSE ReadableStream controllers
  const subscribers = new Map();
  const activeTimers = new Map();

  function encodeSse(ev) {
    const idLine = ev.id ? `id: ${ev.id}\n` : "";
    const typeLine = `event: ${ev.type || "message"}\n`;
    const payload = Object.assign({}, ev.data || {});
    if (!payload.ts && ev.ts) payload.ts = ev.ts;
    if (!payload.run_id && ev.run_id) payload.run_id = ev.run_id;
    if (!payload.task_id && ev.task_id) payload.task_id = ev.task_id;
    const dataLine = `data: ${JSON.stringify(payload)}\n\n`;
    const frame = idLine + typeLine + dataLine;
    return encoder ? encoder.encode(frame) : frame;
  }

  function emitEvent(projectId, type, data = {}, runId = "") {
    const ev = {
      id: `ev_${++seqCounter}`,
      type,
      project_id: projectId,
      run_id: runId,
      ts: nowIso(),
      data,
    };
    if (!db.events[projectId]) db.events[projectId] = [];
    db.events[projectId].push(ev);
    const set = subscribers.get(projectId);
    if (set) {
      const payload = encodeSse(ev);
      for (const ctrl of Array.from(set)) {
        try {
          ctrl.enqueue(payload);
        } catch {
          set.delete(ctrl);
        }
      }
    }
    return ev;
  }

  function recomputeCounts(projectId) {
    const detail = db.details[projectId];
    const graph = db.graphs[projectId] || { nodes: [], edges: [], assets: [] };
    if (!detail) return;
    const nodeCounts = {};
    for (const n of graph.nodes || []) {
      const k = n.kind || "note";
      nodeCounts[k] = (nodeCounts[k] || 0) + 1;
    }
    const assetCounts = {};
    for (const a of detail.assets || []) {
      const k = a.kind || "host";
      assetCounts[k] = (assetCounts[k] || 0) + 1;
    }
    const pendingApprovals = (db.approvals[projectId] || []).filter((a) => a.status === "pending").length;
    detail.counts = Object.assign({}, detail.counts || {}, {
      nodes: nodeCounts,
      assets: assetCounts,
      todos: (detail.todos || []).length,
      approvals_pending: pendingApprovals,
    });
  }

  function recomputeCoverage(projectId) {
    const cov = db.coverages[projectId];
    if (!cov || !Array.isArray(cov.assets)) return;
    let probed = 0;
    const byKind = {};
    for (const item of cov.assets) {
      const k = item.kind || "host";
      if (!byKind[k]) byKind[k] = { total: 0, probed: 0 };
      byKind[k].total += 1;
      if (item.probed) {
        probed += 1;
        byKind[k].probed += 1;
      }
    }
    cov.total_assets = cov.assets.length;
    cov.probed_count = probed;
    cov.unprobed_count = cov.assets.length - probed;
    cov.coverage_ratio = cov.total_assets > 0 ? Number((probed / cov.total_assets).toFixed(4)) : 0;
    cov.by_kind = byKind;
  }

  function jsonResponse(payload, status = 200) {
    return new Response(JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  function textResponse(text, contentType = "text/plain; charset=utf-8", status = 200) {
    return new Response(text, {
      status,
      headers: { "Content-Type": contentType },
    });
  }

  function parseBody(init) {
    if (!init || !init.body) return {};
    if (typeof init.body === "string") {
      try { return JSON.parse(init.body); } catch { return {}; }
    }
    return {};
  }

  function stopSimulatedRun(runId) {
    const timers = activeTimers.get(runId);
    if (timers) {
      for (const t of timers) clearTimeout(t);
      activeTimers.delete(runId);
    }
    const runWrap = db.runs[runId];
    if (runWrap && runWrap.run && runWrap.run.status === "running") {
      runWrap.run.status = "cancelled";
      runWrap.run.ended_at = nowIso();
      const pid = runWrap.run.project_id;
      const detail = db.details[pid];
      if (detail && Array.isArray(detail.runs)) {
        const ref = detail.runs.find((r) => r.id === runId);
        if (ref) {
          ref.status = "cancelled";
          ref.ended_at = runWrap.run.ended_at;
        }
      }
      emitEvent(pid, "run.cancelled", { summary: "Demo run cancelled by operator" }, runId);
    }
  }

  function startSimulatedRun(projectId, { resumed = false, existingRunId = "" } = {}) {
    const detail = db.details[projectId];
    if (!detail) return null;
    const runId = (resumed && existingRunId && db.runs[existingRunId])
      ? existingRunId
      : nextId("run");

    // Cancel any existing timers on this run
    if (activeTimers.has(runId)) {
      for (const t of activeTimers.get(runId)) clearTimeout(t);
      activeTimers.delete(runId);
    }

    const baseRun = (resumed && db.runs[runId] && db.runs[runId].run)
      ? db.runs[runId].run
      : {
          id: runId,
          project_id: projectId,
          status: "running",
          mode: "auto",
          budget: {
            max_seconds: 1800,
            max_llm_calls: 120,
            max_tokens: 800000,
            max_tool_calls: 200,
            max_total_intents: 24,
            elapsed_seconds: 142.4,
            intents_started: 2,
          },
          usage: {
            elapsed_seconds: 142.4,
            llm_calls: 28,
            prompt_tokens: 94200,
            completion_tokens: 18450,
            total_tokens: 112650,
            tool_calls: 34,
            intents: 2,
          },
          started_at: nowIso(),
          ended_at: "",
        };

    baseRun.status = "running";
    baseRun.ended_at = "";
    const tasks = [
      { id: nextId("t"), run_id: runId, project_id: projectId, type: "bootstrap", status: "done", agent: "bootstrap" },
      { id: nextId("t"), run_id: runId, project_id: projectId, type: "reason", status: "running", agent: "planner" },
      { id: nextId("t"), run_id: runId, project_id: projectId, type: "explore", status: "queued", agent: "worker" },
      { id: nextId("t"), run_id: runId, project_id: projectId, type: "report", status: "queued", agent: "reporter" },
    ];
    db.runs[runId] = {
      run: baseRun,
      project: detail.project,
      tasks,
      budget: baseRun.budget,
      usage: baseRun.usage,
    };
    if (!Array.isArray(detail.runs)) detail.runs = [];
    const existingIdx = detail.runs.findIndex((r) => r.id === runId);
    if (existingIdx >= 0) detail.runs[existingIdx] = baseRun;
    else detail.runs.unshift(baseRun);

    // Ensure report fallback exists for newly created runs
    if (!db.reportsHtml[runId]) {
      const firstHtml = Object.values(db.reportsHtml)[0] || "";
      const firstMd = Object.values(db.reportsMd)[0] || "";
      db.reportsHtml[runId] = firstHtml;
      db.reportsMd[runId] = firstMd;
    }

    emitEvent(projectId, "run.started", {
      summary: resumed
        ? `Resumed interactive demo run ${runId} (simulated client-side OODA loop)`
        : `Started interactive demo run ${runId} (simulated client-side OODA loop)`,
    }, runId);

    const timers = [];
    const schedule = (ms, fn) => {
      timers.push(setTimeout(() => {
        if (!db.runs[runId] || db.runs[runId].run.status !== "running") return;
        fn();
      }, ms));
    };

    schedule(1100, () => {
      tasks[1].status = "done";
      tasks[2].status = "running";
      baseRun.usage.llm_calls = (baseRun.usage.llm_calls || 0) + 2;
      baseRun.usage.total_tokens = (baseRun.usage.total_tokens || 0) + 6400;
      baseRun.usage.elapsed_seconds = Number(((baseRun.usage.elapsed_seconds || 0) + 3.4).toFixed(1));
      baseRun.budget.elapsed_seconds = baseRun.usage.elapsed_seconds;
      emitEvent(projectId, "tool.call", {
        tool: "web_probe",
        summary: "Probing unprobed endpoint http://10.10.0.7:8080/admin with named session 'ops'",
      }, runId);
    });

    schedule(2600, () => {
      baseRun.usage.tool_calls = (baseRun.usage.tool_calls || 0) + 2;
      baseRun.usage.elapsed_seconds = Number(((baseRun.usage.elapsed_seconds || 0) + 4.1).toFixed(1));
      baseRun.budget.elapsed_seconds = baseRun.usage.elapsed_seconds;
      // Dynamically mark /admin as probed so Coverage climbs 67% -> 83%!
      const cov = db.coverages[projectId];
      if (cov && Array.isArray(cov.assets)) {
        const adminAsset = cov.assets.find((a) => String(a.value || "").includes("/admin") && !a.probed);
        if (adminAsset) {
          adminAsset.probed = true;
          adminAsset.probes = { web_probe: 1 };
          recomputeCoverage(projectId);
        }
      }
      // Add a new live fact node into the graph if not already added
      const graph = db.graphs[projectId];
      if (graph && Array.isArray(graph.nodes) && !graph.nodes.some((n) => n.id === "n_demo_live_admin")) {
        const parentIntent = graph.nodes.find((n) => n.kind === "intent") || graph.nodes[0];
        const factNode = {
          id: "n_demo_live_admin",
          project_id: projectId,
          kind: "fact",
          title: "/admin returned 403 Forbidden under session 'ops' (MFA enforced)",
          body: "Authenticated web_probe confirmed /admin requires elevated role claims; no unauthorized bypass observed.",
          status: "done",
          parent_id: parentIntent ? parentIntent.id : null,
          meta: { source: "demo_simulation" },
          created_at: nowIso(),
          updated_at: nowIso(),
          seq: (graph.nodes.length || 0) + 1,
        };
        graph.nodes.push(factNode);
        if (parentIntent && Array.isArray(graph.edges)) {
          graph.edges.push({
            id: nextId("e"),
            project_id: projectId,
            src_id: parentIntent.id,
            dst_id: factNode.id,
            rel: "yields",
            created_at: nowIso(),
          });
        }
        recomputeCounts(projectId);
      }
      if (Array.isArray(detail.todos)) {
        const td = detail.todos.find((item) => item.status === "pending");
        if (td) td.status = "done";
      }
      emitEvent(projectId, "tool.result", {
        tool: "web_probe",
        summary: "Probed http://10.10.0.7:8080/admin (403 Forbidden) — asset coverage updated",
      }, runId);
      emitEvent(projectId, "tool.result", {
        tool: "http_replay",
        summary: "Replayed /files evidence with [REDACTED] headers stripped — verdict: identical (200 OK)",
      }, runId);
      emitEvent(projectId, "tool.result", {
        tool: "race_http",
        summary: "Barrier-synced 5x check on /api/redeem confirmed 2 response groups (2x 200 vs 3x 409)",
      }, runId);
    });

    schedule(4200, () => {
      tasks[2].status = "done";
      tasks[3].status = "running";
      baseRun.usage.llm_calls = (baseRun.usage.llm_calls || 0) + 1;
      baseRun.usage.total_tokens = (baseRun.usage.total_tokens || 0) + 3100;
      emitEvent(projectId, "fact.recorded", {
        summary: "Recorded verified fact for /admin and refreshed coverage & attack chains",
      }, runId);
      emitEvent(projectId, "tool.result", {
        tool: "notify_findings",
        summary: "Dispatched redacted alert summary via feishu webhook (demo simulation)",
      }, runId);
    });

    schedule(5500, () => {
      tasks[3].status = "done";
      baseRun.status = "completed";
      baseRun.ended_at = nowIso();
      activeTimers.delete(runId);
      emitEvent(projectId, "run.completed", {
        summary: `Demo run ${runId} completed cleanly (all state stays in browser memory)`,
      }, runId);
    });

    activeTimers.set(runId, timers);
    return runId;
  }

  function handleSse(projectId, init) {
    const replay = db.events[projectId] || [];
    let controllerRef = null;
    const stream = new ReadableStream({
      start(controller) {
        controllerRef = controller;
        if (!subscribers.has(projectId)) subscribers.set(projectId, new Set());
        subscribers.get(projectId).add(controller);
        for (const ev of replay.slice(-150)) {
          try { controller.enqueue(encodeSse(ev)); } catch { /* ignore */ }
        }
        if (init && init.signal) {
          init.signal.addEventListener("abort", () => {
            const set = subscribers.get(projectId);
            if (set) set.delete(controller);
            try { controller.close(); } catch { /* ignore */ }
          }, { once: true });
        }
      },
      cancel() {
        const set = subscribers.get(projectId);
        if (set && controllerRef) set.delete(controllerRef);
      },
    });
    return new Response(stream, {
      status: 200,
      headers: {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache",
      },
    });
  }

  const nativeFetch = window.fetch.bind(window);

  window.fetch = async function demoFetch(input, init = {}) {
    const rawUrl = typeof input === "string" ? input : (input && input.url ? input.url : "");
    let parsed;
    try {
      parsed = new URL(rawUrl, window.location.origin);
    } catch {
      return nativeFetch(input, init);
    }
    const pathname = parsed.pathname || "";
    if (!pathname.startsWith("/api/")) {
      return nativeFetch(input, init);
    }

    const method = String((init && init.method) || "GET").toUpperCase();
    const params = parsed.searchParams;
    const body = parseBody(init);

    // Health
    if (method === "GET" && pathname === "/api/health") {
      return jsonResponse({ ok: true, version: db.config.version || "0.9.0", demo: true, time: nowIso() });
    }

    // Config
    if (method === "GET" && pathname === "/api/config") {
      return jsonResponse(db.config);
    }
    if (method === "POST" && pathname === "/api/config/llm") {
      const allowedProviders = new Set(["mock", "scenario", "openai", "anthropic", "ollama"]);
      const provider = String(body.provider || db.config.llm.provider || "openai").trim();
      if (!allowedProviders.has(provider)) {
        return jsonResponse({ error: "bad_request", message: `Unsupported provider: ${provider}` }, 400);
      }
      const baseUrl = body.base_url !== undefined ? String(body.base_url).trim() : db.config.llm.base_url;
      if (baseUrl && !/^https?:\/\//i.test(baseUrl)) {
        return jsonResponse({ error: "bad_request", message: "base_url must use http:// or https://" }, 400);
      }
      const model = body.model !== undefined ? String(body.model).trim() : db.config.llm.model;
      db.config.llm.provider = provider;
      db.config.llm.base_url = baseUrl;
      if (model) db.config.llm.model = model;
      if (body.role_models && typeof body.role_models === "object") {
        db.config.llm.role_models = Object.assign({}, body.role_models);
      }
      if (body.api_key && String(body.api_key).trim()) {
        db.config.api_key_configured = true;
      }
      return jsonResponse({
        ok: true,
        llm: db.config.llm,
        api_key_configured: Boolean(db.config.api_key_configured),
        demo: true,
      });
    }

    // Projects list / create
    if (method === "GET" && pathname === "/api/projects") {
      return jsonResponse(db.projects);
    }
    if (method === "POST" && pathname === "/api/projects") {
      const name = String(body.name || "").trim();
      const goal = String(body.goal || "").trim();
      if (!name || !goal) {
        return jsonResponse({ error: "bad_request", message: "name and goal are required" }, 400);
      }
      const pid = nextId("p");
      const targets = (body.scope && Array.isArray(body.scope.targets) && body.scope.targets.length)
        ? body.scope.targets
        : ["127.0.0.1"];
      const project = {
        id: pid,
        name,
        goal,
        scope: { authorized: true, targets, deny: [] },
        config: { llm: { provider: db.config.llm.provider, model: db.config.llm.model } },
        status: "active",
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      const goalNode = {
        id: nextId("n"),
        project_id: pid,
        kind: "goal",
        title: goal.slice(0, 120),
        body: goal,
        status: "open",
        parent_id: null,
        meta: {},
        created_at: nowIso(),
        updated_at: nowIso(),
        seq: 1,
      };
      const hostAsset = {
        id: nextId("a"),
        project_id: pid,
        kind: "host",
        value: String(targets[0]),
        parent_id: null,
        meta: {},
        first_seen: nowIso(),
        last_seen: nowIso(),
      };
      db.projects.unshift(project);
      db.details[pid] = {
        project,
        counts: { nodes: { goal: 1 }, assets: { host: 1 }, todos: 0, approvals_pending: 0 },
        runs: [],
        findings: [],
        assets: [hostAsset],
        todos: [],
        messages: [],
      };
      db.graphs[pid] = { nodes: [goalNode], edges: [], assets: [hostAsset], anchors: [] };
      db.coverages[pid] = {
        total_assets: 1,
        probed_count: 0,
        unprobed_count: 1,
        coverage_ratio: 0,
        by_kind: { host: { total: 1, probed: 0 } },
        assets: [{ id: hostAsset.id, kind: "host", value: hostAsset.value, probed: false, probes: {}, first_seen: hostAsset.first_seen, last_seen: hostAsset.last_seen }],
        chains: [],
      };
      db.traces[pid] = [];
      db.audits[pid] = [];
      db.approvals[pid] = [];
      db.events[pid] = [];
      emitEvent(pid, "project.created", { summary: `Created synthetic demo engagement "${name}"` });
      return jsonResponse(project);
    }

    // Project sub-routes
    let m;
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/events$/)) && method === "GET") {
      return handleSse(decodeURIComponent(m[1]), init);
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/graph$/)) && method === "GET") {
      const pid = decodeURIComponent(m[1]);
      return jsonResponse(db.graphs[pid] || { nodes: [], edges: [], assets: [], anchors: [] });
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/coverage$/)) && method === "GET") {
      const pid = decodeURIComponent(m[1]);
      return jsonResponse(db.coverages[pid] || { total_assets: 0, probed_count: 0, unprobed_count: 0, coverage_ratio: 0, by_kind: {}, assets: [], chains: [] });
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/traces$/)) && method === "GET") {
      return jsonResponse(db.traces[decodeURIComponent(m[1])] || []);
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/audit$/)) && method === "GET") {
      return jsonResponse(db.audits[decodeURIComponent(m[1])] || []);
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/hints$/)) && method === "POST") {
      const pid = decodeURIComponent(m[1]);
      const content = String(body.content || "").trim();
      if (!content) return jsonResponse({ error: "bad_request", message: "content is required" }, 400);
      const title = content.split("\n")[0].slice(0, 120) || "human hint";
      const nodeId = nextId("n");
      const msgId = nextId("m");
      const node = {
        id: nodeId, project_id: pid, kind: "hint", title, body: content,
        status: "open", parent_id: null, meta: { source: "human" },
        created_at: nowIso(), updated_at: nowIso(),
      };
      if (db.graphs[pid] && Array.isArray(db.graphs[pid].nodes)) {
        db.graphs[pid].nodes.push(node);
      }
      if (db.details[pid] && Array.isArray(db.details[pid].messages)) {
        db.details[pid].messages.push({ id: msgId, project_id: pid, role: "user", content, created_at: nowIso(), meta: { kind: "hint", node_id: nodeId } });
      }
      recomputeCounts(pid);
      emitEvent(pid, "hint", { node_id: nodeId, message_id: msgId, title, content });
      return jsonResponse({ ok: true, node_id: nodeId, message_id: msgId });
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/runs$/)) && method === "POST") {
      const pid = decodeURIComponent(m[1]);
      const runId = startSimulatedRun(pid, { resumed: false });
      return jsonResponse({ ok: true, run_id: runId, project_id: pid });
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/resume$/)) && method === "POST") {
      const pid = decodeURIComponent(m[1]);
      const detail = db.details[pid];
      const latest = detail && detail.runs && detail.runs[0] ? detail.runs[0].id : "";
      const runId = startSimulatedRun(pid, { resumed: true, existingRunId: String(body.run_id || latest) });
      return jsonResponse({ ok: true, run_id: runId, project_id: pid, resumed: true });
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)\/report$/)) && method === "GET") {
      const pid = decodeURIComponent(m[1]);
      const detail = db.details[pid];
      const latest = detail && detail.runs && detail.runs[0] ? detail.runs[0].id : "";
      return textResponse(db.reportsMd[latest] || "# ARIA-X Demo Report\n\nRun a simulated engagement to generate report artifacts.", "text/markdown; charset=utf-8");
    }
    if ((m = pathname.match(/^\/api\/projects\/([^/]+)$/)) && method === "GET") {
      const pid = decodeURIComponent(m[1]);
      const detail = db.details[pid];
      if (!detail) return jsonResponse({ error: "not_found", message: `project not found: ${pid}` }, 404);
      recomputeCounts(pid);
      return jsonResponse(detail);
    }

    // Runs
    if ((m = pathname.match(/^\/api\/runs\/([^/]+)\/stop$/)) && method === "POST") {
      const rid = decodeURIComponent(m[1]);
      stopSimulatedRun(rid);
      return jsonResponse({ ok: true, run_id: rid });
    }
    if ((m = pathname.match(/^\/api\/runs\/([^/]+)\/resume$/)) && method === "POST") {
      const rid = decodeURIComponent(m[1]);
      const existing = db.runs[rid];
      if (!existing || !existing.run) return jsonResponse({ error: "not_found", message: `run not found: ${rid}` }, 404);
      const pid = existing.run.project_id;
      const runId = startSimulatedRun(pid, { resumed: true, existingRunId: rid });
      return jsonResponse({ ok: true, run_id: runId, project_id: pid, resumed: true });
    }
    if ((m = pathname.match(/^\/api\/runs\/([^/]+)$/)) && method === "GET") {
      const rid = decodeURIComponent(m[1]);
      const wrap = db.runs[rid];
      if (!wrap) return jsonResponse({ error: "not_found", message: `run not found: ${rid}` }, 404);
      return jsonResponse(wrap);
    }

    // Approvals
    if (method === "GET" && pathname === "/api/approvals") {
      const pid = params.get("project_id") || "";
      const statusFilter = params.get("status") || "pending";
      const all = pid
        ? (db.approvals[pid] || [])
        : Object.values(db.approvals).flat();
      const filtered = statusFilter === "all"
        ? all
        : all.filter((a) => a.status === statusFilter);
      return jsonResponse(filtered);
    }
    if ((m = pathname.match(/^\/api\/approvals\/([^/]+)$/)) && method === "POST") {
      const aid = decodeURIComponent(m[1]);
      let found = null;
      let ownerPid = "";
      for (const [pid, list] of Object.entries(db.approvals)) {
        const hit = (list || []).find((item) => item.id === aid);
        if (hit) { found = hit; ownerPid = pid; break; }
      }
      if (!found) return jsonResponse({ error: "not_found", message: `approval not found: ${aid}` }, 404);
      const approved = Boolean(body.approved);
      found.status = approved ? "approved" : "denied";
      found.decision_reason = String(body.reason || "");
      found.decided_at = nowIso();
      recomputeCounts(ownerPid);
      emitEvent(ownerPid, "approval.decided", {
        approval_id: aid,
        approved,
        tool: found.tool || "",
        summary: `${found.tool || "tool"} ${approved ? "approved" : "denied"} in interactive demo`,
      }, found.run_id || "");
      if (approved) {
        setTimeout(() => {
          emitEvent(ownerPid, "tool.result", {
            tool: found.tool || "credential_test",
            summary: "Simulated lab verification completed cleanly (no network traffic sent)",
          }, found.run_id || "");
        }, 650);
      }
      return jsonResponse({ ok: true, approval: found });
    }

    // Reports & export
    if ((m = pathname.match(/^\/api\/report\/([^/]+)$/)) && method === "GET") {
      const rid = decodeURIComponent(m[1]);
      if (params.get("format") === "md") {
        const md = db.reportsMd[rid];
        if (!md) return textResponse("", "text/plain; charset=utf-8", 404);
        return textResponse(md, "text/markdown; charset=utf-8");
      }
      const html = db.reportsHtml[rid];
      if (!html) return textResponse("", "text/plain; charset=utf-8", 404);
      return textResponse(html, "text/html; charset=utf-8");
    }
    if ((m = pathname.match(/^\/api\/export\/([^/]+)$/)) && method === "GET") {
      const pid = decodeURIComponent(m[1]);
      return jsonResponse({
        demo: true,
        project: db.details[pid] ? db.details[pid].project : null,
        graph: db.graphs[pid] || null,
        coverage: db.coverages[pid] || null,
      });
    }

    return jsonResponse({ error: "not_found", message: `unknown demo route: ${method} ${pathname}` }, 404);
  };

  // Subtle, dismissible localized Demo Pill (pure DOM, zero innerHTML)
  function mountDemoPill() {
    if (document.getElementById("ax-gh-demo-pill")) return;
    const style = document.createElement("style");
    style.textContent = [
      "#ax-gh-demo-pill{position:fixed;bottom:14px;left:50%;transform:translateX(-50%);z-index:1200;",
      "display:inline-flex;align-items:center;gap:8px;padding:6px 14px;border-radius:999px;",
      "background:rgba(23,38,62,.92);color:#f8fafc;font-size:12px;font-weight:600;",
      "border:1px solid rgba(56,189,248,.35);box-shadow:0 8px 24px rgba(15,29,52,.24);backdrop-filter:blur(8px);max-width:92vw;}",
      "#ax-gh-demo-pill a{color:#7dd3fc;text-decoration:none;font-weight:700;white-space:nowrap;}",
      "#ax-gh-demo-pill a:hover{text-decoration:underline;}",
      "#ax-gh-demo-pill button{background:none;border:0;color:rgba(248,250,252,.8);cursor:pointer;",
      "font-size:15px;line-height:1;padding:0 2px;margin-left:2px;}",
      "#ax-gh-demo-pill button:hover{color:#fff;}",
    ].join("");
    document.head.appendChild(style);

    const pill = document.createElement("div");
    pill.id = "ax-gh-demo-pill";
    pill.setAttribute("role", "status");

    const label = document.createElement("span");
    const link = document.createElement("a");
    link.href = "https://github.com/01NGVI-QINGYI/ARIA-X";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "GitHub ↗";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Dismiss demo banner");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => pill.remove());

    const COPY = {
      "zh-CN": "ARIA-X v0.9.0 在线交互演示 · 纯浏览器合成数据（体验实时运行、竞态/重放/IDOR 证据、审批与图谱缩放）",
      ja: "ARIA-X v0.9.0 オンライン対話デモ · ブラウザ完結の合成データ（実行・承認・競合/リプレイ証拠・グラフ操作）",
      en: "ARIA-X v0.9.0 Interactive Browser Demo · Synthetic Lab Data (Start Run, Race/Replay/IDOR, Approvals & Graph)",
    };

    function syncCopy() {
      const lang = document.documentElement.lang || "en";
      label.textContent = COPY[lang] || (lang.startsWith("zh") ? COPY["zh-CN"] : (lang.startsWith("ja") ? COPY.ja : COPY.en));
    }

    pill.appendChild(label);
    pill.appendChild(link);
    pill.appendChild(closeBtn);
    document.body.appendChild(pill);
    syncCopy();

    const obs = new MutationObserver(syncCopy);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountDemoPill, { once: true });
  } else {
    mountDemoPill();
  }
})();
