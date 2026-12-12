import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as m from "../mod/model.js";

const fx = (n) => JSON.parse(readFileSync(new URL(`../fixtures/${n}.json`, import.meta.url), "utf8"));
const NOW = 1_800_000_000_000;
const none = { folders: [] };

test("model has no host imports", () => {
  const src = readFileSync(new URL("../mod/model.js", import.meta.url), "utf8");
  assert.doesNotMatch(src, /gpui-kit|herdr/);
});

test("fmt", () => {
  assert.equal(m.fmtTokens(812), "812");
  assert.equal(m.fmtTokens(12400), "12.4k");
  assert.equal(m.fmtTokens(1234567), "1.2M");
  assert.equal(m.fmtTokens(null), "–");
  assert.equal(m.fmtTime(45000), "45s");
  assert.equal(m.fmtTime(720000), "12m");
  assert.equal(m.fmtTime(11100000), "3h 05m");
});

test("phase index", () => {
  assert.deepEqual(["planning", "building", "checking", "done"].map(m.phaseIndex), [1, 2, 3, 4]);
  assert.equal(m.phaseIndex("stopped"), "stopped");
  assert.equal(m.phaseIndex(null), null);
});

test("is here", () => {
  assert.equal(m.isHere("/a/b", ["/a/b/c"]), true);
  assert.equal(m.isHere("/a/b", ["/a/b"]), true);
  assert.equal(m.isHere("/a/b", ["/a/bc"]), false);
  assert.equal(m.isHere("/a/b", []), false);
});

test("wide rules", () => {
  const s = fx("one-team");
  assert.equal(m.buildView(s, [], none, NOW, 900).columns[0].wide, false);
  assert.equal(m.buildView(s, [], { folders: ["/home/linus/dev/herdr/sub"] }, NOW, 900).columns[0].wide, true);
  const n = m.buildView(fx("needs-you"), [], none, NOW, 900).columns[0];
  assert.equal(n.wide, true);
  assert.equal(n.needsYou.member, "dev");
  assert.equal(n.rows.find((r) => r.name === "Dana").state, "needs");
});

test("idle hidden", () => {
  const c = m.buildView(fx("one-team"), [], none, NOW, 900).columns[0];
  assert.deepEqual(c.rows.map((r) => r.name), ["Börje", "Dana"]);
  assert.equal(c.rows[1].tokens, "812");
  assert.equal(c.rows[1].time, "12m");
});

test("failed and amber", () => {
  assert.equal(m.buildView(fx("one-team"), [], none, NOW, 900).columns[0].failed, false);
  assert.equal(m.buildView(fx("needs-you"), [], none, NOW, 900).columns[0].failed, true);
  const s = fx("one-team");
  s.teams[0].phase = "stopped";
  const c = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.equal(c.failed, true);
  assert.equal(c.phase, "stopped");
  const f = fx("one-team");
  f.teams[0].members[1].status = "failed";
  const c2 = m.buildView(f, [], none, NOW, 900).columns[0];
  assert.equal(c2.failed, true);
  assert.equal(c2.rows.find((r) => r.name === "Dana").state, "failed");
});

test("remote marked and stale dropped", () => {
  const fresh = { ...fx("one-team"), generated: NOW - 60000 };
  const stale = { ...fx("one-team"), generated: NOW - 11 * 60000 };
  const v = m.buildView(null, [{ login: "ann", status: fresh }, { login: "bob", status: stale }], none, NOW, 900);
  assert.equal(v.columns.length, 1);
  assert.equal(v.columns[0].owner, "ann");
});

test("many teams layout", () => {
  const v = m.buildView(fx("many"), [], { folders: ["/home/linus/dev/proj3", "/home/linus/dev/proj7"] }, NOW, 900);
  assert.equal(v.columns.length, 10);
  assert.equal(v.overflow, true);
  assert.equal(v.columns.filter((c) => c.wide).length, 2);
  assert.ok(v.columns[0].wide && v.columns[1].wide);
  for (const c of v.columns) assert.ok(c.w >= (c.wide ? 220 : 120));
  for (let i = 1; i < v.columns.length; i++) {
    assert.ok(v.columns[i].x > v.columns[i - 1].x);
    assert.ok(v.columns[i].x >= v.columns[i - 1].x + v.columns[i - 1].w + 8);
  }
});

test("needs-you teams at narrow width stay wide", () => {
  const s = fx("needs-you");
  s.teams = [0, 1, 2, 3, 4].map((i) => ({ ...s.teams[0], session_id: "n" + i, last_event: NOW - i }));
  const v = m.buildView(s, [], none, NOW, 600);
  assert.equal(v.columns.length, 5);
  assert.ok(v.columns.every((c) => c.wide && c.w >= 220));
  assert.equal(v.overflow, true);
  for (const w of [0, NaN, "x", undefined]) assert.equal(m.buildView(s, [], none, NOW, w).columns.length, 5);
});

test("remote generated in the future or missing is dropped", () => {
  const mk = (g) => { const s = fx("one-team"); if (g !== undefined) s.generated = g; else delete s.generated; return s; };
  const r = (g) => m.buildView(null, [{ login: "a", status: mk(g) }], none, NOW, 900).columns.length;
  assert.equal(r(NOW + 120000), 0);
  assert.equal(r(NOW + 30000), 1);
  assert.equal(r(undefined), 0);
});

test("check ok is null for pending or unknown", () => {
  const s = fx("one-team");
  s.teams[0].checks = { review: "pending", lint: "weird", tests: "passed" };
  const c = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.deepEqual(c.checks.map((x) => x.ok), [null, null, true]);
  assert.equal(c.failed, false);
});

test("a failing check alone sets failed", () => {
  const s = fx("one-team");
  s.teams[0].checks = { tests: "failed" };
  const c = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.equal(c.phase, 2);
  assert.equal(c.failed, true);
});

test("rows ordered needs, failed, waiting, working", () => {
  const s = fx("one-team");
  const mk = (id, status) => ({ id, name: id, status, started: null, tokens: 0 });
  s.teams[0].members = [mk("w1", "working"), mk("wa", "waiting"), mk("f", "failed"), mk("w2", "working"), mk("n", "waiting")];
  s.teams[0].needs_you = { member: "n", question: "?" };
  const c = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.deepEqual(c.rows.map((r) => r.name), ["n", "f", "wa", "w1", "w2"]);
});

test("done member hidden", () => {
  const s = fx("one-team");
  s.teams[0].members[1].status = "done";
  const c = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.deepEqual(c.rows.map((r) => r.name), ["Börje"]);
});

test("needs-you member is a row when waiting", () => {
  const c = m.buildView(fx("needs-you"), [], none, NOW, 900).columns[0];
  assert.ok(c.rows.some((r) => r.name === "Dana" && r.state === "needs"));
});

test("null tokens and runner", () => {
  const c = m.buildView(fx("copilot"), [], none, NOW, 900).columns[0];
  assert.equal(c.tokens, "–");
  assert.ok(c.rows.every((r) => r.tokens === "–"));
  assert.ok(c.rows.some((r) => r.text === "Awaiting review"));
});

test("bad status inputs", () => {
  for (const s of [null, undefined, {}, { teams: "x" }, { teams: [null, 3, {}] }, 5, "x", { teams: [{ members: "x", checks: 4, needs_you: 7 }] }]) {
    const v = m.buildView(s, [null, { login: 1 }, { status: 3 }], null, NOW, 900);
    assert.equal(typeof v.empty, "boolean");
    assert.ok(Array.isArray(v.columns));
  }
  for (const s of [null, {}, { teams: "x" }]) assert.equal(m.buildView(s, [], none, NOW, 900).empty, true);
  assert.equal(m.buildView(fx("empty"), [], none, NOW, 900).empty, true);
  assert.throws(() => JSON.parse(readFileSync(new URL("../fixtures/half.json", import.meta.url), "utf8")));
});

test("half-written status keeps last good", () => {
  const good = { version: 1, teams: [] };
  assert.equal(m.parseStatus('{"version":1,"teams":[', good), good);
  assert.equal(m.parseStatus("", good), good);
  assert.equal(m.parseStatus("[1]", good), good);
  assert.equal(m.parseStatus("null", good), good);
  assert.deepEqual(m.parseStatus('{"version":2,"teams":[]}', good), { version: 2, teams: [] });
  assert.equal(m.parseStatus(null, good), null);
  assert.equal(m.parseStatus("{bad", null), null);
  // a read that threw (undefined) keeps the last good; an absent file (null) is empty
  assert.equal(m.parseStatus(undefined, good), good);
  assert.equal(m.parseStatus(null, good), null);
});

test("here folders", () => {
  const spaces = [
    { id: "s1", active: false, tabs: [{ id: "t1" }, { id: "t2" }] },
    { id: "s2", active: true, tabs: [{ id: "t3" }] },
  ];
  const panes = [
    { pane: "p1", terminal: "a", tab: "t1", cwd: "/r/one" },
    { pane: "p2", terminal: "b", tab: "t3", cwd: "/r/two" },
    { pane: "p3", terminal: "c", tab: "t3", cwd: "/r/two/sub" },
    { pane: "p4", terminal: null, mod: "x", tab: "t3", cwd: null },
    { pane: "p5", terminal: "d", tab: "t3", cwd: "/r/two" },
  ];
  assert.deepEqual(m.hereFolders(spaces, panes, { space: "s1", tab: "t1" }), ["/r/one"]);
  assert.deepEqual(m.hereFolders(spaces, panes, null), ["/r/two", "/r/two/sub"]);
  assert.deepEqual(m.hereFolders([], [], null), []);
  assert.deepEqual(m.hereFolders(null, null, null), []);
  assert.deepEqual(m.hereFolders(spaces, panes, { space: "zz" }), []);
});

test("test_detail_members_include_idle", () => {
  const s = fx("one-team");
  const d = m.buildDetail(s.teams[0], s.history, NOW);
  assert.deepEqual(d.members.map((r) => r.name), ["Börje", "Dana", "Quinn"]);
  const q = d.members[2];
  assert.equal(q.state, "idle");
  assert.equal(q.role, "tester");
  assert.equal(q.model, "–"); // host runner, no model
  assert.equal(q.time, "–");
  assert.equal(q.text, "idle");
  assert.equal(d.members[1].text, "Write model");
  assert.equal(d.members[1].time, "12m");
  assert.equal(d.members[1].tokens, "812");
  assert.deepEqual(d.header.phases.map((p) => p.label), ["plan", "build", "check", "done"]);
  assert.deepEqual(d.header.phases.map((p) => p.state), ["done", "now", "todo", "todo"]);
  assert.equal(d.header.startedBy, "linus");
  assert.equal(d.header.time, "1h 00m");
  assert.equal(d.header.tokens, "45.0k");
  assert.match(d.header.started, /^\d\d:\d\d$/);
  assert.equal(d.feature.plan, "docs/plans/p.md");
  assert.equal(d.feature.parts, "2/4");
  assert.equal(d.feature.branch, "main");
  assert.equal(d.feature.finish, "–");
  assert.deepEqual(d.feature.checks.map((c) => c.name + " " + c.text), ["review –", "tests ✓"]);
});

test("detail model falls back to runner then dash", () => {
  const t = { members: [
    { id: "a", name: "A", model: "opus", runner: "host", status: "idle" },
    { id: "b", name: "B", model: null, runner: "codex", status: "idle" },
    { id: "c", name: "C", status: "idle" },
    { id: "d", name: "D", model: null, runner: "host", status: "idle" },
    { id: "e", name: "E", runner: "antigravity", status: "idle" },
    { id: "f", name: "F", runner: "weird", status: "idle" }] };
  assert.deepEqual(m.buildDetail(t, [], NOW).members.map((r) => r.model), ["opus", "codex", "–", "–", "antigravity", "–"]);
});

test("test_detail_needs_you_question", () => {
  const s = fx("needs-you");
  const d = m.buildDetail(s.teams[0], s.history, NOW);
  const dana = d.members.find((r) => r.name === "Dana");
  assert.equal(dana.state, "needs");
  assert.equal(dana.text, 'needs you: "Ship with the failing lint?"');
  const b = d.members.find((r) => r.name === "Börje");
  assert.equal(b.state, "waiting");
  assert.equal(d.header.phases[2].state, "now");
  assert.deepEqual(d.feature.checks.map((c) => c.ok), [false, true]);
});

test("test_detail_recent_filters_project", () => {
  const s = fx("one-team");
  const hist = [
    { project: "herdr", feature: "Old", outcome: "done", tokens: 120000, ended: 1799913600000 },
    { project: "other", feature: "Else", outcome: "merged", tokens: 5, ended: 1799913600001 },
    { project: "herdr", feature: "Newer", outcome: "stopped", tokens: 90000, ended: 1799950000000 },
    "junk", null];
  const d = m.buildDetail(s.teams[0], hist, NOW);
  assert.deepEqual(d.recent, [
    { feature: "Newer", outcome: "stopped", tokens: "90.0k", outputs: [] },
    { feature: "Old", outcome: "done", tokens: "120.0k", outputs: [] }]);
});

test("detail bad input", () => {
  const d = m.buildDetail(null, null, NOW);
  assert.deepEqual(d.members, []);
  assert.deepEqual(d.recent, []);
  assert.equal(d.header.time, "–");
});

test("find team by column key", () => {
  const s = fx("one-team");
  const remote = [{ login: "kim", status: { generated: NOW, teams: [{ session_id: "r1", project: "far" }],
    history: [{ project: "far", feature: "f", outcome: "merged", tokens: 1 }] } }];
  const local = m.findTeam(s, remote, "s0");
  assert.equal(local.team.project, "herdr");
  assert.equal(local.owner, null);
  assert.equal(local.history.length, 1);
  const r = m.findTeam(s, remote, "kim:r1");
  assert.equal(r.team.project, "far");
  assert.equal(r.owner, "kim");
  assert.equal(r.history[0].feature, "f");
  assert.equal(m.findTeam(s, remote, "nope"), null);
  assert.equal(m.findTeam(null, null, "s0"), null);
});

test("worktrees relative to the repo parent", () => {
  const out = "worktree /home/u/dev/herdr\nHEAD abc\nbranch refs/heads/main\n\n" +
    "worktree /home/u/dev/herdr/.worktrees/x\nHEAD def\n\nworktree /elsewhere/y\n";
  assert.deepEqual(m.parseWorktrees(out, "/home/u/dev/herdr/"),
    ["herdr", "herdr/.worktrees/x", "/elsewhere/y"]);
  assert.deepEqual(m.parseWorktrees(null, "/r"), []);
});

test("resolve plan under repo", () => {
  assert.equal(m.resolveUnder("/r/repo", "docs/plans/p.md"), "/r/repo/docs/plans/p.md");
  assert.equal(m.resolveUnder("/r/repo/", "./docs/../docs/p.md"), "/r/repo/docs/p.md");
  assert.equal(m.resolveUnder("/r/repo", "/r/repo/docs/p.md"), "/r/repo/docs/p.md");
  assert.equal(m.resolveUnder("/r/repo", "/etc/passwd"), null);
  assert.equal(m.resolveUnder("/r/repo", "/r/repo2/x.md"), null);
  assert.equal(m.resolveUnder("/r/repo", "../other/x.md"), null);
  assert.equal(m.resolveUnder("/r/repo", "docs/../../repo2/x.md"), null);
  assert.equal(m.resolveUnder("/r/repo", "docs/p\0.md"), null);
  assert.equal(m.resolveUnder("/r/repo", "."), null);
  assert.equal(m.resolveUnder("/r/repo", ""), null);
  assert.equal(m.resolveUnder("", "x.md"), null);
  assert.equal(m.resolveUnder("relative", "x.md"), null);
  assert.equal(m.resolveUnder(null, null), null);
});

test("test_feed_view_model", () => {
  const s = fx("one-team");
  s.teams[0].members[1].transcript = "/home/x/t.jsonl";
  const d = m.buildDetail(s.teams[0], s.history, NOW);
  assert.equal(d.members[1].transcript, "/home/x/t.jsonl");
  assert.equal(d.members[0].transcript, null);
  assert.equal(m.feedPath("/a/t.jsonl"), "/a/t.jsonl");
  assert.equal(m.feedPath(""), null);
  assert.equal(m.feedPath(null), null);
  const rows = m.parseFeed(JSON.stringify([
    { t: 1_800_000_000_000, kind: "read", text: "Read /a" },
    { t: null, kind: "say", text: "hi" },
    { t: 1, kind: "think", text: "no" },
    { t: 1, kind: "run" },
    "junk",
  ]));
  assert.deepEqual(rows.map((r) => [r.kind, r.text, r.label]), [["read", "Read /a", "read"], ["say", "hi", "say"]]);
  assert.match(rows[0].time, /^\d\d:\d\d$/);
  assert.equal(rows[1].time, "–");
  assert.equal(m.parseFeed("not json"), null);
  assert.equal(m.parseFeed("{}"), null);
  assert.deepEqual(m.parseFeed("[]"), []);
});

test("sharesStatus is true only for a literal true", () => {
  assert.equal(m.sharesStatus('project = "d"\nshare_status = true\n'), true);
  assert.equal(m.sharesStatus("share_status=true # on"), true);
  assert.equal(m.sharesStatus("share_status = false"), false);
  assert.equal(m.sharesStatus('share_status = "true"'), false);
  assert.equal(m.sharesStatus("# share_status = true"), false);
  assert.equal(m.sharesStatus(null), false);
  assert.equal(m.sharesStatus(undefined), false);
});

test("shouldShare gates the share helper", () => {
  const known = JSON.stringify({ repos: { "/r": { project: "p", seen: 1 } }, pushed: {} });
  assert.equal(m.shouldShare(0, known, [false]), true); // opted out but a known repo
  assert.equal(m.shouldShare(0, JSON.stringify({ pushed: { "/r": { login: "me", retire: [] } } }), []), true);
  assert.equal(m.shouldShare(0, JSON.stringify({ pushed: { "/r": { retire: ["me"] } } }), []), true);
  assert.equal(m.shouldShare(0, undefined, [false]), false);
  assert.equal(m.shouldShare(0, "not json", []), false);
  assert.equal(m.shouldShare(0, JSON.stringify({ repos: {}, pushed: {} }), [false]), false);
  assert.equal(m.shouldShare(2, undefined, []), true);
  assert.equal(m.shouldShare(0, undefined, [false, true]), true);
});

test("shareNote: first line of a non-empty error, else null", () => {
  assert.equal(m.shareNote("disc: git push: denied\n"), "disc: git push: denied");
  assert.equal(m.shareNote(""), null);
  assert.equal(m.shareNote("  \n"), null);
  assert.equal(m.shareNote(null), null);
  assert.equal(m.shareNote(undefined), null);
});

for (const status of ["idle", "done"]) {
  test("needs-you member always gets a row when " + status, () => {
    const s = fx("one-team");
    const mk = (id, st) => ({ id, name: id, status: st, started: null, tokens: 0, task: "t" });
    s.teams[0].members = [mk("w1", "working"), mk("ulla", status)];
    s.teams[0].needs_you = { member: "ulla", question: "Which USB connector?" };
    const c = m.buildView(s, [], none, NOW, 900).columns[0];
    assert.deepEqual(c.rows.map((r) => r.name), ["ulla", "w1"]);
    assert.equal(c.rows[0].state, "needs");
    assert.equal(c.rows[0].text, "Which USB connector?");
    const d = m.buildDetail(s.teams[0], [], NOW).members.find((r) => r.name === "ulla");
    assert.equal(d.state, "needs");
    assert.equal(d.text, 'needs you: "Which USB connector?"');
  });
}

test("ended teams get no column; active team in same project does", () => {
  const s = fx("one-team");
  const old = JSON.parse(JSON.stringify(s.teams[0]));
  old.session_id = "old"; old.ended = NOW - 1000;
  s.teams.push(old);
  const v = m.buildView(s, [], none, NOW, 900);
  assert.equal(v.columns.length, 1);
  assert.notEqual(v.columns[0].key, "old");
  assert.ok(m.findTeam(s, [], "old"));
  assert.ok(m.buildDetail(old, [], NOW));
});

test("remote needs-you does not widen and sets waitingOn", () => {
  const s = fx("needs-you");
  const v = m.buildView(null, [{ login: "kristofer", status: s }], none, NOW, 900);
  const c = v.columns[0];
  assert.equal(c.owner, "kristofer");
  assert.ok(c.needsYou);
  assert.equal(c.wide, false);
  assert.equal(c.waitingOn, "kristofer");
  const l = m.buildView(s, [], none, NOW, 900).columns[0];
  assert.equal(l.wide, true);
  assert.equal(l.waitingOn, null);
});

const OUT_T = new Date(2027, 0, 15, 9, 5).getTime();

test("detail outputs: newest first, links only to GitHub and claude.ai", () => {
  const t = {
    project: "p", outputs: [
      { kind: "pr", label: "r #7", url: "https://github.com/o/r/pull/7", by: "Börje", t: OUT_T },
      { kind: "page", label: "Recap", url: "https://claude.ai/artifact/AbC", by: "Ingrid", t: OUT_T },
      { kind: "commit", label: "1234567 feat: x", url: null, by: "Gunnar", t: OUT_T },
      { kind: "branch", label: "feat/x", url: "file:///etc/passwd", by: "Gunnar", t: null },
      { kind: "weird", label: "?", url: "https://github.com/x", by: "x", t: OUT_T },
      { kind: "pr", label: "", url: "https://github.com/o/r/pull/8" },
      "junk", null],
  };
  const d = m.buildDetail(t, [], NOW);
  assert.deepEqual(d.outputs, [
    { kind: "PR", label: "r #7", url: "https://github.com/o/r/pull/7", by: "Börje", time: "09:05" },
    { kind: "page", label: "Recap", url: "https://claude.ai/artifact/AbC", by: "Ingrid", time: "09:05" },
    { kind: "commit", label: "1234567 feat: x", url: null, by: "Gunnar", time: "09:05" },
    { kind: "branch", label: "feat/x", url: null, by: "Gunnar", time: "–" }]);
  assert.equal(m.safeUrl("https://github.com/o/r/pull/7"), "https://github.com/o/r/pull/7");
  for (const bad of ["http://github.com/o", "https://github.com.evil.io/x", "https://claude.ai", "javascript:alert(1)",
    "https://github.com/o r", "https://github.com/o\nx", "-https://github.com/o", 5, null]) {
    assert.equal(m.safeUrl(bad), null, String(bad));
  }
});

test("detail outputs capped, and none for bad input", () => {
  const outs = Array.from({ length: 50 }, (_, i) => ({ kind: "commit", label: "c" + i, url: null, by: "x", t: i }));
  assert.equal(m.buildDetail({ outputs: outs }, [], NOW).outputs.length, 30);
  assert.deepEqual(m.buildDetail({ outputs: "x" }, [], NOW).outputs, []);
  assert.deepEqual(m.buildDetail(null, null, NOW).outputs, []);
});

test("recent features keep their PRs and pages", () => {
  const hist = [{ project: "p", feature: "F", outcome: "merged", tokens: 1, ended: 1, outputs: [
    { kind: "commit", label: "1234567 x", url: null, by: "a", t: 1 },
    { kind: "pr", label: "r #9", url: "https://github.com/o/r/pull/9", by: "a", t: 2 },
    { kind: "page", label: "Deck", url: "https://claude.ai/artifact/Z", by: "a", t: 3 }] }];
  const d = m.buildDetail({ project: "p" }, hist, NOW);
  assert.deepEqual(d.recent[0].outputs, [
    { kind: "PR", label: "r #9", url: "https://github.com/o/r/pull/9" },
    { kind: "page", label: "Deck", url: "https://claude.ai/artifact/Z" }]);
});
