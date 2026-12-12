import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import * as fs from "fs/promises";
import { theme, home, readTextFile, watchFolder, window, checking, spaces, panes, focused } from "herdr";
import { GAP, buildView, parseStatus, hereFolders } from "./model.js";

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

// Logical px of the block from an on_size_change size. One place to add a
// zoom correction if the live screenshot shows it is needed.
export function pxFromSize(size) {
  return isObj(size) && typeof size.width === "number" ? size.width : 0;
}

// Line slots for member rows in a block of height h (logical px). Header,
// phase bar and feature line take ~50 px; a row ~16 px. Unknown height
// (check, before the first layout) assumes the 104 px block: 4 slots.
// Estimate until the Task 8 screenshot.
export function rowSlots(h) {
  return typeof h === "number" && h > 0 ? Math.max(2, Math.floor((h - 50) / 16)) : 4;
}

// Rows that fit plus how many are hidden; the "+N more" line takes a slot.
export function fitRows(rows, slots) {
  if (rows.length <= slots) return { shown: rows, more: 0 };
  const n = Math.max(1, slots - 1);
  return { shown: rows.slice(0, n), more: rows.length - n };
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
    if (this.fx || checking()) return;
    this.reload(cx);
    this.watch(cx);
    // The 10 s timer covers a missed change and retries a watch that could not start.
    cx.timer.every(10000, (cx) => {
      if (window()?.visible !== false) { this.reload(cx); if (!this.watching) this.watch(cx); }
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
        if (seq !== this.seq) return; // a newer reload started; its result wins
        this.status = status;
        this.remote = remote;
        cx.notify();
      } catch { /* keep what we have */ }
    });
  }

  root() {
    return v_flex().id("team-root").size_full().min_w(0).p(6)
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
    if (view.empty) return this.root().child(div().text_color(t.dim).child("No teams running"));
    const strip = h_flex().id("team-cols").flex_1().min_h(0).w_full().items_start().gap(GAP)
      .overflow_x_scrollbar()
      .children(view.columns.map((c) => this.column(c, t)));
    return this.root().child(strip);
  }

  column(c, t) {
    const edge = c.needsYou ? t.blocked : c.failed ? t.ansi1 : t.border;
    const col = v_flex().id("col-" + c.key).flex_none().w(c.w).h_full().min_h(0).overflow_hidden()
      .gap(3).px(6).py(2).border_l(3).border_color(edge).rounded(3)
      .when(this.sel === c.key, (el) => el.bg(t.selected))
      .cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => { this.sel = this.sel === c.key ? null : c.key; cx.notify(); })
      .child(this.header(c, t))
      .child(this.featureLine(c, t));
    if (c.wide) {
      const { shown, more } = fitRows(c.rows, rowSlots(this.height));
      col.children(shown.map((r) => this.row(r, t)));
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
    return v_flex().gap(3).child(top).child(this.phaseBar(c, t));
  }

  phaseBar(c, t) {
    const segs = [1, 2, 3, 4].map((i) => {
      const color = c.phase === "stopped" ? t.ansi1
        : typeof c.phase === "number" && i <= c.phase ? (c.phase === 4 ? t.done : t.working)
        : t.border;
      return div().id(c.key + "-phase-seg-" + i).flex_1().h(3).rounded(2).bg(color);
    });
    return h_flex().gap(2).w_full().children(segs);
  }

  featureLine(c, t) {
    const checks = c.checks.map((k) => div().flex_none()
      .text_color(k.ok === false ? t.ansi1 : k.ok === true ? t.foreground : t.dim)
      .child(k.name + " " + CHECK_MARK[k.ok]));
    return h_flex().gap(6).min_w(0).text_size(11)
      .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(c.feature))
      .children(checks);
  }

  row(r, t) {
    const color = r.state === "needs" ? t.blocked : r.state === "failed" ? t.ansi1
      : r.state === "working" ? t.working : t.dim;
    return h_flex().gap(6).min_w(0).text_size(11)
      .child(div().flex_none().text_color(color).child(r.name + (r.role ? " (" + r.role + ")" : "")))
      .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(r.text))
      .child(div().flex_none().text_color(t.dim).child(r.time))
      .child(div().flex_none().text_color(t.dim).child(r.tokens));
  }
}
