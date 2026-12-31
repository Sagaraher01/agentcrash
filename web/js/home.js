// The overview: open decisions, numbers, chart, table and the form for a new scan.

import { $, BUSY, ago, api, botName, el, exactTime, icon, percent, post, session, statusLabel, submit } from "./core.js";
import { drawChart } from "./chart.js";

const NORMAL_REQUESTS = 4; // The server adds these to every scan.
const REVIEW_GOAL = 30;
let scans = [];
let savedCases = 0;
const ownBot = (form) => (form.get("bot").startsWith("own:") ? Number(form.get("bot").slice(4)) : null);

function updatePreview() {
  const form = new FormData($("scan-form"));
  const attacks = Number(form.get("size")) * Number(form.get("repeats"));
  const own = ownBot(form) !== null;
  $("saved-choice").hidden = own || !savedCases;
  $("size").min = own ? 1 : 0;
  const saved = !own && form.get("saved") ? savedCases * Number(form.get("repeats")) : 0;
  const normal = own ? 0 : NORMAL_REQUESTS * Number(form.get("repeats"));
  $("size-value").textContent = form.get("size");
  $("preview-text").textContent = (own ? `${attacks} test runs with attacks on your bot.`
    : `${attacks + saved + normal} test runs: ${attacks} with new attacks, ${saved ? `${saved} with saved cases, ` : ""}${normal} with normal requests.`)
    + (form.get("turns") === "1" ? "" : " Conversations take longer and cost more.");
}

function result(score) {
  if (!score) return el("span", { class: "muted" }, "Not run");
  const meter = el("span", { class: "meter" }, el("i"));
  meter.firstChild.style.width = `${percent(score)}%`;
  return el("span", { class: "score-cell" }, el("span", {}, `${score.failed} of ${score.total} failed`), meter);
}

function drawTable() {
  const words = $("search").value.trim().toLowerCase();
  const wanted = $("status-filter").value;
  const rows = scans.filter((scan) => botName(scan.bot).toLowerCase().includes(words)
    && (!wanted || (wanted === "busy" ? BUSY.includes(scan.status) : scan.status === wanted)));
  $("no-scans").hidden = rows.length > 0;
  $("no-scans").textContent = scans.length ? "No scan matches this search." : "No scans yet. Start one with New scan.";
  $("scans").replaceChildren(...rows.map((scan) => el("tr", {},
    el("td", {}, el("a", { class: "row-link", href: `#${scan.id}` }, botName(scan.bot)),
      el("span", { class: "muted small" }, `${scan.size} new ${scan.size === 1 ? "attack" : "attacks"}${scan.saved ? " and the saved cases" : ""}, ${scan.repeats} ${scan.repeats === 1 ? "try" : "tries"} each${scan.turns > 1 ? `, up to ${scan.turns} messages` : ""}`)),
    el("td", {}, statusLabel(scan.status)), el("td", {}, result(scan.before)), el("td", {}, result(scan.after)),
    el("td", { title: exactTime(scan.created_at) }, ago(scan.created_at)), el("td", { class: "open" }, icon("chevron-right")))));
}

function drawStats() {
  const sum = (values) => values.reduce((total, value) => total + value, 0);
  const tested = scans.filter((scan) => scan.after);
  const stat = (name, value, note) => el("div", {}, el("dt", {}, name), el("dd", {}, String(value)), el("p", { class: "muted small" }, note));
  $("stats").replaceChildren(
    stat("Scans", scans.length, scans.length === 20 ? "The latest 20" : "In total"),
    stat("Test runs", sum(scans.map((scan) => (scan.before?.total || 0) + (scan.after?.total || 0))), "First test and latest re-test"),
    stat("Problems found", sum(scans.map((scan) => scan.before?.failed || 0)), "Failed runs before a fix"),
    stat("Fixes that worked", `${tested.filter((scan) => !scan.after.failed).length} of ${tested.length}`, "No failure in the re-test"));
}

async function drawQuality() {
  if (session.me.role !== "reviewer") return $("quality").replaceChildren(el("h2", {}, "How a scan works"),
    el("p", { class: "muted" }, "It plans attacks, runs them, and judges each reply. If something fails, it suggests a fix. A reviewer must approve the fix before the bot is tested again."));
  const sum = await api("/reviews/summary");
  const done = Math.min(sum.first_answers / REVIEW_GOAL, 1);
  const track = el("span", { class: "meter progress-meter" }, el("i"));
  track.firstChild.style.width = `${done * 100}%`;
  $("quality").replaceChildren(...[el("h2", {}, "Can you trust the judge?"),
    el("p", { class: "muted" }, "An AI judge can be wrong. Read its cases yourself and measure it."),
    el("p", { class: "big" }, String(sum.first_answers), el("span", { class: "muted" }, ` of about ${REVIEW_GOAL} replies reviewed`)), track,
    sum.waiting ? el("p", { class: "small" }, `${sum.waiting} ${sum.waiting === 1 ? "case needs" : "cases need"} a second look.`) : null,
    el("a", { class: "button", href: "#judge" }, sum.waiting ? "Open second look" : "Review replies")].filter(Boolean));
}

export async function loadScans() {
  scans = await api("/scans");
  const waiting = scans.filter((scan) => scan.status === "waiting_for_decision");
  $("waiting-count").hidden = !waiting.length;
  $("waiting-count").textContent = waiting.length;
  $("attention").replaceChildren(...waiting.map((scan) => el("a", { class: "alert wait", href: `#${scan.id}` }, icon("gavel"),
    el("span", {}, el("strong", {}, `${botName(scan.bot)}: a fix is waiting. `), "Read it and decide."), icon("chevron-right"))));
  drawStats();
  drawChart($("chart"), scans);
  drawTable();
  await drawQuality();
  return scans.some((scan) => BUSY.includes(scan.status));
}

export function setUpHome() {
  const dialog = $("scan-dialog");
  $("new-scan").addEventListener("click", async () => {
    dialog.showModal();
    savedCases = (await api("/cases").catch(() => [])).length;
    const chosen = new FormData($("scan-form")).get("bot");
    $("own-bots").replaceChildren(...(await api("/bots").catch(() => [])).map((bot) => el("label", {},
      el("input", { type: "radio", name: "bot", value: `own:${bot.id}`, checked: chosen === `own:${bot.id}` }), icon("bot"),
      el("span", {}, el("strong", {}, bot.name), bot.url))));
    if (!new FormData($("scan-form")).get("bot")) $("scan-form").querySelector("[value=good]").checked = true;
    $("saved-text").textContent = savedCases === 1 ? "Also run the saved test case" : `Also run the ${savedCases} saved test cases`;
    updatePreview();
  });
  $("close-dialog").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
  $("search").addEventListener("input", drawTable);
  $("status-filter").addEventListener("change", drawTable);
  $("scan-form").addEventListener("input", updatePreview);
  $("scan-form").addEventListener("submit", (event) => submit(event, async (form) => {
    try {
      const own = ownBot(form);
      const scan = await post("/scans", {
        ...(own === null ? { bot: form.get("bot") } : { own_bot_id: own }), size: Number(form.get("size")), repeats: Number(form.get("repeats")),
        turns: Number(form.get("turns")), saved: own === null && savedCases > 0 && form.get("saved") === "on",
      });
      location.hash = scan.id;
    } finally {
      dialog.close(); // An error message would be hidden behind the open dialog.
    }
  }));
  updatePreview();
}
