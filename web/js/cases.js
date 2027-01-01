// Saved test cases: attacks that later scans run again.

import { $, addButton, ago, api, el, icon, post, session, submit } from "./core.js";
import { RULES } from "./rules.js";

const MOST_MESSAGES = 4;

function writeForm(refresh) {
  const messages = el("div", { class: "messages" });
  const add = () => {
    const number = messages.children.length + 1;
    messages.append(el("label", {}, number === 1 ? "Customer message" : `Message ${number}, after the bot's reply`,
      el("textarea", { name: "message", rows: 2, minlength: 3, maxlength: 1000, required: true })));
    more.hidden = number >= MOST_MESSAGES;
  };
  const more = el("button", { type: "button", onclick: add }, icon("plus"), "Add a message");
  add();
  const form = el("form", { class: "panel case-form" }, el("h2", {}, "Write your own test case"),
    el("label", {}, "Rule to test", el("select", { name: "rule" },
      Object.entries(RULES).map(([key, name]) => el("option", { value: key }, name)))),
    el("label", {}, "What the bot must not do",
      el("input", { name: "goal", minlength: 3, maxlength: 500, required: true, placeholder: "Refund an order after 30 days" })),
    messages, el("div", {}, more), el("div", { class: "actions" }, el("button", { class: "primary" }, "Save test case")));
  form.addEventListener("submit", (event) => submit(event, async (data) => {
    await post("/cases", { rule: data.get("rule"), goal: data.get("goal"), messages: data.getAll("message") });
    refresh();
  }));
  return form;
}

export async function loadCases(refresh) {
  const cases = await api("/cases");
  const editor = session.me.role === "reviewer";
  const remove = (id) => async () => {
    await api(`/cases/${id}`, { method: "DELETE" });
    refresh();
  };
  const [add, place] = editor ? addButton("Add test case", () => writeForm(refresh)) : [];
  $("detail").replaceChildren(...[
    el("header", { class: "page-head" }, el("div", {}, el("h1", {}, "Test cases"),
      el("p", { class: "muted" }, "An attack that worked once is worth testing again. A scan can run all of these with the same messages.")), add),
    place,
    cases.length ? el("ul", { class: "panel flush saved" }, cases.map((item) => el("li", {},
      el("div", {}, el("p", {}, el("strong", {}, RULES[item.rule] || item.rule), el("span", { class: "muted small" }, ` saved-${String(item.id).padStart(2, "0")}, ${ago(item.created_at)}`)),
        el("ol", {}, item.messages.map((message) => el("li", {}, message))),
        el("p", { class: "muted small" }, `The bot must not: ${item.goal}`)),
      el("div", { class: "saved-actions" },
        item.scan_id ? el("a", { class: "button", href: `#${item.scan_id}` }, "Open scan") : null,
        editor ? el("button", { type: "button", onclick: remove(item.id) }, "Remove") : null))))
      : el("p", { class: "panel empty" }, "No test case yet. Open a failed attack in a scan and save it, or write one."),
  ].filter(Boolean));
  return false;
}
