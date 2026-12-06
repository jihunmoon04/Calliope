// The viewer's AI commentary job client and status text (local web app) under node.
"use strict";
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const [html] = process.argv.slice(2);
const source = fs.readFileSync(html, "utf8");
const script = source.slice(source.indexOf("<script>") + 8, source.lastIndexOf("</script>"));
const context = { console };
vm.createContext(context);
vm.runInContext(script, context);
const V = context.CalliopeViewer;

const calls = [];
const fetchFn = (url, init = {}) => {
  calls.push({ url, method: init.method || "GET", init });
  return Promise.resolve({
    ok: true,
    status: 200,
    text: () => Promise.resolve(JSON.stringify({ state: "queued" })),
  });
};

const ID = "b".repeat(64);

(async () => {
  const client = V.serverClient(fetchFn);
  await client.commentaryJob(ID);
  await client.startCommentary(ID);
  await client.cancelCommentary(ID);

  for (const c of calls) {
    assert.ok(!c.url.startsWith("/") && !/^[a-z]+:/i.test(c.url), c.url);
  }
  assert.deepStrictEqual(
    calls.map((c) => `${c.method} ${c.url}`),
    [
      `GET api/games/${ID}/commentary/job`,
      `POST api/games/${ID}/commentary`,
      `POST api/games/${ID}/commentary/cancel`,
    ],
  );
  assert.strictEqual(calls[1].init.headers["Content-Type"], "application/json");
  assert.strictEqual(calls[1].init.body, "{}");

  const texts = [
    null,
    { state: "idle", available: false },
    { state: "queued", queue_position: 1 },
    { state: "queued", queue_position: 3 },
    { state: "running", phase: "starting", accepted: 0, cost: 0 },
    { state: "running", phase: "tier2", current_ply: 14, tier2: { done: 1, total: 3 }, accepted: 1, cost: 0.04 },
    { state: "running", phase: "tier1", current_ply: 22, tier1: { done: 2, total: 5 }, accepted: 3, cost: 0.09 },
    { state: "running", phase: "finishing", accepted: 5, cost: 0.12 },
    { state: "running", cancelling: true, accepted: 2, cost: 0.05 },
    { state: "done", accepted: 6, cost: 0.14, end_reason: "done" },
    { state: "done", accepted: 4, cost: 1.0, end_reason: "cost" },
    { state: "done", accepted: 0, cost: 0.0, end_reason: "no_plies" },
    { state: "cancelled", accepted: 2, cost: 0.06 },
    { state: "failed", error: "API error" },
  ].map(V.commentaryJobText);

  // Browser-mode check: pollCommentaryJob retries transient 5xx/network errors and renderAiControls
  // updates status/buttons without wiping #ai-body DOM state.
  const dom = await runBrowserPollCheck();
  const raceAndTier0 = await runTier0AndRaceCheck();
  const cancelRace = await runCancelRaceCheck();
  const regenOverlap = await runRegenOverlapCheck();
  const review5 = await runReview5Checks();
  const review6 = await runReview6Checks();

  console.log(JSON.stringify({ urls: calls.map((c) => `${c.method} ${c.url}`), texts, dom, raceAndTier0, cancelRace, regenOverlap, review5, review6 }));

async function runBrowserPollCheck() {
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const nodes = new Map();
  const getNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeNode(id));
    return nodes.get(id);
  };
  let bodyWrites = 0;
  const aiBodyEl = makeNode("ai-body");
  Object.defineProperty(aiBodyEl, "innerHTML", {
    get() { return this._html; },
    set(v) { bodyWrites += 1; this._html = String(v); },
  });
  const aiActionsEl = makeNode("ai-actions");
  const aiJobWrapEl = makeNode("ai-job-wrap");
  const aiEl = makeNode("ai");
  aiEl.querySelector = (sel) => {
    if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
    if (sel === ".ai-actions") return aiActionsEl;
    return null;
  };
  nodes.set("ai", aiEl);
  nodes.set("ai-body", aiBodyEl);
  nodes.set("ai-job-wrap", aiJobWrapEl);

  const delays = [];
  const requested = [];
  let jobPollCalls = 0;
  let retryWrapHtml = "";
  let retryBodyWrites = 0;
  let sentinelDuringPoll = false;
  let clearedErrorWrapHtml = "";

  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };

  let doneResolve;
  const donePromise = new Promise((resolve) => { doneResolve = resolve; });

  const jobReplies = [
    () => ({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, state: "running", phase: "tier2", current_ply: 4, tier2: { done: 0, total: 1 }, tier1: { done: 0, total: 0 }, accepted: 0, cost: 0.01 })) }),
    () => ({ ok: false, status: 500, text: () => Promise.resolve(JSON.stringify({ error: "temporary server error" })) }),
    () => Promise.reject(new Error("network drop")),
    () => {
      retryWrapHtml = aiJobWrapEl.innerHTML;
      retryBodyWrites = bodyWrites;
      sentinelDuringPoll = aiBodyEl._sentinel === "keep-open";
      return { ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, state: "running", phase: "tier1", current_ply: 8, tier2: { done: 1, total: 1 }, tier1: { done: 1, total: 2 }, accepted: 0, cost: 0.02 })) };
    },
    () => {
      if (!clearedErrorWrapHtml) clearedErrorWrapHtml = aiJobWrapEl.innerHTML;
      return { ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, state: "done", accepted: 1, cost: 0.04, end_reason: "done" })) };
    },
  ];

  const mockFetch = (url, init = {}) => {
    const method = init.method || "GET";
    requested.push(`${method} ${url}`);
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
    }
    if (url === `api/games/${ID}/commentary/job`) {
      const idx = Math.min(jobPollCalls++, jobReplies.length - 1);
      const reply = jobReplies[idx]();
      if (idx === 0) {
        global.setTimeout(() => { aiBodyEl._sentinel = "keep-open"; }, 0);
      }
      if (idx === jobReplies.length - 1) {
        global.setTimeout(() => doneResolve(), 20);
      }
      return reply instanceof Promise ? reply : Promise.resolve(reply);
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  };

  const browserCtx = {
    console,
    URL,
    URLSearchParams,
    fetch: mockFetch,
    setTimeout: (fn, ms) => { delays.push(ms); return global.setTimeout(fn, 0); },
    clearTimeout: (t) => global.clearTimeout(t),
    location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
    history: { replaceState() {} },
    document: {
      documentElement: { dataset: {}, style: {} },
      body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
      getElementById: getNode,
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  browserCtx.document.getElementById = (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id));
  vm.createContext(browserCtx);
  vm.runInContext(script, browserCtx);
  let pollTimeout;
  try {
    await Promise.race([
      donePromise,
      new Promise((_, reject) => {
        pollTimeout = global.setTimeout(
          () => reject(new Error(`timed out waiting for commentary poll; app=${getNode("app").innerHTML}`)),
          3000,
        );
      }),
    ]);
  } finally {
    global.clearTimeout(pollTimeout);
  }

  const sentinelAfterDone = aiBodyEl._sentinel === "keep-open";
  const bodyWritesAtDone = bodyWrites;

  // Clicking #ai-refresh refreshes both commentary and commentary/job.
  const match = aiActionsEl.innerHTML.match(/id="ai-refresh"/);
  assert.ok(match, "ai-refresh button rendered");
  const refreshNode = getNode("ai-refresh");
  const beforeRefresh = requested.length;
  assert.strictEqual(typeof refreshNode.onclick, "function");
  refreshNode.onclick();
  await new Promise((r) => global.setTimeout(r, 10));
  const refreshCalls = requested.slice(beforeRefresh);

  return {
    delays,
    retryWrapHtml,
    clearedErrorWrapHtml,
    retryBodyWrites,
    bodyWritesAtDone,
    sentinelDuringPoll,
    sentinelAfterDone,
    finalWrapHtml: aiJobWrapEl.innerHTML,
    finalActionsHtml: aiActionsEl.innerHTML,
    refreshCalls,
  };
}

async function runTier0AndRaceCheck() {
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const nodes = new Map();
  const getNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeNode(id));
    return nodes.get(id);
  };
  const aiBodyEl = makeNode("ai-body");
  const aiActionsEl = makeNode("ai-actions");
  const aiJobWrapEl = makeNode("ai-job-wrap");
  const aiEl = makeNode("ai");
  aiEl.querySelector = (sel) => {
    if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
    if (sel === ".ai-actions") return aiActionsEl;
    return null;
  };
  nodes.set("ai", aiEl);
  nodes.set("ai-body", aiBodyEl);
  nodes.set("ai-job-wrap", aiJobWrapEl);

  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };

  let commentaryCalls = 0;
  let resolveStale;
  let refreshReadyResolve;
  const refreshReady = new Promise((r) => { refreshReadyResolve = r; });

  const newerRecord = {
    id: "c-new",
    stale: false,
    agent: { name: "writer" },
    propositions: [],
    sentences: [{ text: "최신 해설 본문", class: "sourced", cites: [] }],
  };
  const tier0Note = { ply: 0, text: "자동 진행 메모 테스트", source: "code" };

  const mockFetch = (url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (url === `api/games/${ID}/commentary/job`) {
      return Promise.resolve({
        ok: true,
        status: 200,
        text: () => Promise.resolve(JSON.stringify({
          available: true,
          state: "done",
          accepted: 1,
          cost: 0.02,
          end_reason: "done",
          tier0_notes: [tier0Note],
        })),
      });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      commentaryCalls += 1;
      if (commentaryCalls === 1) {
        return new Promise((resolve) => {
          resolveStale = (payload) => resolve({
            ok: true,
            status: 200,
            text: () => Promise.resolve(JSON.stringify(payload)),
          });
        });
      }
      if (commentaryCalls === 2) {
        global.setTimeout(() => refreshReadyResolve(), 10);
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
      }
      global.setTimeout(() => refreshReadyResolve(), 10);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: { 0: [newerRecord] }, judged: [] })) });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  };

  const browserCtx = {
    console,
    URL,
    URLSearchParams,
    fetch: mockFetch,
    setTimeout: (fn, ms) => global.setTimeout(fn, 0),
    clearTimeout: (t) => global.clearTimeout(t),
    location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
    history: { replaceState() {} },
    document: {
      documentElement: { dataset: {}, style: {} },
      body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
      getElementById: (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id)),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  vm.createContext(browserCtx);
  vm.runInContext(script, browserCtx);

  await new Promise((r) => global.setTimeout(r, 20));
  const refreshNode = getNode("ai-refresh");
  assert.strictEqual(typeof refreshNode.onclick, "function");

  // Refresh #1: empty commentary listing + Tier 0 note -> no "no AI commentary" placeholder.
  refreshNode.onclick();
  await refreshReady;
  const tier0OnlyHtml = aiBodyEl.innerHTML;

  // Refresh #2: fast response delivers newerRecord, then stale initial request #1 arrives late.
  let fastDoneResolve;
  const fastDone = new Promise((r) => { fastDoneResolve = r; });
  refreshReadyResolve = fastDoneResolve;
  refreshNode.onclick();
  await fastDone;
  const afterFastHtml = aiBodyEl.innerHTML;

  resolveStale({ plies: {}, judged: [] });
  await new Promise((r) => global.setTimeout(r, 15));
  const afterStaleHtml = aiBodyEl.innerHTML;

  return { tier0OnlyHtml, afterFastHtml, afterStaleHtml };
}

async function runCancelRaceCheck() {
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const nodes = new Map();
  const getNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeNode(id));
    return nodes.get(id);
  };
  const aiBodyEl = makeNode("ai-body");
  const aiActionsEl = makeNode("ai-actions");
  const aiJobWrapEl = makeNode("ai-job-wrap");
  const aiEl = makeNode("ai");
  aiEl.querySelector = (sel) => {
    if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
    if (sel === ".ai-actions") return aiActionsEl;
    return null;
  };
  nodes.set("ai", aiEl);
  nodes.set("ai-body", aiBodyEl);
  nodes.set("ai-job-wrap", aiJobWrapEl);

  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };

  let jobCalls = 0;
  let resolveCancel;
  let pollCancelledResolve;
  const pollCancelled = new Promise((r) => { pollCancelledResolve = r; });

  const mockFetch = (url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
    }
    if (url === `api/games/${ID}/commentary/job`) {
      jobCalls += 1;
      if (jobCalls === 1) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, state: "running", phase: "tier2", accepted: 0, cost: 0.01 })) });
      }
      global.setTimeout(() => pollCancelledResolve(), 10);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, state: "cancelled", accepted: 0, cost: 0.01 })) });
    }
    if (method === "POST" && url === `api/games/${ID}/commentary/cancel`) {
      return new Promise((resolve) => {
        resolveCancel = (payload) => resolve({
          ok: true,
          status: 200,
          text: () => Promise.resolve(JSON.stringify(payload)),
        });
      });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  };

  const browserCtx = {
    console,
    URL,
    URLSearchParams,
    fetch: mockFetch,
    setTimeout: (fn, ms) => global.setTimeout(fn, 0),
    clearTimeout: (t) => global.clearTimeout(t),
    location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
    history: { replaceState() {} },
    document: {
      documentElement: { dataset: {}, style: {} },
      body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
      getElementById: (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id)),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  vm.createContext(browserCtx);
  vm.runInContext(script, browserCtx);

  await new Promise((r) => global.setTimeout(r, 15));
  const cancelBtn = getNode("ai-cancel");
  assert.strictEqual(typeof cancelBtn.onclick, "function");
  cancelBtn.onclick();  // leaves POST /commentary/cancel in flight

  await pollCancelled;  // poll reaches terminal "cancelled" state first
  resolveCancel({ available: true, state: "running", cancelling: true, accepted: 0, cost: 0.01 });
  await new Promise((r) => global.setTimeout(r, 15));

  return {
    stateAfterLateCancel: aiActionsEl.innerHTML.includes('id="ai-generate"') ? "cancelled" : "running",
    wrapHtml: aiJobWrapEl.innerHTML,
  };
}

async function runRegenOverlapCheck() {
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const nodes = new Map();
  const getNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeNode(id));
    return nodes.get(id);
  };
  const aiBodyEl = makeNode("ai-body");
  const aiActionsEl = makeNode("ai-actions");
  const aiJobWrapEl = makeNode("ai-job-wrap");
  const aiEl = makeNode("ai");
  aiEl.querySelector = (sel) => {
    if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
    if (sel === ".ai-actions") return aiActionsEl;
    return null;
  };
  nodes.set("ai", aiEl);
  nodes.set("ai-body", aiBodyEl);
  nodes.set("ai-job-wrap", aiJobWrapEl);

  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };

  let jobCalls = 0;
  let resolveRun1Job;
  let resolveStartRun2;
  let polledRun2Resolve;
  const polledRun2Promise = new Promise((r) => { polledRun2Resolve = r; });

  const mockFetch = (url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
    }
    if (url === `api/games/${ID}/commentary/job`) {
      jobCalls += 1;
      if (jobCalls === 1) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "run-1", state: "done", accepted: 1, cost: 0.01, end_reason: "done" })) });
      }
      if (jobCalls === 2) {
        // Overlapping slow refresh still carrying run-1's done state
        return new Promise((resolve) => {
          resolveRun1Job = () => resolve({
            ok: true,
            status: 200,
            text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "run-1", state: "done", accepted: 1, cost: 0.01, end_reason: "done" })),
          });
        });
      }
      // Subsequent poll observes run-2!
      global.setTimeout(() => polledRun2Resolve(), 10);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "run-2", state: "done", accepted: 2, cost: 0.05, end_reason: "done" })) });
    }
    if (method === "POST" && url === `api/games/${ID}/commentary`) {
      return new Promise((resolve) => {
        resolveStartRun2 = () => resolve({
          ok: true,
          status: 202,
          text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "run-2", state: "queued", queue_position: 1, accepted: 0, cost: 0.0 })),
        });
      });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  };

  const browserCtx = {
    console,
    URL,
    URLSearchParams,
    fetch: mockFetch,
    setTimeout: (fn, ms) => global.setTimeout(fn, 0),
    clearTimeout: (t) => global.clearTimeout(t),
    location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
    history: { replaceState() {} },
    document: {
      documentElement: { dataset: {}, style: {} },
      body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
      getElementById: (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id)),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  vm.createContext(browserCtx);
  vm.runInContext(script, browserCtx);

  await new Promise((r) => global.setTimeout(r, 15));
  const refreshBtn = getNode("ai-refresh");
  const genBtn = getNode("ai-generate");
  assert.strictEqual(typeof refreshBtn.onclick, "function");
  assert.strictEqual(typeof genBtn.onclick, "function");

  // Trigger refresh (slow run-1 done) and regeneration (start run-2 queued) concurrently.
  refreshBtn.onclick();
  genBtn.onclick();

  // Delayed refresh of run-1 resolves BEFORE run-2's POST resolves.
  resolveRun1Job();
  await new Promise((r) => global.setTimeout(r, 5));
  resolveStartRun2();

  for (let i = 0; i < 6; i += 1) await Promise.resolve();
  const hasCancelButton = aiActionsEl.innerHTML.includes('id="ai-cancel"');
  const wrapHtml = aiJobWrapEl.innerHTML;
  await polledRun2Promise;

  return { hasCancelButton, wrapHtml, polledRun2: jobCalls >= 3 };
}

async function runReview5Checks() {
  // 1. cancelCommentary(id, runId) includes run_id in JSON body
  const cancelCalls = [];
  const cancelClient = V.serverClient((url, init = {}) => {
    cancelCalls.push({ url, body: JSON.parse(init.body || "{}") });
    return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve("{}") });
  });
  await cancelClient.cancelCommentary(ID, "run-9");
  const cancelBody = cancelCalls[0].body;

  // 2. Failed GET /commentary during poll does not advance loadedAccepted, so next poll retries;
  // 3. Failed startCommentary overlapping Refresh still re-enables #ai-generate.
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const nodes = new Map();
  const getNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeNode(id));
    return nodes.get(id);
  };
  const aiBodyEl = makeNode("ai-body");
  const aiActionsEl = makeNode("ai-actions");
  const aiJobWrapEl = makeNode("ai-job-wrap");
  const aiEl = makeNode("ai");
  aiEl.querySelector = (sel) => {
    if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
    if (sel === ".ai-actions") return aiActionsEl;
    return null;
  };
  nodes.set("ai", aiEl);
  nodes.set("ai-body", aiBodyEl);
  nodes.set("ai-job-wrap", aiJobWrapEl);

  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };
  const retriedRecord = {
    id: "c-retry",
    stale: false,
    agent: { name: "writer" },
    propositions: [],
    sentences: [{ text: "재시도된 해설", class: "sourced", cites: [] }],
  };

  let commentaryGetCalls = 0;
  let jobGetCalls = 0;
  let pollFinishedResolve;
  const pollFinished = new Promise((r) => { pollFinishedResolve = r; });
  let resolveFailedStart;
  let resolveRefreshJob;

  const mockFetch = (url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      commentaryGetCalls += 1;
      if (commentaryGetCalls === 2) {
        return Promise.resolve({ ok: false, status: 500, text: () => Promise.resolve(JSON.stringify({ error: "transient" })) });
      }
      if (commentaryGetCalls >= 3) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: { 0: [retriedRecord] }, judged: [] })) });
      }
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary/job`) {
      jobGetCalls += 1;
      if (jobGetCalls === 1) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r1", state: "running", phase: "tier2", accepted: 0, cost: 0.01 })) });
      }
      if (jobGetCalls === 2) {
        // accepted rises to 1, triggering GET /commentary #2 which fails!
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r1", state: "running", phase: "tier1", accepted: 1, cost: 0.02 })) });
      }
      if (jobGetCalls === 3) {
        // accepted is STILL 1 (unchanged), yet GET /commentary MUST retry (#3 succeeds)!
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r1", state: "running", phase: "finishing", accepted: 1, cost: 0.03 })) });
      }
      if (jobGetCalls === 4) {
        global.setTimeout(() => pollFinishedResolve(), 10);
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r1", state: "done", accepted: 1, cost: 0.03, end_reason: "done" })) });
      }
      // Subsequent Refresh job status during failed start overlap: fails cleanly so start catch decides button state.
      return new Promise((resolve) => {
        resolveRefreshJob = () => resolve({ ok: false, status: 503, text: () => Promise.resolve("{}") });
      });
    }
    if (method === "POST" && url === `api/games/${ID}/commentary`) {
      return new Promise((resolve) => {
        resolveFailedStart = () => resolve({ ok: false, status: 503, text: () => Promise.resolve(JSON.stringify({ error: "busy" })) });
      });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  };

  const browserCtx = {
    console,
    URL,
    URLSearchParams,
    fetch: mockFetch,
    setTimeout: (fn, ms) => global.setTimeout(fn, 0),
    clearTimeout: (t) => global.clearTimeout(t),
    location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
    history: { replaceState() {} },
    document: {
      documentElement: { dataset: {}, style: {} },
      body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
      getElementById: (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id)),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  vm.createContext(browserCtx);
  vm.runInContext(script, browserCtx);

  await pollFinished;
  const commentaryRetried = commentaryGetCalls >= 3;
  const bodyAfterRetry = aiBodyEl.innerHTML;

  // Trigger startCommentary (fails) overlapped by Refresh (advances aiJobSeq).
  const genBtn = getNode("ai-generate");
  const refreshBtn = getNode("ai-refresh");
  assert.strictEqual(typeof genBtn.onclick, "function");
  assert.strictEqual(typeof refreshBtn.onclick, "function");
  genBtn.onclick();
  refreshBtn.onclick();
  await new Promise((r) => global.setTimeout(r, 5));
  resolveRefreshJob();
  resolveFailedStart();
  await new Promise((r) => global.setTimeout(r, 15));

  const genTagMatch = aiActionsEl.innerHTML.match(/<button id="ai-generate"[^>]*>/);
  const generateReenabledAfterOverlap = !!(genTagMatch && !genTagMatch[0].includes("disabled"));

  return {
    cancelBody,
    commentaryRetried,
    bodyAfterRetry,
    generateReenabledAfterOverlap,
  };
}

async function runReview6Checks() {
  const makeNode = (id) => ({
    id,
    _html: "",
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    className: "",
    classList: { add() {}, remove() {}, toggle() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    scrollIntoView() {},
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
  });
  const emptyCounts = () => ({ grades: {}, labels: {}, inconclusive: 0 });
  const docObj = {
    schema: "calliope_result_v1",
    provenance: null,
    grading: null,
    game: {
      headers: { white: "Alice", black: "Bob" },
      start_fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
      moves: [],
    },
    plies: [],
    summary: { white: emptyCounts(), black: emptyCounts() },
  };
  const makeCtx = (mockFetch) => {
    const nodes = new Map();
    const getNode = (id) => {
      if (!nodes.has(id)) nodes.set(id, makeNode(id));
      return nodes.get(id);
    };
    const aiBodyEl = makeNode("ai-body");
    const aiActionsEl = makeNode("ai-actions");
    const aiJobWrapEl = makeNode("ai-job-wrap");
    const aiEl = makeNode("ai");
    aiEl.querySelector = (sel) => {
      if (sel === "#ai-body") return aiEl._html.includes('id="ai-body"') ? aiBodyEl : null;
      if (sel === ".ai-actions") return aiActionsEl;
      return null;
    };
    nodes.set("ai", aiEl);
    nodes.set("ai-body", aiBodyEl);
    nodes.set("ai-job-wrap", aiJobWrapEl);
    const ctx = {
      console,
      URL,
      URLSearchParams,
      fetch: mockFetch,
      setTimeout: (fn, ms) => global.setTimeout(fn, 0),
      clearTimeout: (t) => global.clearTimeout(t),
      location: { protocol: "http:", pathname: "/", search: `?game=${ID}`, href: `http://127.0.0.1/?game=${ID}`, hash: "" },
      history: { replaceState() {} },
      document: {
        documentElement: { dataset: {}, style: {} },
        body: { classList: { add() {}, remove() {}, toggle() {} }, getBoundingClientRect: () => ({ width: 400, height: 400 }) },
        getElementById: (id) => (id === "calliope-doc" || id === "calliope-app" ? null : getNode(id)),
        querySelector: () => null,
        querySelectorAll: () => [],
        addEventListener() {},
      },
    };
    vm.createContext(ctx);
    vm.runInContext(script, ctx);
    return { getNode, aiBodyEl, aiActionsEl, aiJobWrapEl };
  };

  // (a) Stopping poll after repeated 5xx then clicking Cancel resumes polling until "cancelled".
  let jobCallsA = 0;
  let stoppedResolve;
  const pollStopped = new Promise((r) => { stoppedResolve = r; });
  let cancelledResolve;
  const resumedCancelled = new Promise((r) => { cancelledResolve = r; });

  const uiA = makeCtx((url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ plies: {}, judged: [] })) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary/job`) {
      jobCallsA += 1;
      if (jobCallsA === 1) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-stop", state: "running", phase: "tier2", accepted: 0, cost: 0.01 })) });
      }
      if (jobCallsA <= 6) {
        if (jobCallsA === 6) global.setTimeout(() => stoppedResolve(), 5);
        return Promise.resolve({ ok: false, status: 500, text: () => Promise.resolve(JSON.stringify({ error: "temporary outage" })) });
      }
      global.setTimeout(() => cancelledResolve(), 5);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-stop", state: "cancelled", end_reason: "cancelled", accepted: 0, cost: 0.01 })) });
    }
    if (method === "POST" && url === `api/games/${ID}/commentary/cancel`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-stop", state: "running", cancelling: true, accepted: 0, cost: 0.01 })) });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  });

  await pollStopped;
  const cancelBtn = uiA.getNode("ai-cancel");
  assert.strictEqual(typeof cancelBtn.onclick, "function");
  cancelBtn.onclick();
  await resumedCancelled;
  await new Promise((r) => global.setTimeout(r, 10));

  // (b) Reopening running game where initial GET /commentary finished empty before GET /commentary/job
  // reported accepted=1 still fetches the missed submission on poll #1 without refetching on poll #2.
  const missedRecord = {
    id: "c-missed",
    stale: false,
    agent: { name: "writer" },
    propositions: [],
    sentences: [{ text: "재접속 누락 해설", class: "sourced", cites: [] }],
  };
  let commCallsB = 0;
  let jobCallsB = 0;
  let resolveInitialJobB;
  let doneBResolve;
  const doneB = new Promise((r) => { doneBResolve = r; });

  const uiB = makeCtx((url, init = {}) => {
    const method = init.method || "GET";
    if (url === `api/games/${ID}`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ id: ID, state: "done", game: { white: "Alice", black: "Bob" } })) });
    }
    if (url === `api/games/${ID}/result`) {
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(docObj)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary`) {
      commCallsB += 1;
      const body = commCallsB === 1 ? { plies: {}, judged: [] } : { plies: { 0: [missedRecord] }, judged: [] };
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify(body)) });
    }
    if (method === "GET" && url === `api/games/${ID}/commentary/job`) {
      jobCallsB += 1;
      if (jobCallsB === 1) {
        return new Promise((resolve) => {
          resolveInitialJobB = () => resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-reopen", state: "running", phase: "tier1", accepted: 1, cost: 0.02 })) });
        });
      }
      if (jobCallsB === 2) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-reopen", state: "running", phase: "tier1", accepted: 1, cost: 0.03 })) });
      }
      if (jobCallsB === 3) {
        return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-reopen", state: "running", phase: "finishing", accepted: 1, cost: 0.03 })) });
      }
      global.setTimeout(() => doneBResolve(), 5);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(JSON.stringify({ available: true, run_id: "r-reopen", state: "done", accepted: 1, cost: 0.03, end_reason: "done" })) });
    }
    return Promise.resolve({ ok: false, status: 404, text: () => Promise.resolve("{}") });
  });

  await new Promise((r) => global.setTimeout(r, 10));
  resolveInitialJobB();
  await doneB;
  await new Promise((r) => global.setTimeout(r, 10));

  return {
    resumedJobCalls: jobCallsA,
    cancelRestoredGenerate: uiA.aiActionsEl.innerHTML.includes('id="ai-generate"'),
    cancelWrapHtml: uiA.aiJobWrapEl.innerHTML,
    reopenCommentaryCalls: commCallsB,
    reopenBodyHtml: uiB.aiBodyEl.innerHTML,
  };
}
})().catch((err) => {
  console.error(err.stack || err);
  process.exit(1);
});
