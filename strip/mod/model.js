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
    if (status !== "working" && status !== "waiting" && status !== "failed") continue; // idle and done are hidden
    const name = str(m.name) || str(m.id);
    const isNeeds = needs && (needs.member === m.id || needs.member === m.name);
    const started = num(m.started);
    rows.push({
      name, role: str(m.role),
      text: str(m.task) || str(m.step),
      time: started === null ? "–" : fmtTime(now - started),
      tokens: fmtTokens(m.tokens),
      state: status === "failed" ? "failed" : isNeeds ? "needs" : status,
    });
  }
  return rows.sort((a, b) => ROW_RANK[a.state] - ROW_RANK[b.state]); // stable
}

function buildColumn(t, owner, here, now) {
  if (!isObj(t)) return null;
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
    wide: nn !== null || (owner === null && isHere(t.repo, here)),
    phase, needsYou: nn, failed,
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
