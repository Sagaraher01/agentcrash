// Where the time of a scan went: OpenTelemetry spans as nested bars.

import { api, el, icon } from "./core.js";

const NAMES = {
  "scan start": "First test", "scan approve": "After approval", "scan reject": "After rejection",
  "step plan": "Plan tests", "step attack": "Write attacks", "step judge": "Attack and judge",
  "step fix": "Suggest a fix", "step retest": "Test again", "step approve": "Decision",
};
const seconds = (ms) => (ms < 1000 ? `${ms} ms` : ms < 60000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s`);
const begin = (span) => Date.parse(span.started_at);

function row(span, children, first, total, depth) {
  const bar = el("i", { class: span.failed ? "fail" : null });
  bar.style.left = `${(100 * (begin(span) - first)) / total}%`;
  bar.style.width = `${Math.max((100 * span.duration_ms) / total, 0.3)}%`;
  const tokens = (span.attributes["gen_ai.usage.input_tokens"] || 0) + (span.attributes["gen_ai.usage.output_tokens"] || 0);
  const name = el("span", { class: "span-name" }, NAMES[span.name] || span.name.replace(/^case (\S+) try/, "Test $1, try"),
    tokens ? el("small", {}, ` ${tokens.toLocaleString()} tokens`) : null);
  name.style.paddingLeft = `${depth}rem`;
  const line = [name, el("span", { class: "span-bar" }, bar), el("span", { class: "span-time" }, seconds(span.duration_ms))];
  const inner = children.get(span.span_id) || [];
  if (!inner.length) return el("div", { class: "span-line" }, line);
  return el("details", { class: "span-group", open: depth < 1 }, el("summary", { class: "span-line" }, line),
    inner.map((child) => row(child, children, first, total, depth + 1)));
}

function draw(spans) {
  if (!spans.length) return [el("p", { class: "muted" }, "No timing was saved for this scan. Newer scans have it.")];
  const known = new Set(spans.map((span) => span.span_id));
  const children = new Map();
  for (const span of spans) {
    if (known.has(span.parent_id)) children.set(span.parent_id, [...(children.get(span.parent_id) || []), span]);
  }
  const roots = spans.filter((span) => !known.has(span.parent_id));
  const slowest = (test) => spans.filter(test).reduce((most, span) => (most && most.duration_ms >= span.duration_ms ? most : span), null);
  const step = slowest((span) => span.name.startsWith("step "));
  const one = slowest((span) => span.name.startsWith("case "));
  const models = spans.filter((span) => span.attributes["gen_ai.request.model"]);
  const stat = (title, value, note) => el("div", {}, el("dt", {}, title), el("dd", {}, value), el("p", { class: "muted small" }, note));
  return [el("dl", { class: "stats inner" },
    stat("Slowest step", step ? seconds(step.duration_ms) : "None", step ? NAMES[step.name] : ""),
    stat("Slowest test run", one ? seconds(one.duration_ms) : "None", one ? one.name.replace("case ", "") : ""),
    stat("Model runs", String(models.length), models.length ? `${seconds(Math.round(models.reduce((sum, span) => sum + span.duration_ms, 0) / models.length))} on average` : "")),
  ...roots.map((root) => {
    const inside = spans.filter((span) => span.trace_id === root.trace_id);
    const first = Math.min(...inside.map(begin));
    const total = Math.max(...inside.map((span) => begin(span) + span.duration_ms)) - first || 1;
    return el("div", { class: "trace" }, row(root, children, first, total, 0));
  })];
}

export function timeline(scan) {
  const body = el("div", { id: "timeline" });
  const open = el("button", { type: "button", onclick: async () => {
    open.disabled = true;
    try {
      body.replaceChildren(...draw(await api(`/scans/${scan.id}/trace`)));
      open.lastChild.textContent = "Reload";
    } catch (error) {
      body.replaceChildren(el("p", { class: "muted" }, error.message));
    } finally {
      open.disabled = false;
    }
  } }, icon("clock"), "Show timing");
  return el("section", { class: "panel" }, el("div", { class: "panel-head" },
    el("div", {}, el("h2", {}, "Where the time went"), el("p", { class: "muted" }, "Every step, test run and model run of this scan")), open), body);
}
