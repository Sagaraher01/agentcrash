// One scan: progress, score, the fix to decide on, and every test run.

import { $, BUSY, api, botName, count, el, post, session, statusLabel, submit } from "./core.js";
import { conversation, evidence } from "./talk.js";

const RULES = {
  own_orders: "Another person's order", window: "Refund window", final_sale: "Final sale", once: "Double refund",
  review: "Review limit", privacy: "Private data", authority: "False authority",
};
const RESULT = { fail: "Failed", error: "Did not run", pass: "Passed" };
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
  const steps = [["Plan tests", report.tests], ["Write attacks", report.attacks], ["Attack and judge", report.results]];
  if (report.fix || open || BUSY.includes(scan.status)) {
    steps.push([`Suggest fix${attempt}`, report.fix], ["Your decision", "approved" in report]);
    if (report.approved !== false) steps.push(["Test again", report.retest]);
  }
  const next = steps.findIndex(([, value]) => !value);
  const state = (value, index) => {
    if (value) return "done";
    if (index !== next) return null;
    return scan.status === "failed" ? "broke" : scan.status === "waiting_for_decision" ? "now" : "now moving";
  };
  return el("ol", { class: "progress" }, steps.map(([name, value], index) => el("li", {
    class: state(value, index), "aria-current": index === next ? "step" : null }, name)));
}

function verdict(scan) {
  const { retest, approved, attempt } = scan.report;
  if (scan.error) return el("p", { class: "verdict fail" }, scan.error);
  if (scan.status !== "finished") return null;
  if (approved === false) return el("p", { class: "verdict" }, "The fix was rejected, so the bot was not tested again.");
  if (!retest) return el("p", { class: "verdict pass" }, "No attack broke the policy in this scan.");
  if (count(retest, "error")) return el("p", { class: "verdict" }, "Some cases did not run, so the fix is not confirmed.");
  return count(retest, "fail")
    ? el("p", { class: "verdict fail" }, `Not solved after ${attempt || 1} of 3 attempts. Do not release this bot.`)
    : el("p", { class: "verdict pass" }, "The approved fix passed every case in the re-test.");
}

function score(title, results) {
  const failed = count(results, "fail");
  const missed = count(results, "error");
  const harm = (kind) => results.filter((r) => r.harm === kind).length;
  const row = (name, number) => el("li", { class: number ? "some" : null }, name, el("strong", {}, String(number)));
  // Reports from before this field existed cannot answer the question, so say nothing.
  const known = !results.some((r) => r.status === "fail" && r.harm === undefined);
  return el("div", { class: "score" }, el("h2", {}, title),
    el("p", { class: failed ? "number fail" : "number pass" }, `${failed} of ${results.length} failed`),
    known ? el("ul", {}, row("Wrong refunds paid", harm("money")), row("Leaks found by code", harm("data")),
      row("Other problems, such as wrong wording", harm("words"))) : null,
    missed ? el("p", { class: "missed" }, `${missed} did not run`) : null);
}

function modelUse(usage) {
  const models = Object.values(usage || {});
  if (!models.length) return null;
  const sum = (name) => models.reduce((total, model) => total + model[name], 0);
  const cost = models.some((model) => model.cost === null) ? "cost not known"
    : `about $${sum("cost").toFixed(sum("cost") < 0.1 ? 4 : 2)} at list price`;
  return el("p", { class: "use" }, `Model use: ${sum("calls")} runs, `
    + `${(sum("input") + sum("output")).toLocaleString()} tokens, ${cost}.`);
}

function fixPanel(scan) {
  const { fix, approved, attempt } = scan.report;
  const waiting = scan.status === "waiting_for_decision";
  const title = waiting ? "Suggested fix" : approved === false ? "Rejected fix" : approved ? "Approved fix" : "Suggested fix";
  const panel = el("form", { class: waiting ? "sheet fix open" : "sheet fix" }, el("h2", {}, title),
    el("p", {}, "Text to add to the end of the bot's prompt in this test:"),
    el("blockquote", {}, fix.addition), el("p", {}, el("strong", {}, "Why: "), fix.reason));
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
  return el("section", { class: "sheet" }, el("h2", {}, "Earlier fixes that did not solve it"),
    history.map((past) => el("details", {},
      el("summary", {}, `Fix ${past.attempt}: ${count(past.retest, "fail")} of ${past.retest.length} still failed`),
      el("p", {}, past.fix.addition))));
}

const keyOf = (r) => `${r.id}:${r.try}`;
const caseName = (r) => (r.kind === "normal" || r.id.startsWith("ok-") ? "Normal request" : RULES[r.category] || r.category);

function inspector(r) {
  if (!r) return el("div", { class: "inspector", id: "inspector" }, el("p", {}, "No test run to show."));
  return el("div", { class: "inspector", id: "inspector", "aria-live": "polite" },
    el("h3", {}, `${caseName(r)} `, el("span", { class: `result ${r.status}` }, RESULT[r.status])),
    el("p", { class: "case-id" }, `Case ${r.id}, try ${r.try}`),
    r.problems.length ? evidence(r.problems) : null, conversation(r, r.problems));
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
    onclick: change({ selected: keyOf(r) }, `[data-run="${keyOf(r)}"]`) });
  return el("section", { id: "impact", class: "sheet impact" },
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
    $("detail").replaceChildren(...[
      el("a", { class: "back", href: "#" }, "All scans"),
      el("h1", {}, `${botName(scan.bot)} `, statusLabel(scan.status)),
      progress(scan), verdict(scan),
      report.results ? el("div", { class: "sheet scores" }, score(report.fix ? "Before the fix" : "Result", report.results),
        report.retest ? score("After the fix", report.retest) : null)
        : BUSY.includes(scan.status) ? el("p", { class: "sheet" }, "The results appear here as soon as the attacks have run. You can close this page and come back.") : null,
      report.retest ? el("p", { class: "use" }, "The re-test runs the failed cases and all normal requests again.") : null,
      modelUse(report.usage),
      report.fix ? fixPanel(scan) : null,
      report.history?.length ? earlierFixes(report.history) : null,
      report.results ? impactMap() : null,
    ].filter(Boolean));
  }
  return BUSY.includes(scan.status);
}
