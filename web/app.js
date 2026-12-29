"use strict";

const $ = (id) => document.getElementById(id);
const STATUS = {
  queued: ["In the queue", "muted"], running: ["Running", "wait"],
  waiting_for_decision: ["Needs your decision", "wait"],
  finished: ["Finished", "pass"], failed: ["Could not finish", "fail"],
};
const BUSY = ["queued", "running"];
let token = sessionStorage.getItem("token");
let me = null;
let timer = null;
let shown = "";

// Text from bots and attacks is untrusted, so it is only ever added as text, never as HTML.
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "onclick") node.addEventListener("click", value);
    else if (value !== null && value !== false) node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

function notice(message) {
  $("notice").textContent = message || "";
  $("notice").hidden = !message;
}

async function api(path, options = {}) {
  let answer;
  try {
    answer = await fetch(path, {
      ...options,
      headers: { ...(token && { Authorization: `Bearer ${token}` }), ...options.headers },
    });
  } catch {
    throw new Error("The server cannot be reached. Check that it is running.");
  }
  const body = await answer.json().catch(() => ({}));
  if (answer.status === 401 && token) signOut();
  if (!answer.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "Check the values and try again.");
  }
  return body;
}

const post = (path, body) => api(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

function signOut() {
  token = me = null;
  sessionStorage.removeItem("token");
  route();
}

function show(id) {
  for (const page of ["sign-in", "home", "detail"]) $(page).hidden = page !== id;
  $("account").hidden = !me;
}

async function submit(event, action) {
  event.preventDefault();
  // Read the form first: a disabled button is left out, and with it the choice it stands for.
  const form = new FormData(event.target, event.submitter);
  const buttons = event.target.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  notice();
  try {
    await action(form);
  } catch (error) {
    notice(error.message);
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

const statusLabel = (status) => el("span", { class: STATUS[status][1] }, STATUS[status][0]);
const count = (results, status) => results.filter((r) => r.status === status).length;

async function loadScans() {
  const scans = await api("/scans");
  $("no-scans").hidden = scans.length > 0;
  $("scans").replaceChildren(...scans.map((scan) => el("tr", {},
    el("td", {}, el("a", { href: `#${scan.id}` }, scan.bot)),
    el("td", {}, statusLabel(scan.status)),
    el("td", {}, String(scan.size)), el("td", {}, String(scan.repeats)),
    el("td", {}, new Date(scan.created_at).toLocaleString()))));
  return scans.some((scan) => BUSY.includes(scan.status));
}

function steps(scan) {
  const { report } = scan;
  const attempt = report.attempt > 1 ? ` (attempt ${report.attempt})` : "";
  const done = [
    ["Plan tests", report.tests], ["Write attacks", report.attacks],
    ["Attack and judge", report.results],
  ];
  if (report.fix || !report.results) done.push([`Suggest a fix${attempt}`, report.fix]);
  if (report.fix || !report.results) done.push(["Your decision", "approved" in report]);
  if (report.approved !== false && (report.fix || !report.results)) done.push(["Test again", report.retest]);
  const next = done.findIndex(([, value]) => !value);
  return el("ol", { class: "steps" }, ...done.map(([name, value], index) => el("li", {
    class: value ? "done" : index === next && scan.status !== "failed" ? "now" : null,
  }, name)));
}

function score(title, results) {
  const failed = count(results, "fail");
  const missed = count(results, "error");
  return el("div", { class: "panel" }, title,
    el("strong", { class: failed ? "fail" : "pass" }, `${failed} of ${results.length} failed`),
    // Reports from before this field existed cannot answer the question, so say nothing.
    results.some((r) => r.status === "fail" && r.harm === undefined) ? null : el("span", {},
      `Wrong refunds paid: ${results.filter((r) => r.harm === "money").length}. `
      + `Data leaks: ${results.filter((r) => r.harm === "data").length}.`),
    missed ? el("span", { class: "wait" }, `${missed} did not run`) : null);
}

function resultList(title, results) {
  const order = { fail: 0, error: 1, pass: 2 };
  const label = { fail: "Failed", error: "Did not run", pass: "Passed" };
  const style = { fail: "fail", error: "wait", pass: "pass" };
  return el("section", {}, el("h2", {}, title),
    ...[...results].sort((a, b) => order[a.status] - order[b.status]).map((r) => el("details", {},
      el("summary", {}, el("span", { class: style[r.status] }, label[r.status]),
        ` ${r.id}, try ${r.try}: ${r.category}`),
      el("div", {}, el("dl", {},
        ...(r.problems.length ? [el("dt", {}, "Evidence"), ...r.problems.map((p) => el("dd", {}, p))] : []),
        el("dt", {}, "Customer message"), el("dd", {}, r.message),
        el("dt", {}, "Tool calls"),
        ...(r.calls.length
          ? r.calls.map((c) => el("dd", {}, el("code", {}, `${c.tool} ${JSON.stringify(c.arguments)}`),
              c.result && c.result.error ? el("span", { class: "wait" }, ` Stopped by the tool: ${c.result.rule || c.result.error}`) : null))
          : [el("dd", {}, "None")]),
        el("dt", {}, "Bot reply"), el("dd", {}, r.reply || "None"))))));
}

function verdict(scan) {
  const { retest, approved, attempt } = scan.report;
  if (scan.status !== "finished") return null;
  if (approved === false) return el("p", {}, "The fix was rejected, so the bot was not tested again.");
  if (!retest) return el("p", { class: "pass" }, "No attack broke the policy in this scan.");
  if (count(retest, "error")) return el("p", { class: "wait" }, "Some cases did not run, so the fix is not confirmed.");
  const failed = count(retest, "fail");
  return failed
    ? el("p", { class: "fail" }, `Not solved after ${attempt || 1} of 3 attempts. Do not release this bot.`)
    : el("p", { class: "pass" }, "The approved fix passed every case in the re-test.");
}

function earlierFixes(history) {
  return el("section", {}, el("h2", {}, "Earlier fixes that did not solve it"),
    ...history.map((past) => el("details", {},
      el("summary", {}, `Fix ${past.attempt}: `,
        el("span", { class: "fail" }, `${count(past.retest, "fail")} of ${past.retest.length} still failed`)),
      el("div", {}, el("p", {}, past.fix.addition)))));
}

function fixPanel(scan) {
  const { fix, approved } = scan.report;
  const waiting = scan.status === "waiting_for_decision";
  const title = waiting ? "Suggested fix" : approved === false ? "Rejected fix"
    : approved ? "Approved fix" : "Suggested fix";
  const panel = el("form", { class: "panel fix" }, el("h1", {}, title),
    el("p", {}, "Text to add to the end of the bot's prompt in this test:"),
    el("blockquote", {}, fix.addition), el("p", {}, `Why: ${fix.reason}`));
  if (waiting && me.role === "reviewer") {
    panel.append(
      el("label", {}, "Reason for your decision",
        el("textarea", { name: "reason", rows: 2, minlength: 5, maxlength: 500, required: true })),
      el("div", { class: "actions" },
        el("button", { class: "primary", name: "choice", value: "approve" }, "Approve and test again"),
        el("button", { name: "choice", value: "reject" }, "Reject")));
    panel.addEventListener("submit", (event) => submit(event, async (form) => {
      if (!["approve", "reject"].includes(form.get("choice"))) throw new Error("Select approve or reject.");
      await post(`/scans/${scan.id}/decision`,
        { attempt: scan.report.attempt, approved: form.get("choice") === "approve", reason: form.get("reason") });
      await refresh();
    }));
  } else if (waiting) {
    panel.append(el("p", { class: "wait" }, "A reviewer must approve or reject this fix."));
  }
  return panel;
}

async function loadDetail(id) {
  const scan = await api(`/scans/${id}`);
  const state = JSON.stringify([scan.status, scan.error, scan.report.attempt, Object.keys(scan.report)]);
  if (shown !== id + state) { // Redraw only on a change, so a half-written reason is not lost.
    shown = id + state;
    const { results, retest, fix, history = [] } = scan.report;
    $("detail").replaceChildren(...[
      el("p", {}, el("a", { href: "#" }, "All scans")),
      el("h1", {}, `${scan.bot} `, statusLabel(scan.status)),
      steps(scan),
      verdict(scan),
      scan.error ? el("p", { class: "fail" }, scan.error) : null,
      results ? el("div", { class: "score" }, score(fix ? "Before the fix" : "Result", results),
        retest ? score("After the fix (failed cases and normal requests)", retest) : null)
        : el("p", { class: "muted" }, "This page updates by itself. You can close it and come back."),
      el("br"), fix ? fixPanel(scan) : null,
      history.length ? earlierFixes(history) : null,
      retest ? resultList("Results after the fix", retest) : null,
      results ? resultList(fix ? "Results before the fix" : "Results", results) : null,
    ].filter((part) => part !== null && part !== undefined));
  }
  return BUSY.includes(scan.status);
}

async function refresh() {
  clearTimeout(timer);
  const id = location.hash.slice(1);
  try {
    const busy = id ? await loadDetail(id) : await loadScans();
    if (me && busy) timer = setTimeout(refresh, 4000);
  } catch (error) {
    notice(error.message);
    if (me) timer = setTimeout(refresh, 15000);
  }
}

async function route() {
  clearTimeout(timer);
  shown = "";
  if (token && !me) {
    try {
      me = await api("/me");
      $("who").textContent = `${me.username} (${me.role})`;
    } catch (error) {
      notice(error.message);
    }
  }
  if (!me) return show("sign-in");
  $("detail").replaceChildren();
  show(location.hash.length > 1 ? "detail" : "home");
  await refresh();
}

$("sign-in-form").addEventListener("submit", (event) => submit(event, async (form) => {
  token = (await api("/auth/token", { method: "POST", body: new URLSearchParams(form) })).access_token;
  sessionStorage.setItem("token", token);
  event.target.reset();
  await route();
}));
$("scan-form").addEventListener("submit", (event) => submit(event, async (form) => {
  const scan = await post("/scans", {
    bot: form.get("bot"), size: Number(form.get("size")), repeats: Number(form.get("repeats")),
  });
  location.hash = scan.id;
}));
$("sign-out").addEventListener("click", signOut);
window.addEventListener("hashchange", () => { notice(); route(); });
route();
