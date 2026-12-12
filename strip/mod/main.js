import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { theme } from "herdr";
import { GAP, buildView } from "./model.js";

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
    if (!this.fx) return this.root().child(div().text_color(t.dim).child("No teams running"));
    const fx = this.fx;
    const here = { folders: Array.isArray(fx.here) ? fx.here : [] };
    const view = buildView(fx.status, fx.remote, here, fx.now, this.width);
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
