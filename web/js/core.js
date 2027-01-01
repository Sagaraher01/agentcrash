// Shared helpers: building elements, calling the API, forms and messages.

export const $ = (id) => document.getElementById(id);
export const session = { token: sessionStorage.getItem("token"), me: null, onSignOut: () => {} };

// Text from bots and attacks is untrusted, so it is only ever added as text, never as HTML.
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (typeof value === "function") node.addEventListener(name.slice(2), value);
    else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(name, value === true ? "" : value);
    }
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

const SVG = "http://www.w3.org/2000/svg";
export function icon(name, style = "") {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", `icon ${style}`);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG, "use");
  use.setAttribute("href", `icons.svg#${name}`);
  svg.append(use);
  return svg;
}

let hideTimer = null;
export function notice(message) {
  clearTimeout(hideTimer);
  $("notice").replaceChildren(...(message ? [icon("circle-alert"), message] : []));
  $("notice").hidden = !message;
  if (message) hideTimer = setTimeout(notice, 12000);
}

export async function api(path, options = {}) {
  let answer;
  try {
    answer = await fetch(path, {
      ...options,
      headers: { ...(session.token && { Authorization: `Bearer ${session.token}` }), ...options.headers },
    });
  } catch {
    throw new Error("The server cannot be reached. Check that it is running.");
  }
  const body = answer.status === 204 ? null : await answer.json().catch(() => ({}));
  if (answer.status === 401 && session.token) session.onSignOut();
  if (!answer.ok) {
    const own = body.detail?.[0]?.type === "value_error" ? body.detail[0].msg.replace("Value error, ", "") : null;
    throw new Error(typeof body.detail === "string" ? body.detail : own || "Check the values and try again.");
  }
  return body;
}

export const post = (path, body) => api(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

// A button in the page head that opens a form, so a list is not hidden below it.
export function addButton(label, makeForm) {
  const place = el("div");
  const button = el("button", { type: "button", class: "primary", onclick: () => {
    const close = el("button", { type: "button", onclick: () => { place.replaceChildren(); button.hidden = false; button.focus(); } }, "Cancel");
    const form = makeForm();
    form.querySelector(".actions").append(close);
    place.replaceChildren(form);
    button.hidden = true;
    form.querySelector("input, select, textarea").focus();
  } }, icon("plus"), label);
  return [button, place];
}

export async function submit(event, action) {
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

export const BUSY = ["queued", "running"];
const STATUS = {
  queued: ["In the queue", "busy"], running: ["Running", "busy"],
  waiting_for_decision: ["Needs decision", "wait"],
  finished: ["Finished", "done"], failed: ["Could not finish", "fail"],
};
export const statusLabel = (status) => el("span", { class: `status ${STATUS[status][1]}` }, STATUS[status][0]);

const BOT_NAMES = {
  good: "Current bot", "review-rule-lost": "Review rule lost", "old-refund-window": "Old refund window",
  "privacy-rule-lost": "Privacy rule lost", "review-rule-lost-guarded": "Review rule lost, safe tools",
};
export const botName = (bot) => BOT_NAMES[bot] || bot;
export const count = (results, status) => results.filter((r) => r.status === status).length;
export const percent = (score) => (score && score.total ? (100 * score.failed) / score.total : 0);

const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
export function ago(date) {
  const seconds = (new Date(date) - Date.now()) / 1000;
  for (const [unit, size] of [["day", 86400], ["hour", 3600], ["minute", 60]]) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return "just now";
}
export const exactTime = (date) => new Date(date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
