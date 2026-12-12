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
