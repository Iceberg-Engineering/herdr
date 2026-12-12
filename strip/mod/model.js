// Pure view model for the strip. No host imports.
export const WIDE = 220;
export const NARROW = 120;
export const GAP = 8;
export const REMOTE_MAX_AGE = 10 * 60 * 1000;

const PHASES = ["planning", "building", "checking", "done"];
// Row order inside a column: the ones that need attention first.
const ROW_RANK = { needs: 0, failed: 1, waiting: 2, working: 3 };
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const str = (v) => (typeof v === "string" ? v : "");
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function fmtTokens(n) {
  n = num(n);
  if (n === null) return "–";
  if (n < 1000) return String(Math.round(n));
  if (n < 999950) return (n / 1000).toFixed(1) + "k";
  return (n / 1e6).toFixed(1) + "M";
}

export function fmtTime(ms) {
  ms = num(ms);
  if (ms === null || ms < 0) return "–";
  const s = Math.floor(ms / 1000);
  if (s < 60) return s + "s";
  const m = Math.floor(s / 60);
  if (m < 60) return m + "m";
  return Math.floor(m / 60) + "h " + String(m % 60).padStart(2, "0") + "m";
}

export function phaseIndex(phase) {
  if (phase === "stopped") return "stopped";
  const i = PHASES.indexOf(phase);
  return i < 0 ? null : i + 1;
}

export function isHere(repo, folders) {
  if (typeof repo !== "string" || !repo || !Array.isArray(folders)) return false;
  const r = repo.replace(/\/+$/, "");
  if (!r) return false;
  return folders.some((f) => {
    if (typeof f !== "string") return false;
    const p = f.replace(/\/+$/, "");
    return p === r || p.startsWith(r + "/");
  });
}

export function layoutColumns(columns, width) {
  const cols = Array.isArray(columns) ? columns : [];
  const w = num(width) ?? 0;
  const ordered = [...cols.filter((c) => c.wide), ...cols.filter((c) => !c.wide)];
  const out = [];
  let x = 0;
  for (const c of ordered) {
    const cw = c.wide ? WIDE : NARROW;
    out.push({ ...c, x, w: cw });
    x += cw + GAP;
  }
  const lastEnd = out.length ? x - GAP : 0;
  return { columns: out, overflow: lastEnd > w };
}

function buildRows(t, needs, now) {
  const members = Array.isArray(t.members) ? t.members : [];
  const rows = [];
  for (const m of members) {
    if (!isObj(m)) continue;
    const status = m.status;
    const isNeeds = !!needs && needs.member !== "" && (needs.member === m.id || needs.member === m.name);
    // idle and done are hidden, unless the team is waiting on this member
    if (!isNeeds && status !== "working" && status !== "waiting" && status !== "failed") continue;
    const name = str(m.name) || str(m.id);
    const started = num(m.started);
    rows.push({
      name, role: str(m.role),
      text: (isNeeds && needs.question) || str(m.task) || str(m.step),
      time: started === null ? "–" : fmtTime(now - started),
      tokens: fmtTokens(m.tokens),
      state: status === "failed" ? "failed" : isNeeds ? "needs" : status,
    });
  }
  return rows.sort((a, b) => ROW_RANK[a.state] - ROW_RANK[b.state]); // stable
}

function buildColumn(t, owner, here, now) {
  if (!isObj(t)) return null;
  if (t.ended !== null && t.ended !== undefined) return null; // ended sessions only feed history
  const nn = isObj(t.needs_you) && (str(t.needs_you.member) !== "" || str(t.needs_you.question) !== "")
    ? { member: str(t.needs_you.member), question: str(t.needs_you.question) } : null;
  const checkObj = isObj(t.checks) ? t.checks : {};
  // check.ok: true = passed, false = failed, null = pending or unknown
  const checks = Object.entries(checkObj).map(([name, v]) => ({
    name, ok: v === "passed" ? true : v === "failed" ? false : null,
  }));
  const members = Array.isArray(t.members) ? t.members : [];
  const phase = phaseIndex(t.phase);
  const failed = checks.some((c) => c.ok === false) || phase === "stopped" ||
    members.some((m) => isObj(m) && m.status === "failed");
  const started = num(t.started);
  const project = str(t.project) || str(t.repo) || "?";
  const sid = str(t.session_id) || project;
  return {
    key: (owner ? owner + ":" : "") + sid,
    project, owner, repo: str(t.repo),
    lastEvent: num(t.last_event) ?? 0,
    wide: owner === null && (nn !== null || isHere(t.repo, here)),
    phase, needsYou: nn, failed,
    waitingOn: owner !== null && nn !== null ? owner : null,
    feature: str(t.feature),
    checks,
    tokens: fmtTokens(t.tokens),
    time: started === null ? "–" : fmtTime(now - started),
    rows: buildRows(t, nn, now),
    x: 0, w: 0,
  };
}

function teamsOf(status) {
  return isObj(status) && Array.isArray(status.teams) ? status.teams : [];
}

export function buildView(status, remote, here, now, width) {
  try {
    const folders = isObj(here) && Array.isArray(here.folders) ? here.folders : [];
    const t = num(now) ?? Date.now();
    const cols = [];
    for (const team of teamsOf(status)) {
      const c = buildColumn(team, null, folders, t);
      if (c) cols.push(c);
    }
    for (const r of Array.isArray(remote) ? remote : []) {
      if (!isObj(r) || !isObj(r.status)) continue;
      const gen = num(r.status.generated);
      if (gen === null || t - gen > REMOTE_MAX_AGE || gen - t > 60000) continue;
      const login = str(r.login) || "?";
      for (const team of teamsOf(r.status)) {
        const c = buildColumn(team, login, folders, t);
        if (c) cols.push(c);
      }
    }
    cols.sort((a, b) => b.lastEvent - a.lastEvent);
    const laid = layoutColumns(cols, width);
    return { empty: cols.length === 0, columns: laid.columns, overflow: laid.overflow };
  } catch {
    return { empty: true, columns: [], overflow: false };
  }
}

// Parse status/remote file text.
//   null      the file is absent: no data (the recorder writes atomically).
//   undefined the read itself threw: keep lastGood.
//   invalid or non-object JSON: keep lastGood.
export function parseStatus(text, lastGood) {
  if (text === null) return null;
  if (text === undefined) return lastGood;
  try {
    const v = JSON.parse(text);
    return isObj(v) ? v : lastGood;
  } catch {
    return lastGood;
  }
}

// Whether a team.toml's text turns sharing on: `share_status = true` exactly
// (the helper re-reads it with a real TOML parser before sharing anything).
export function sharesStatus(text) {
  return typeof text === "string" && /^[ \t]*share_status[ \t]*=[ \t]*true[ \t]*(#.*)?$/m.test(text);
}

// Whether the share helper should run: others' status files exist, a local team
// opted in, or share-state.json records a repo or a pushed login (so an opt-out
// still gets to delete our ref).
export function shouldShare(remoteCount, shareStateText, tomlFlags) {
  if (remoteCount > 0) return true;
  if (Array.isArray(tomlFlags) && tomlFlags.some((f) => f === true)) return true;
  let st = null;
  try { st = JSON.parse(shareStateText); } catch { return false; }
  if (st === null || typeof st !== "object" || Array.isArray(st)) return false;
  const has = (v) => v !== null && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length > 0;
  if (has(st.repos)) return true;
  if (has(st.pushed)) {
    return Object.values(st.pushed).some((p) => p !== null && typeof p === "object"
      && (typeof p.login === "string" && p.login !== "" || Array.isArray(p.retire) && p.retire.length > 0));
  }
  return false;
}

// The "sharing paused" note's tooltip from share-error.txt, else null.
export function shareNote(text) {
  if (typeof text !== "string") return null;
  const line = text.split("\n").map((l) => l.trim()).find((l) => l !== "");
  return line ? line : null;
}

// Live folders of the terminals in the shown space: the focused space, else
// the active one; panes whose tab belongs to that space.
export function hereFolders(spaces, panes, focused) {
  const sp = Array.isArray(spaces) ? spaces : [];
  const id = isObj(focused) && typeof focused.space === "string" ? focused.space
    : (sp.find((s) => s && s.active) || {}).id;
  const space = sp.find((s) => s && s.id === id);
  if (!space || !Array.isArray(space.tabs) || !Array.isArray(panes)) return [];
  const tabs = new Set(space.tabs.map((t) => t && t.id));
  const out = [];
  for (const p of panes) {
    if (p && tabs.has(p.tab) && typeof p.cwd === "string" && p.cwd && !out.includes(p.cwd)) out.push(p.cwd);
  }
  return out;
}

// ---- Detail panel -------------------------------------------------------

const PHASE_LABELS = ["plan", "build", "check", "done"];
const CHECK_TEXT = { passed: "✓", failed: "✗" };
const RECENT_MAX = 5;
// Runners named in the Model column when a member has no model.
const RUNNERS = ["codex", "claude", "copilot", "antigravity"];

function clock(ms) {
  if (ms === null) return "–";
  const d = new Date(ms);
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

// ---- Output: PRs, pushed branches, commits and published pages ----------

const OUTPUT_KINDS = { pr: "PR", branch: "branch", commit: "commit", page: "page" };
const OUTPUTS_MAX = 30;
// The only links the panel opens (with xdg-open): GitHub and claude.ai pages.
const SAFE_URL = /^https:\/\/(?:github\.com|claude\.ai)\/[A-Za-z0-9._~\/#%?=&+:@!$,;-]+$/;

// url when the panel may open it, else null.
export function safeUrl(url) {
  return typeof url === "string" && url.length <= 500 && SAFE_URL.test(url) ? url : null;
}

function outputRows(list) {
  return (Array.isArray(list) ? list : [])
    .filter((o) => isObj(o) && OUTPUT_KINDS[o.kind] && str(o.label) !== "")
    .slice(0, OUTPUTS_MAX)
    .map((o) => ({ kind: OUTPUT_KINDS[o.kind], label: str(o.label), url: safeUrl(o.url), by: str(o.by),
      time: num(o.t) === null ? "–" : clock(o.t) }));
}

// The transcript path a member's feed can read, else null (Copilot, remote runners).
export function feedPath(v) {
  return typeof v === "string" && v !== "" ? v : null;
}

const FEED_KINDS = ["read", "edit", "run", "output", "say"];

// Rows for the feed view from the helper's stdout; null when it is not a JSON list.
export function parseFeed(text) {
  let v;
  try { v = JSON.parse(text); } catch { return null; }
  if (!Array.isArray(v)) return null;
  return v.filter((e) => isObj(e) && FEED_KINDS.includes(e.kind) && typeof e.text === "string")
    .map((e) => ({ kind: e.kind, label: e.kind, text: e.text, time: num(e.t) === null ? "–" : clock(e.t) }));
}

function detailMember(m, needs, now) {
  const status = str(m.status) || "idle";
  const isNeeds = needs !== null && needs.member !== "" && (needs.member === m.id || needs.member === m.name);
  const started = num(m.started);
  const ended = num(m.ended);
  const text = isNeeds && needs.question ? 'needs you: "' + needs.question + '"'
    : str(m.task) || str(m.step) || (status === "waiting" || status === "idle" ? status : "");
  return {
    name: str(m.name) || str(m.id), role: str(m.role), transcript: feedPath(m.transcript),
    model: str(m.model) || (RUNNERS.includes(m.runner) ? m.runner : "–"),
    text,
    time: started === null ? "–" : fmtTime((ended ?? now) - started),
    tokens: fmtTokens(m.tokens),
    state: status === "failed" ? "failed" : isNeeds ? "needs" : status,
  };
}

// Everything the detail panel shows for one team. history: the status
// file's history[]; only this project's entries are kept, newest first.
export function buildDetail(team, history, now) {
  const t = isObj(team) ? team : {};
  const n = num(now) ?? Date.now();
  const needs = isObj(t.needs_you) && (str(t.needs_you.member) !== "" || str(t.needs_you.question) !== "")
    ? { member: str(t.needs_you.member), question: str(t.needs_you.question) } : null;
  const phase = phaseIndex(t.phase);
  const phases = PHASE_LABELS.map((label, i) => ({
    label,
    state: typeof phase !== "number" ? "todo" : phase === 4 || i + 1 < phase ? "done" : i + 1 === phase ? "now" : "todo",
  }));
  const started = num(t.started);
  const ended = num(t.ended);
  const parts = isObj(t.parts) && num(t.parts.total) !== null ? (num(t.parts.done) ?? 0) + "/" + t.parts.total : "–";
  const checks = Object.entries(isObj(t.checks) ? t.checks : {}).map(([name, v]) => ({
    name, ok: v === "passed" ? true : v === "failed" ? false : null, text: CHECK_TEXT[v] || "–",
  }));
  const project = str(t.project) || str(t.repo) || "?";
  const recent = (Array.isArray(history) ? history : [])
    .filter((h) => isObj(h) && str(h.project) === project)
    .sort((a, b) => (num(b.ended) ?? 0) - (num(a.ended) ?? 0))
    .slice(0, RECENT_MAX)
    .map((h) => ({ feature: str(h.feature) || "?", outcome: str(h.outcome) || "–", tokens: fmtTokens(h.tokens),
      // A finished feature keeps only what can be opened: its PRs and pages.
      outputs: outputRows(h.outputs).filter((o) => o.url && (o.kind === "PR" || o.kind === "page"))
        .map((o) => ({ kind: o.kind, label: o.label, url: o.url })) }));
  return {
    project, repo: str(t.repo),
    header: {
      phases, stopped: phase === "stopped", phase,
      startedBy: str(t.started_by) || "–", started: clock(started),
      time: started === null ? "–" : fmtTime((ended ?? n) - started),
      tokens: fmtTokens(t.tokens),
    },
    members: (Array.isArray(t.members) ? t.members : []).filter(isObj).map((m) => detailMember(m, needs, n)),
    feature: {
      name: str(t.feature), plan: str(t.plan), parts,
      branch: str(t.branch) || "–", finish: str(t.finish) || "–", checks,
    },
    outputs: outputRows(t.outputs),
    recent,
  };
}

// The raw team and its history for a column key (see buildColumn): local
// teams use session_id, remote ones "login:session_id".
export function findTeam(status, remote, key) {
  if (typeof key !== "string") return null;
  const sid = (t) => str(t.session_id) || str(t.project) || str(t.repo) || "?";
  const hist = (s) => (isObj(s) && Array.isArray(s.history) ? s.history : []);
  for (const t of teamsOf(status)) {
    if (isObj(t) && sid(t) === key) return { team: t, history: hist(status), owner: null };
  }
  for (const r of Array.isArray(remote) ? remote : []) {
    if (!isObj(r) || !isObj(r.status)) continue;
    const login = str(r.login) || "?";
    for (const t of teamsOf(r.status)) {
      if (isObj(t) && login + ":" + sid(t) === key) return { team: t, history: hist(r.status), owner: login };
    }
  }
  return null;
}

// Paths from `git worktree list --porcelain`, relative to the repo's parent.
export function parseWorktrees(stdout, repo) {
  if (typeof stdout !== "string") return [];
  const parent = str(repo).replace(/\/+$/, "").replace(/\/[^/]*$/, "");
  const out = [];
  for (const line of stdout.split("\n")) {
    if (!line.startsWith("worktree ")) continue;
    const p = line.slice(9).trim();
    if (!p) continue;
    out.push(parent && p.startsWith(parent + "/") ? p.slice(parent.length + 1) : p);
  }
  return out;
}

// Absolute path of plan inside repo, or null when it is empty, holds a NUL,
// or lands outside repo (absolute elsewhere or a ".." escape).
export function resolveUnder(repo, plan) {
  if (typeof repo !== "string" || typeof plan !== "string" || !repo.startsWith("/") || !plan) return null;
  if (repo.includes("\0") || plan.includes("\0")) return null;
  const norm = (p) => {
    const out = [];
    for (const seg of p.split("/")) {
      if (seg === "" || seg === ".") continue;
      if (seg === "..") { if (!out.length) return null; out.pop(); } else out.push(seg);
    }
    return "/" + out.join("/");
  };
  const root = norm(repo);
  if (root === null || root === "/") return null;
  const abs = norm(plan.startsWith("/") ? plan : root + "/" + plan);
  return abs !== null && abs.startsWith(root + "/") ? abs : null;
}
