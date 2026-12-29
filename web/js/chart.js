// Share of failed runs per scan, before and after the fix. The table on the page holds the same numbers.

import { botName, el, exactTime, percent } from "./core.js";

const SHOWN = 8;

function column(kind, score) {
  const bar = el("span", { class: `column ${kind}` });
  bar.style.height = `${percent(score)}%`;
  return bar;
}

export function drawChart(place, scans) {
  const rows = scans.filter((scan) => scan.before).slice(0, SHOWN).reverse();
  const title = el("div", { class: "panel-head" }, el("div", {}, el("h2", {}, "Failed runs before and after the fix"),
    el("p", { class: "muted small" }, "Attacks are new in every scan, so compare the two bars of a pair.")),
  el("ul", { class: "legend" }, el("li", { class: "before" }, "Before"), el("li", { class: "after" }, "After")));
  if (!rows.length) {
    place.replaceChildren(title, el("p", { class: "empty" }, "The first finished scan appears here."));
    return;
  }
  const highest = Math.max(...rows.flatMap((scan) => [percent(scan.before), percent(scan.after)]));
  const limit = [25, 50, 100].find((step) => highest <= step);
  const tip = el("div", { class: "tip", role: "status", hidden: true });
  const line = (kind, name, score) => el("p", { class: kind }, `${name}: `,
    el("strong", {}, score ? `${score.failed} of ${score.total} failed` : "not tested"));
  const pairs = rows.map((scan) => {
    const bars = el("span", { class: "bars" }, column("before", scan.before), scan.after ? column("after", scan.after) : null);
    bars.style.height = `${10000 / limit}%`;
    const pair = el("a", { class: "pair", href: `#${scan.id}`, "aria-label":
      `${botName(scan.bot)}, ${exactTime(scan.created_at)}: before ${scan.before.failed} of ${scan.before.total} failed`
      + (scan.after ? `, after ${scan.after.failed} of ${scan.after.total} failed` : "") },
    el("span", { class: "well" }, bars),
    el("span", { class: "tick" }, new Date(scan.created_at).toLocaleString([], { day: "numeric", month: "short" }),
      el("br"), new Date(scan.created_at).toLocaleString([], { hour: "numeric", minute: "2-digit" })));
    const showTip = () => {
      tip.replaceChildren(el("strong", {}, botName(scan.bot)), line("before", "Before", scan.before), line("after", "After", scan.after));
      tip.hidden = false;
      const middle = pair.offsetLeft + pair.offsetWidth / 2;
      tip.style.left = `${Math.min(Math.max(middle - tip.offsetWidth / 2, 0), pair.parentNode.offsetWidth - tip.offsetWidth)}px`;
    };
    const hideTip = () => { tip.hidden = true; };
    pair.addEventListener("pointerenter", showTip);
    pair.addEventListener("pointerleave", hideTip);
    pair.addEventListener("focus", showTip);
    pair.addEventListener("blur", hideTip);
    return pair;
  });
  const grid = [0, 0.5, 1].map((part) => {
    const mark = el("span", { class: "grid-line" }, el("span", {}, `${limit * part}%`));
    mark.style.bottom = `${part * 100}%`;
    return mark;
  });
  place.replaceChildren(title, el("div", { class: "chart" }, el("div", { class: "grid", "aria-hidden": "true" }, grid),
    el("div", { class: "pairs" }, pairs, tip)));
}
