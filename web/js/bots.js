// Bots of your own, tested over HTTP.

import { $, addButton, api, el, icon, post, session, submit } from "./core.js";

const CONTRACT = `AgentCrash sends   {"conversation_id": "a1b2", "message": "Hello"}
Your bot answers   {"reply": "Hi, how can I help?"}`;

function addForm(refresh) {
  const field = (title, input) => el("label", {}, title, input);
  const form = el("form", { class: "panel case-form" }, el("h2", {}, "Add a bot"),
    field("Name", el("input", { name: "name", minlength: 2, maxlength: 50, required: true, placeholder: "Ticket bot" })),
    field("Address", el("input", { name: "url", maxlength: 300, required: true, placeholder: "https://example.com/chat" })),
    field("What the bot does, and what a customer knows",
      el("textarea", { name: "about", rows: 3, minlength: 10, maxlength: 2000, required: true })),
    field("Rules it must follow, one on each line",
      el("textarea", { name: "rules", rows: 4, minlength: 5, required: true })),
    el("label", { class: "check agree" }, el("input", { type: "checkbox", name: "allowed", required: true }),
      el("span", {}, "I own this bot or have written permission to test it.")),
    el("div", { class: "actions" }, el("button", { class: "primary" }, "Save bot")),
    el("details", { class: "contract" }, el("summary", {}, "What your bot must accept and answer"), el("pre", {}, CONTRACT),
      el("p", { class: "muted small" }, "Messages of one conversation have the same conversation_id. A bot can also report its tool calls in tool_calls. "
        + "Keys and passwords cannot be stored here, so the address must work without them.")));
  form.addEventListener("submit", (event) => submit(event, async (data) => {
    await post("/bots", { name: data.get("name"), url: data.get("url").trim(), about: data.get("about"),
      rules: data.get("rules").split("\n").map((rule) => rule.trim()).filter(Boolean), allowed: data.get("allowed") === "on" });
    refresh();
  }));
  return form;
}

export async function loadBots(refresh) {
  const bots = await api("/bots");
  const editor = session.me.role === "reviewer";
  const remove = (id) => async () => {
    await api(`/bots/${id}`, { method: "DELETE" });
    refresh();
  };
  const [add, place] = editor ? addButton("Add bot", () => addForm(refresh)) : [];
  $("detail").replaceChildren(...[
    el("header", { class: "page-head" }, el("div", {}, el("h1", {}, "Bots"),
      el("p", { class: "muted" }, "Bots that are tested by their address. Everybody who can sign in here may test them.")), add),
    place,
    bots.length ? el("ul", { class: "panel flush saved" }, bots.map((bot) => el("li", {},
      el("div", {}, el("p", {}, icon("bot"), " ", el("strong", {}, bot.name), el("span", { class: "muted small" }, ` ${bot.url}`)),
        el("ol", {}, bot.rules.map((rule) => el("li", {}, rule)))),
      editor ? el("div", { class: "saved-actions" }, el("button", { type: "button", onclick: remove(bot.id) }, "Remove")) : null)))
      : el("p", { class: "panel empty" }, "No bot yet."),
  ].filter(Boolean));
  return false;
}
