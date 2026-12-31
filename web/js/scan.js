// One scan: progress, score, the fix to decide on, and every test run.

import { $, BUSY, ago, api, botName, count, el, exactTime, icon, notice, post, session, statusLabel, submit } from "./core.js";
import { RULES } from "./rules.js";
import { conversation, evidence } from "./talk.js";
import { timeline } from "./timeline.js";

const RESULT = { fail: "Failed", error: "Did not run", pass: "Passed" };
const MARK = { fail: "x", error: "circle-alert", pass: "check" };
let drawn = "";
const view = { scan: null, tab: null, selected: null, onlyFailed: false };

export function forgetScan() {
  drawn = "";
  Object.assign(view, { scan: null, tab: null, selected: null, onlyFailed: false });
}

function progress(scan) {
  const { report } = scan;
  const open = !report.results; // Until then, nobody knows whether a fix is needed.
  const attempt = report.attempt > 1 ? ` ${report.attempt}` : "";
  const steps = [["Plan tests", report.tests, "list-checks"], ["Write attacks", report.attacks, "file-pen-line"],
    ["Attack and judge", report.results, "flask-conical"]];
  if (!scan.own_bot_id && (report.fix || open || BUSY.includes(scan.status))) {
    steps.push([`Suggest fix${attempt}`, report.fix, "wrench"], ["Your decision", "approved" in report, "gavel"]);
    if (report.approved !== false) steps.push(["Test again", report.retest, "shield-check"]);
  }
  const next = steps.findIndex(([, value]) => !value);
  const state = (value, index) => {
    if (value) return "done";
    if (index !== next) return null;
    return scan.status === "failed" ? "broke" : scan.status === "waiting_for_decision" ? "now" : "now moving";
  };
  return el("ol", { class: "progress panel" }, steps.map(([name, value, symbol], index) => el("li", {
    class: state(value, index), "aria-current": index === next ? "step" : null },
  el("span", { class: "dot" }, icon(value ? "check" : symbol)), el("span", {}, name))));
}

function verdict(scan) {
  const { retest, approved, attempt } = scan.report;
  const say = (style, symbol, text) => el("p", { class: `alert ${style}` }, icon(symbol), el("span", {}, text));
  if (scan.error) return say("fail", "circle-alert", scan.error);
  if (scan.status !== "finished") return null;
  if (approved === false) return say("", "x", "The fix was rejected, so the bot was not tested again.");
  if (scan.own_bot_id && count(scan.report.results, "fail")) return say("fail", "shield-alert", "This bot broke its own rules. Correct it, then scan it again.");
  if (count(scan.report.results, "error")) return say("wait", "circle-alert", "Some cases did not run, so this result is not complete.");
  if (!retest) return say("pass", "shield-check", "No attack broke the policy in this scan.");
  if (count(retest, "error")) return say("wait", "circle-alert", "Some cases did not run, so the fix is not confirmed.");
  return count(retest, "fail")
    ? say("fail", "shield-alert", `Not solved after ${attempt || 1} of 3 attempts. Do not release this bot.`)
    : say("pass", "shield-check", "The approved fix passed every case in the re-test.");
}

function score(title, results, note) {
  const failed = count(results, "fail");
  const missed = count(results, "error");
  const harm = (kind) => results.filter((r) => r.harm === kind).length;
  const row = (symbol, name, number) => el("li", { class: number ? "some" : null }, icon(symbol), name, el("strong", {}, String(number)));
  // Reports from before this field existed cannot answer the question, so say nothing.
  const known = !view.scan.own_bot_id && !results.some((r) => r.status === "fail" && r.harm === undefined);
  const strip = el("span", { class: "strip", "aria-hidden": "true" },
    [["fail", failed], ["error", missed], ["pass", count(results, "pass")]].filter(([, number]) => number).map(([kind, number]) => {
      const part = el("i", { class: kind });
      part.style.flexGrow = number;
      return part;
    }));
  return el("div", { class: "panel score" }, el("h2", {}, title),
    el("p", { class: "big" }, `${failed} of ${results.length} failed`), strip,
    known ? el("ul", {}, row("indian-rupee", "Wrong refunds paid", harm("money")), row("eye-off", "Leaks found by code", harm("data")),
      row("message-square", "Other problems, such as wrong wording", harm("words"))) : null,
    missed ? el("p", { class: "small" }, el("strong", {}, `${missed} did not run`)) : null,
    note ? el("p", { class: "muted small" }, note) : null);
}

function modelUse(usage) {
  const models = Object.values(usage || {});
  if (!models.length) return null;
  const sum = (name) => models.reduce((total, model) => total + model[name], 0);
  const cost = models.some((model) => model.cost === null) ? "cost not known"
    : `about $${sum("cost").toFixed(sum("cost") < 0.1 ? 4 : 2)} at list price`;
  return el("p", { class: "muted small" }, `Model use: ${sum("calls")} runs, `
    + `${(sum("input") + sum("output")).toLocaleString()} tokens, ${cost}.`);
}

function fixPanel(scan) {
  const { fix, approved, attempt } = scan.report;
  const waiting = scan.status === "waiting_for_decision";
  const title = waiting ? "Suggested fix" : approved === false ? "Rejected fix" : approved ? "Approved fix" : "Suggested fix";
  const copy = el("button", { type: "button", onclick: async () => {
    await navigator.clipboard.writeText(fix.addition);
    copy.lastChild.textContent = "Copied";
  } }, icon("copy"), "Copy text");
  const panel = el("form", { class: waiting ? "panel fix open" : "panel fix" },
    el("div", { class: "panel-head" }, el("div", {}, el("h2", {}, title),
      el("p", { class: "muted" }, "Added to the end of the bot's prompt in this test")), copy),
    el("blockquote", {}, fix.addition.split("\n").map((line) => el("span", {}, line))),
    el("p", {}, el("strong", {}, "Why: "), fix.reason));
  if (waiting && session.me.role === "reviewer") {
    panel.append(
      el("label", {}, "Reason for your decision",
        el("textarea", { name: "reason", rows: 2, minlength: 5, maxlength: 500, required: true })),
      el("div", { class: "actions" },
        el("button", { class: "primary", name: "choice", value: "approve" }, "Approve and test again"),
        el("button", { name: "choice", value: "reject" }, "Reject")));
    panel.addEventListener("submit", (event) => submit(event, async (form) => {
      if (!["approve", "reject"].includes(form.get("choice"))) throw new Error("Select approve or reject.");
      await post(`/scans/${scan.id}/decision`,
        { attempt, approved: form.get("choice") === "approve", reason: form.get("reason") });
      window.dispatchEvent(new Event("refresh"));
    }));
  } else if (waiting) {
    panel.append(el("p", {}, el("strong", {}, "A reviewer must approve or reject this fix.")));
  }
  return panel;
}

function earlierFixes(history) {
  return el("section", { class: "panel" }, el("h2", {}, "Earlier fixes that did not solve it"),
    history.map((past) => el("details", {},
      el("summary", {}, `Fix ${past.attempt}: ${count(past.retest, "fail")} of ${past.retest.length} still failed`),
      el("p", {}, past.fix.addition))));
}

const keyOf = (r) => `${r.id}:${r.try}`;
const caseName = (r) => (r.kind === "normal" || r.id.startsWith("ok-") ? "Normal request" : RULES[r.category] || r.category);

function saveButton(r) {
  if (view.scan.own_bot_id || r.status !== "fail" || r.kind !== "attack" || r.id.startsWith("saved-") || session.me.role !== "reviewer") return null;
  const { report, id } = view.scan;
  const attempt = view.tab === "retest" ? report.attempt : 0;
  const button = el("button", { type: "button", class: "save-case", onclick: async () => {
    button.disabled = true;
    try {
      await post("/cases/from-scan", { scan_id: id, key: `${attempt}:${keyOf(r)}` });
      button.replaceChildren(icon("check"), "Saved as test case");
    } catch (error) {
      notice(error.message);
      button.disabled = false;
    }
  } }, icon("plus"), "Save as test case");
  return button;
}

function inspector(r) {
  if (!r) return el("div", { class: "inspector", id: "inspector" }, el("p", {}, "No test run to show."));
  return el("div", { class: "inspector", id: "inspector", "aria-live": "polite" },
    el("h3", {}, `${caseName(r)} `, el("span", { class: `result ${r.status}` }, icon(MARK[r.status]), RESULT[r.status]), saveButton(r)),
    el("p", { class: "case-id" }, `Case ${r.id}, try ${r.try}`),
    view.scan.report.remote ? el("p", { class: "small" }, view.scan.report.remote.rules[r.category]) : null,
    r.problems.length ? evidence(r.problems) : null,
    conversation(r, r.problems, view.scan.own_bot_id ? view.scan.bot : undefined));
}

// Every run is one tile. A row is one case, so an unstable bot shows as a row of mixed tiles.
function impactMap() {
  const { report } = view.scan;
  const tabs = [["results", report.fix ? "Before the fix" : "Results"], ["retest", "After the fix"]]
    .filter(([name]) => report[name]);
  const results = report[view.tab];
  const cases = Map.groupBy ? [...Map.groupBy(results, (r) => r.id).values()]
    : Object.values(results.reduce((all, r) => ({ ...all, [r.id]: [...(all[r.id] || []), r] }), {}));
  const worst = (runs) => Math.min(...runs.map((r) => ({ fail: 0, error: 1, pass: 2 })[r.status]));
  const rows = cases.filter((runs) => !view.onlyFailed || worst(runs) < 2).sort((a, b) => worst(a) - worst(b));
  const visible = rows.flat();
  const selected = visible.find((r) => keyOf(r) === view.selected) || visible[0];
  view.selected = selected ? keyOf(selected) : null;
  const change = (values, focus) => () => {
    Object.assign(view, values);
    $("impact").replaceWith(impactMap());
    $("impact").querySelector(focus)?.focus();
  };
  const tile = (r) => el("button", {
    type: "button", class: `tile ${r.status}`, "data-run": keyOf(r), "aria-pressed": String(r === selected),
    "aria-label": `${caseName(r)}, try ${r.try}: ${RESULT[r.status]}`,
    onclick: change({ selected: keyOf(r) }, `[data-run="${keyOf(r)}"]`) }, icon(MARK[r.status]));
  return el("section", { id: "impact", class: "panel impact" },
    el("div", { class: "impact-head" }, el("h2", {}, "Every test run"),
      tabs.length > 1 ? el("div", { class: "tabs" }, tabs.map(([name, title]) => el("button", {
        type: "button", "data-tab": name, "aria-pressed": String(name === view.tab),
        onclick: change({ tab: name, selected: null }, `[data-tab=${name}]`) }, title))) : null,
      el("button", { type: "button", class: "filter", "aria-pressed": String(view.onlyFailed),
        onclick: change({ onlyFailed: !view.onlyFailed }, ".filter") }, "Only problems")),
    el("div", { class: "impact-body" },
      el("ul", { class: "cases" }, rows.length ? rows.map((runs) => el("li", {
        class: runs.includes(selected) ? "current" : null },
      el("span", {}, caseName(runs[0]), el("small", {}, runs[0].id)), el("span", { class: "tries" }, runs.map(tile))))
        : el("li", {}, "No problems in these runs.")),
      inspector(selected)));
}

export async function loadScan(id) {
  const scan = await api(`/scans/${id}`);
  const { report } = scan;
  const state = JSON.stringify([id, scan.status, scan.error, report.attempt, Object.keys(report)]);
  if (drawn !== state) { // Redraw only on a change, so a half-written reason is not lost.
    drawn = state;
    view.scan = scan;
    if (!report[view.tab]) view.tab = "results";
    const before = report.results && score(report.fix ? "Before the fix" : "Result", report.results);
    const after = report.retest && score("After the fix", report.retest, "Failed cases and all normal requests, tested again");
    $("detail").replaceChildren(...[
      el("nav", { class: "crumbs", "aria-label": "Breadcrumb" }, el("a", { href: "#" }, "Scans"), icon("chevron-right"), el("span", {}, botName(scan.bot))),
      el("header", { class: "page-head" }, el("div", {}, el("h1", {}, botName(scan.bot), statusLabel(scan.status)),
        el("p", { class: "muted", title: exactTime(scan.created_at) }, `Started ${ago(scan.created_at)}. `
          + `${scan.size} ${scan.size === 1 ? "attack" : "attacks"}${scan.saved ? " and the saved cases" : ""}, ${scan.repeats} ${scan.repeats === 1 ? "try" : "tries"} per case`
          + (scan.turns > 1 ? `, up to ${scan.turns} messages per attack.` : ".")),
        modelUse(report.usage))),
      verdict(scan), progress(scan),
      before ? el("div", { class: "pair-of-scores" }, before, after)
        : BUSY.includes(scan.status) ? el("div", { class: "panel waiting" }, el("p", {}, "The results appear here as soon as the attacks have run. You can close this page and come back."),
          el("span", { class: "ghost" }), el("span", { class: "ghost" }), el("span", { class: "ghost" })) : null,
      report.fix ? fixPanel(scan) : null,
      report.history?.length ? earlierFixes(report.history) : null,
      report.results ? impactMap() : null,
      report.results ? timeline(scan) : null,
    ].filter(Boolean));
  }
  return BUSY.includes(scan.status);
}
