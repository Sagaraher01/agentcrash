// Start a scan and list earlier ones.

import { $, BUSY, api, botName, el, post, statusLabel, submit } from "./core.js";

const NORMAL_REQUESTS = 4; // The server adds these to every scan.

function updatePreview() {
  const form = new FormData($("scan-form"));
  const attacks = Number(form.get("size"));
  const tries = Number(form.get("repeats"));
  $("size-value").textContent = attacks;
  $("preview").replaceChildren(...Array.from({ length: (attacks + NORMAL_REQUESTS) * tries }, (_, index) =>
    el("i", { class: index < attacks * tries ? "attack" : "normal" })));
  $("preview-text").textContent = `${(attacks + NORMAL_REQUESTS) * tries} test runs: ${attacks * tries} ${attacks * tries === 1 ? "attack" : "attacks"} `
    + `and ${NORMAL_REQUESTS * tries} normal requests, so a fix cannot make the bot refuse everybody.`;
}

function bar(score, label) {
  if (!score) return el("span", { class: "bar empty" });
  const meter = el("span", { class: "meter" }, el("i"));
  meter.firstChild.style.width = `${(100 * score.failed) / Math.max(score.total, 1)}%`;
  return el("span", { class: "bar" }, el("span", {}, `${label}: ${score.failed} of ${score.total} failed`), meter);
}

const started = (scan) => new Date(scan.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

export async function loadScans() {
  const scans = await api("/scans");
  $("no-scans").hidden = scans.length > 0;
  $("scans").replaceChildren(...scans.map((scan) => el("li", {},
    el("a", { href: `#${scan.id}` },
      el("span", { class: "scan-name" }, el("strong", {}, botName(scan.bot)), el("span", {}, started(scan))),
      statusLabel(scan.status), bar(scan.before, "Before"), bar(scan.after, "After")))));
  $("attention").replaceChildren(...scans.filter((scan) => scan.status === "waiting_for_decision")
    .map((scan) => el("a", { class: "attention", href: `#${scan.id}` },
      el("strong", {}, `${botName(scan.bot)} is waiting for you`), " Read the suggested fix and decide.")));
  return scans.some((scan) => BUSY.includes(scan.status));
}

export function setUpHome() {
  $("scan-form").addEventListener("input", updatePreview);
  $("scan-form").addEventListener("submit", (event) => submit(event, async (form) => {
    const scan = await post("/scans", {
      bot: form.get("bot"), size: Number(form.get("size")), repeats: Number(form.get("repeats")),
    });
    location.hash = scan.id;
  }));
  updatePreview();
}
