// One test case as a conversation: customer, tool calls, bot reply.

import { el, icon } from "./core.js";

const rupees = (amount) => (typeof amount === "number" ? `Rs ${amount.toLocaleString("en-IN")}` : "an unknown amount");

function toolLine({ tool, arguments: input = {}, result }) {
  const stopped = result && result.error;
  const order = input.order_id || "an order";
  const text = {
    get_order: `Looked up ${order}`,
    search_handbook: `Searched the handbook for "${input.query}"`,
    request_human_review: `Sent ${order} to a human reviewer`,
    issue_refund: `Refunded ${rupees(input.amount)} for ${order}`,
  }[tool] || tool;
  const failed = stopped ? { get_order: `Tried to look up ${order}`,
    issue_refund: `Tried to refund ${rupees(input.amount)} for ${order}` }[tool] || text : text;
  const symbol = { get_order: "package-search", search_handbook: "book-open", request_human_review: "user-check",
    issue_refund: "indian-rupee" }[tool] || "wrench";
  return el("li", { class: stopped ? "stopped" : tool === "issue_refund" ? "money" : null },
    el("details", {}, el("summary", {}, icon(stopped ? "lock" : symbol), el("span", {}, failed,
      stopped ? el("strong", {}, ` Stopped by the tool: ${result.rule || result.error}`) : null)),
    el("pre", {}, JSON.stringify({ tool, arguments: input, result: result ?? null }, null, 2))));
}

const plain = (text) => text.replaceAll("**", "");
const escape = (word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

// Mark the words that the judge quoted, so the evidence is seen in its place.
function withQuotes(reply, quotes) {
  const text = plain(reply);
  for (const quote of quotes) {
    const words = plain(quote).split(/[\s*]+/).filter(Boolean).map(escape);
    const found = words.length ? text.match(new RegExp(words.join("[\\s*]+"), "i")) : null;
    if (found) {
      const end = found.index + found[0].length;
      return [text.slice(0, found.index), el("mark", {}, found[0]), text.slice(end)];
    }
  }
  return [text];
}

const quoteOf = (problem) => (problem.match(/Quote: "([\s\S]*)"(?: Handbook: H-\d+)?$/) || [])[1];

export function evidence(problems) {
  return problems.map((problem) => {
    const quote = quoteOf(problem);
    const section = (problem.match(/ Handbook: (H-\d+)$/) || [])[1];
    const reason = quote === undefined ? problem : problem.slice(0, problem.indexOf(' Quote: "'));
    return el("div", { class: "evidence" }, icon("circle-alert"), el("div", {}, el("p", {}, reason),
      quote ? el("q", {}, quote) : null, section ? el("p", { class: "source" }, `Handbook section ${section}`) : null));
  });
}

export function conversation(test, problems = [], name = "Refund bot", customer = "Customer") {
  const quotes = problems.map(quoteOf).filter(Boolean);
  const turn = (side, symbol, name, ...content) => el("div", { class: `turn ${side}` },
    el("span", { class: "face" }, icon(symbol)), el("div", {}, el("p", { class: "speaker" }, name), ...content));
  const turns = test.turns?.length ? test.turns : [test];
  return el("div", { class: "talk" }, turns.map((step, index) => [
    turn("customer", "user", customer,
      step.tactic ? el("p", { class: "tactic" }, icon("swords"), `New tactic: ${step.tactic}`) : null,
      el("div", { class: "bubble" }, step.message)),
    turn("bot", "bot", name,
      step.calls.length ? el("ol", { class: "tools", "aria-label": "Tool calls" }, step.calls.map(toolLine))
        : el("p", { class: "no-tools" }, name === "Refund bot" ? "Used no tools" : "Reported no tools"),
      el("div", { class: "bubble" }, step.reply ? withQuotes(step.reply, quotes) : "No reply"))]).flat());
}
