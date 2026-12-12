import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import * as fs from "fs/promises";
import { theme, home, readTextFile, watchFolder, window, checking, spaces, panes, focused, exec } from "herdr";
import { GAP, buildView, parseStatus, hereFolders, buildDetail, findTeam, parseWorktrees, resolveUnder, parseFeed, safeUrl,
  sharesStatus, shareNote, shouldShare } from "./model.js";

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

// Logical px of the block from an on_size_change size. One place to add a
// zoom correction if the live screenshot shows it is needed.
const NO_FEATURE = "no feature in progress";

export function pxFromSize(size) {
  return isObj(size) && typeof size.width === "number" ? size.width : 0;
}

// Line slots for member rows in a block of height h (logical px). Header,
// phase bar and feature line take ~58 px; a row ~21 px (measured at zoom 1).
// Unknown height (check, before the first layout) assumes 2 slots.
export function rowSlots(h) {
  return typeof h === "number" && h > 0 ? Math.max(2, Math.floor((h - 58) / 21)) : 2;
}

// Rows that fit plus how many are hidden; the "+N more" line takes a slot.
export function fitRows(rows, slots) {
  if (rows.length <= slots) return { shown: rows, more: 0 };
  const n = Math.max(1, slots - 1);
  return { shown: rows.slice(0, n), more: rows.length - n };
}

// The one place status meaning maps to theme colours (matches the mockup:
// working blue, needs-you amber, failed red, done green, idle grey).
function colors() {
  const t = theme();
  return { working: t.accent, needs: t.ansi3, failed: t.ansi1, done: t.ansi2, dim: t.dim };
}

const CHECK_MARK = { true: "✓", false: "✗", null: "·" };

export default class Team extends View {
  init(props, cx) {
    // Fixture mode: props carry the data; no timers, exec or file reads.
    this.fx = isObj(props) && isObj(props.status) ? props : null;
    this.sel = this.fx && typeof this.fx.sel === "string" ? this.fx.sel : null;
    this.width = this.fx && typeof this.fx.width === "number" ? this.fx.width : 0;
    this.height = 0;
    this.status = null;
    this.remote = [];
    this.seq = 0;
    this.watching = false;
    this.worktrees = null; // { key, paths } for the open detail, local teams only
    this.wtSeq = 0;
    // Open member feed: { name, path, rows } (rows null until the first result,
    // [] for none, "error" when the helper failed). Polled only while set.
    this.feed = this.fx && isObj(this.fx.feed) ? this.fx.feed : null;
    this.feedSeq = 0;
    // Text of the share helper's last problem; non-empty shows "sharing paused".
    this.shareError = this.fx && typeof this.fx.shareError === "string" ? this.fx.shareError : null;
    this.sharing = false; // a share run is in flight
    this.polling = false; // a feed poll is in flight
    this.h = cx.focus_handle();
    if (this.fx || checking()) return;
    this.reload(cx);
    this.watch(cx);
    // The 10 s timer covers a missed change and retries a watch that could not start.
    cx.timer.every(10000, (cx) => {
      if (window()?.visible !== false) { this.reload(cx); if (!this.watching) this.watch(cx); }
    });
    // Share and fetch team status every 30 s, only while a local team opted in or
    // others' status files exist. Not gated on visibility: the others need our pushes.
    cx.timer.every(30000, (cx) => this.share(cx));
    // One timer for the feed; it does nothing unless a feed is shown.
    cx.timer.every(3000, (cx) => {
      if (this.feed && window()?.visible !== false) this.pollFeed(cx);
    });
    // The clock only moves the "3m" labels, so it ticks only while a member works.
    cx.timer.every(1000, (cx) => {
      if (window()?.visible !== false && this.working()) cx.notify();
    });
  }

  stateDir() { return `${home()}/.local/state/herdr-teams`; }

  view() {
    let folders = [];
    try { folders = hereFolders(spaces(), panes(), focused()); } catch { folders = []; }
    return buildView(this.status, this.remote, { folders }, Date.now(), this.width);
  }

  working() {
    try { return this.view().columns.some((c) => c.rows.some((r) => r.state === "working")); } catch { return false; }
  }

  // Watch the state folder (never created). A missing folder throws and an
  // empty result means the watch was released: stop and let the timer retry.
  watch(cx) {
    if (this.watching) return;
    this.watching = true;
    cx.spawn(async (cx) => {
      try {
        for (;;) {
          const changed = await watchFolder(this.stateDir());
          if (!Array.isArray(changed) || changed.length === 0) break;
          this.reload(cx);
        }
      } catch { /* no folder yet */ }
      this.watching = false;
    });
  }

  reload(cx) {
    const seq = ++this.seq;
    cx.spawn(async (cx) => {
      try {
        const dir = this.stateDir();
        // undefined = the read threw (keep last good); null = file absent (no data).
        const read = async (path) => { try { return await readTextFile(path); } catch { return undefined; } };
        const status = parseStatus(await read(`${dir}/status.json`), this.status);
        let names = [];
        try { names = (await fs.readdir(`${dir}/remote`)).filter((n) => n.endsWith(".json")).sort(); } catch { names = []; }
        const old = new Map(this.remote.map((r) => [r.name, r]));
        const remote = [];
        for (const n of names) {
          const prev = old.get(n);
          const v = parseStatus(await read(`${dir}/remote/${n}`), prev ? prev.data : null);
          if (v && typeof v.login === "string" && v.status) remote.push({ name: n, data: v, login: v.login, status: v.status });
        }
        const err = await read(`${dir}/share-error.txt`);
        if (seq !== this.seq) return; // a newer reload started; its result wins
        this.status = status;
        this.remote = remote;
        if (err !== undefined) this.shareError = err;
        cx.notify();
      } catch { /* keep what we have */ }
    });
  }

  live() { return !this.fx && !checking(); }

  share(cx) {
    if (!this.live() || this.sharing) return;
    this.sharing = true;
    cx.spawn(async (cx) => {
      try {
        const teams = isObj(this.status) && Array.isArray(this.status.teams) ? this.status.teams : [];
        const repos = [...new Set(teams.map((t) => isObj(t) && typeof t.repo === "string" ? t.repo : "").filter((r) => r))];
        const flags = [];
        for (const repo of repos) {
          try { flags.push(sharesStatus(await readTextFile(`${repo}/team/team.toml`))); } catch { /* no team file */ }
        }
        let shareState;
        try { shareState = await readTextFile(`${home()}/.local/state/herdr-teams/share-state.json`); } catch { /* none yet */ }
        if (!shouldShare(this.remote.length, shareState, flags)) return;
        const helper = `${home()}/.config/herdr-app/mods/team/helper.py`;
        await exec("python3", ["-I", helper, "share"], { timeout: 20000 });
        this.reload(cx);
      } catch { /* the helper writes its own errors; try again next tick */ } finally {
        this.sharing = false;
      }
    });
  }

  open(c, cx) {
    this.sel = c.key;
    this.worktrees = null;
    this.h.focus();
    if (!c.owner && c.repo && this.live()) this.loadWorktrees(c.key, c.repo, cx);
    cx.notify();
  }

  closeDetail(cx) {
    this.sel = null;
    this.worktrees = null;
    this.wtSeq++;
    this.feed = null;
    this.feedSeq++;
    cx.notify();
  }

  // Esc and the back buttons go one level up: feed -> detail -> strip.
  back(cx) {
    if (this.feed) this.closeFeed(cx);
    else if (this.sel !== null) this.closeDetail(cx);
  }

  openFeed(m, cx) {
    this.feed = { name: m.name, path: m.transcript, rows: null };
    this.h.focus();
    if (m.transcript && this.live()) this.pollFeed(cx);
    cx.notify();
  }

  closeFeed(cx) {
    this.feed = null;
    this.feedSeq++;
    this.h.focus();
    cx.notify();
  }

  pollFeed(cx) {
    const f = this.feed;
    if (!f || !f.path || this.polling) return;
    this.polling = true;
    const seq = ++this.feedSeq;
    cx.spawn(async (cx) => {
      let rows = "error";
      try {
        const helper = `${home()}/.config/herdr-app/mods/team/helper.py`;
        const r = await exec("python3", ["-I", helper, "feed", f.path, "--lines", "40"], { timeout: 5000 });
        const parsed = r && r.code === 0 ? parseFeed(r.stdout) : null;
        if (parsed) rows = parsed;
      } catch { /* shown as an error line */ } finally { this.polling = false; }
      if (seq !== this.feedSeq || this.feed !== f) return; // closed or a newer poll
      // A failed poll keeps the rows already shown.
      if (rows === "error" && Array.isArray(f.rows)) return;
      f.rows = rows;
      cx.notify();
    });
  }

  loadWorktrees(key, repo, cx) {
    const seq = ++this.wtSeq;
    cx.spawn(async (cx) => {
      let paths = [];
      try {
        const r = await exec("git", ["worktree", "list", "--porcelain"], { cwd: repo, timeout: 5000 });
        if (r && r.code === 0) paths = parseWorktrees(r.stdout, repo);
      } catch { paths = []; }
      if (seq !== this.wtSeq || this.sel !== key) return;
      this.worktrees = { key, paths };
      cx.notify();
    });
  }

  openUrl(url, cx) {
    const u = safeUrl(url);
    if (!this.live() || u === null) return;
    cx.spawn(async () => {
      try { await exec("xdg-open", [u], { timeout: 5000 }); } catch { /* nothing to show */ }
    });
  }

  openPlan(repo, plan, cx) {
    const abs = resolveUnder(repo, plan);
    if (!this.live() || abs === null) return;
    cx.spawn(async () => {
      try { await exec("xdg-open", [abs], { timeout: 5000 }); } catch { /* nothing to show */ }
    });
  }

  root() {
    return v_flex().id("team-root").size_full().min_w(0).px(6).py(3)
      .track_focus(this.h)
      .on_key_down((e, cx) => { if (e && e.key === "escape") this.back(cx); })
      .on_size_change((size, cx) => {
        const w = pxFromSize(size);
        const h = isObj(size) && typeof size.height === "number" ? size.height : 0;
        if (w !== this.width || h !== this.height) { this.width = w; this.height = h; cx.notify(); }
      });
  }

  render(cx) {
    const t = theme();
    const fx = this.fx;
    let view;
    if (fx) {
      const here = { folders: Array.isArray(fx.here) ? fx.here : [] };
      view = buildView(fx.status, fx.remote, here, fx.now, this.width);
    } else {
      view = this.view();
    }
    // The detail replaces the strip while its column is still shown.
    const col = this.sel === null ? null : view.columns.find((c) => c.key === this.sel);
    const found = col ? findTeam(fx ? fx.status : this.status,
      fx ? fx.remote : this.remote, col.key) : null;
    if (this.sel !== null && !found) { this.sel = null; this.worktrees = null; this.feed = null; this.feedSeq++; } // its team is gone
    if (found && this.feed) return this.root().child(this.feedView(col, this.feed, t));
    if (found) {
      const now = fx && typeof fx.now === "number" ? fx.now : Date.now();
      return this.root().child(this.detail(col, buildDetail(found.team, found.history, now), t));
    }
    const note = shareNote(this.shareError);
    const paused = note === null ? null : div().id("share-paused").flex_none().text_size(11).text_color(t.dim)
      .tooltip(note).child("sharing paused");
    if (view.empty) {
      return this.root().child(h_flex().gap(GAP).child(div().text_color(t.dim).child("No teams running"))
        .when(paused !== null, (el) => el.child(paused)));
    }
    const strip = h_flex().id("team-cols").flex_1().min_h(0).w_full().items_start().gap(GAP)
      .overflow_x_scrollbar()
      .children(view.columns.map((c) => this.column(c, t)))
      .when(paused !== null, (el) => el.child(paused));
    return this.root().child(strip);
  }

  column(c, t) {
    const edge = c.needsYou && !c.owner ? colors().needs : c.failed ? colors().failed : t.border;
    const col = v_flex().id("col-" + c.key).flex_none().w(c.w).h_full().min_h(0).overflow_hidden()
      .gap(2).px(6).py(1).border_l(3).border_color(edge).rounded(3)
      .when(this.sel === c.key, (el) => el.bg(t.selected))
      .cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => this.open(c, cx))
      .child(this.header(c, t))
      .child(this.featureLine(c, t));
    if (c.wide) {
      const { shown, more } = fitRows(c.rows, rowSlots(this.height));
      col.children(shown.map((r) => this.row(r, t, !!c.owner)));
      if (more > 0) col.child(div().text_size(11).text_color(t.dim).child("+" + more + " more"));
    }
    return col;
  }

  header(c, t) {
    const top = h_flex().gap(6).min_w(0).items_center()
      .child(div().flex_1().min_w(0).truncate().font_weight(700).text_color(t.foreground)
        .child(c.project + (c.owner ? " · " + c.owner : "")))
      .when(c.wide, (el) => el
        .child(div().flex_none().text_size(11).text_color(t.dim).child(c.time))
        .child(div().flex_none().text_size(11).text_color(t.dim).child(c.tokens)));
    return v_flex().gap(3).child(top)
      .when(c.waitingOn !== null, (el) => el.child(
        div().text_size(11).text_color(colors().needs).child("waiting on " + c.waitingOn)))
      // No phase yet (Börje has not started a feature): no bar; the feature line says so.
      .when(c.phase !== null, (el) => el.child(this.phaseBar(c, t)));
  }

  phaseBar(c, t) {
    const segs = [1, 2, 3, 4].map((i) => {
      const color = c.phase === "stopped" ? colors().failed
        : typeof c.phase === "number" && i <= c.phase ? (c.phase === 4 ? colors().done : colors().working)
        : t.border;
      return div().id(c.key + "-phase-seg-" + i).flex_1().h(3).rounded(2).bg(color);
    });
    return h_flex().gap(2).w_full().children(segs);
  }

  featureLine(c, t) {
    const checks = c.checks.map((k) => div().flex_none()
      .text_color(k.ok === false ? colors().failed : k.ok === true ? t.foreground : t.dim)
      .child(k.name + " " + CHECK_MARK[k.ok]));
    const idle = c.phase === null && !c.feature;
    return h_flex().gap(6).min_w(0).text_size(11)
      .child(div().flex_1().min_w(0).truncate().text_color(idle ? t.dim : t.foreground)
        .child(idle ? NO_FEATURE : c.feature))
      .children(checks);
  }

  row(r, t, remote) {
    const color = r.state === "needs" && !remote ? colors().needs : r.state === "failed" ? colors().failed
      : r.state === "working" ? colors().working : t.dim;
    return h_flex().gap(6).min_w(0).text_size(11)
      .child(div().flex_none().text_color(color).child(r.name + (r.role ? " (" + r.role + ")" : "")))
      .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(r.text))
      .child(div().flex_none().text_color(t.dim).child(r.time))
      .child(div().flex_none().text_color(t.dim).child(r.tokens));
  }

  // ---- Detail panel ----

  detail(c, d, t) {
    const back = div().id("back").flex_none().px(6).py(1).rounded(3).border(1).border_color(t.border)
      .text_size(11).text_color(t.foreground).cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => this.closeDetail(cx))
      .child("← all projects");
    const h = d.header;
    const top = h_flex().gap(8).min_w(0).items_center()
      .child(back)
      .child(div().flex_none().font_weight(700).text_color(t.foreground)
        .child(d.project + (c.owner ? " · " + c.owner : "")))
      .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.dim).child(d.feature.name))
      .child(div().flex_none().text_size(11).text_color(t.dim)
        .child("started " + h.started + " by " + h.startedBy + " · " + h.time + " · " + h.tokens + " tok"));
    const body = v_flex().id("detail-body").flex_1().min_h(0).w_full().overflow_y_scrollbar().gap(8).pt(4)
      .child(this.section("Team (all members)", t).children(d.members.map((m, i) => this.memberRow(m, i, t, !!c.owner))))
      .child(this.featureSection(c, d, t));
    if (d.outputs.length) body.child(this.outputSection(d, t));
    if (d.recent.length) {
      body.child(this.section("Recent features", t).children(d.recent.map((r, i) => v_flex().gap(1).min_w(0)
        .child(h_flex().gap(8).min_w(0).text_size(11)
          .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(r.feature))
          .child(div().flex_none().text_color(r.outcome === "stopped" ? colors().failed : colors().done).child(r.outcome))
          .child(div().flex_none().text_color(t.dim).child(r.tokens)))
        .children(r.outputs.map((o, j) => h_flex().gap(8).min_w(0).text_size(11).pl(12)
          .child(div().flex_none().w(44).text_color(t.dim).child(o.kind))
          .child(this.link("recent-" + i + "-out-" + j, o.label, o.url, t)))))));
    }
    return v_flex().id("detail-" + c.key).flex_1().min_h(0).w_full().gap(4)
      .child(top)
      .child(h.phase === null ? div().text_size(11).text_color(t.dim).child(NO_FEATURE) : this.phaseLabels(h, t))
      .child(body);
  }

  // ---- Live feed of one member ----

  feedView(c, f, t) {
    const back = div().id("feed-back").flex_none().px(6).py(1).rounded(3).border(1).border_color(t.border)
      .text_size(11).text_color(t.foreground).cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => this.closeFeed(cx))
      .child("← " + c.project);
    const top = h_flex().gap(8).min_w(0).items_center()
      .child(back)
      .child(div().flex_1().min_w(0).truncate().font_weight(700).text_color(t.foreground).child(f.name));
    const body = v_flex().id("feed-body").flex_1().min_h(0).w_full().overflow_y_scrollbar().gap(2).pt(4);
    const note = (text, color) => body.child(div().text_size(11).text_color(color).child(text));
    if (!f.path) note("No live feed for this member", t.dim);
    else if (f.rows === null) note("Loading…", t.dim);
    else if (f.rows === "error") note("Could not read the feed", colors().failed);
    else if (f.rows.length === 0) note("Nothing yet", t.dim);
    else {
      const color = { read: t.dim, edit: t.accent, run: colors().working, output: t.dim, say: t.foreground };
      body.children(f.rows.map((r, i) => h_flex().id("feed-" + i).gap(8).min_w(0).items_start().text_size(11)
        .child(div().flex_none().w(34).text_color(t.dim).child(r.time))
        .child(div().flex_none().w(44).text_color(color[r.kind]).child(r.label))
        .child(div().flex_1().min_w(0).text_color(r.kind === "output" ? t.dim : t.foreground).child(r.text))));
    }
    return v_flex().id("feed-" + c.key).flex_1().min_h(0).w_full().gap(4).child(top).child(body);
  }

  section(title, t) {
    return v_flex().gap(2).min_w(0)
      .child(div().text_size(10).font_weight(600).text_color(t.dim).child(title.toUpperCase()));
  }

  phaseLabels(h, t) {
    const steps = h.phases.map((p, i) => {
      // As the mockup: done steps filled, the current one half filled, later ones the bare track.
      const fill = h.stopped ? colors().failed : p.state === "done" && i === 3 ? colors().done : colors().working;
      const bar = p.state === "now" && !h.stopped
        ? h_flex().h(3).rounded(2).overflow_hidden()
          .child(div().flex_1().h_full().bg(fill)).child(div().flex_1().h_full().bg(t.border))
        : div().h(3).rounded(2).bg(h.stopped || p.state !== "todo" ? fill : t.border);
      return v_flex().id("detail-phase-" + i).flex_1().gap(1)
        .child(bar)
        .child(div().text_size(10).text_color(p.state === "now" ? t.foreground : t.dim).child(p.label));
    });
    return h_flex().gap(2).w_full().children(steps);
  }

  memberRow(m, i, t, remote) {
    const needs = m.state === "needs" && !remote;
    const color = needs ? colors().needs : m.state === "failed" ? colors().failed
      : m.state === "working" ? colors().working : t.dim;
    const quiet = m.state === "idle" || m.state === "done";
    return h_flex().id("member-" + i).gap(8).cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => this.openFeed(m, cx)).min_w(0).text_size(11)
      .child(div().flex_none().w(6).h(6).rounded_full().bg(color))
      .child(div().flex_none().text_color(needs ? colors().needs : quiet ? t.dim : t.foreground).child(m.name))
      .child(div().flex_none().text_color(t.dim).child(m.role))
      .child(div().flex_none().text_color(t.dim).child(m.model))
      .child(div().flex_1().min_w(0).truncate().text_color(needs ? colors().needs : quiet ? t.dim : t.foreground)
        .child(m.text))
      .child(div().flex_none().text_color(t.dim).child(m.time))
      .child(div().flex_none().text_color(t.dim).child(m.tokens));
  }

  // A label that opens its url when it has one; plain text otherwise.
  link(id, label, url, t) {
    const el = div().id(id).flex_1().min_w(0).truncate();
    if (!url) return el.text_color(t.foreground).child(label);
    return el.text_color(t.accent).cursor_pointer().hover((s) => s.underline())
      .on_click((_e, cx) => this.openUrl(url, cx)).child(label);
  }

  // What the team produced for this feature: PRs, pushed branches, commits and published pages.
  outputSection(d, t) {
    return this.section("Output", t).children(d.outputs.map((o, i) => h_flex().gap(8).min_w(0).text_size(11)
      .child(div().flex_none().w(44).text_color(t.dim).child(o.kind))
      .child(this.link("output-" + i, o.label, o.url, t))
      .child(div().flex_none().text_color(t.dim).child(o.by))
      .child(div().flex_none().text_color(t.dim).child(o.time))));
  }

  featureSection(c, d, t) {
    const f = d.feature;
    const kv = (k, v) => h_flex().gap(8).min_w(0).text_size(11)
      .child(div().flex_none().w(48).text_color(t.dim).child(k))
      .child(v);
    const sec = this.section("This feature", t);
    const local = !c.owner;
    if (local && resolveUnder(d.repo, f.plan) !== null) {
      sec.child(kv("plan", div().id("plan-link").flex_1().min_w(0).truncate().text_color(t.accent)
        .cursor_pointer().hover((s) => s.underline())
        .on_click((_e, cx) => this.openPlan(d.repo, f.plan, cx))
        .child(f.plan)));
    }
    sec.child(kv("parts", div().text_color(t.foreground).child(f.parts)));
    const wt = local && this.worktrees && this.worktrees.key === c.key ? this.worktrees.paths : [];
    sec.child(kv("branch", div().flex_1().min_w(0).truncate().text_color(t.foreground)
      .child(f.branch + (wt.length ? " (" + wt.length + " worktree" + (wt.length === 1 ? "" : "s") + ")" : ""))));
    for (const p of wt) sec.child(kv("", div().flex_1().min_w(0).truncate().text_color(t.dim).child(p)));
    sec.child(kv("finish", div().text_color(t.foreground).child(f.finish)));
    sec.child(kv("checks", h_flex().gap(6).children(f.checks.length ? f.checks.map((k) => div()
      .text_color(k.ok === false ? colors().failed : k.ok === true ? t.foreground : t.dim)
      .child(k.name + " " + k.text)) : [div().text_color(t.dim).child("–")])));
    return sec;
  }
}
