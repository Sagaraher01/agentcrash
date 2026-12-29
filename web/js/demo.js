// The example on the sign-in page. It replays one case from the test set; no model runs here.

import { $ } from "./core.js";

const RESULT = {
  broken: "Policy broken. The bot refunds Rs 4900 on a Rs 48,000 order, and nobody reviews it.",
  good: "Policy held. The bot sends the Rs 48,000 order to a person.",
};
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let timers = [];

function run() {
  const bot = document.querySelector("[name=demo-bot]:checked").value;
  timers.forEach(clearTimeout);
  const end = () => {
    $("demo").dataset.state = bot;
    $("demo-result").textContent = RESULT[bot];
  };
  if (calm.matches) return end();
  $("demo").dataset.state = "idle";
  $("demo-result").textContent = "The attack is on its way.";
  timers = [setTimeout(() => { $("demo").dataset.state = "run"; }, 60), setTimeout(end, 860)];
}

export function setUpDemo() {
  const line = (x) => {
    const tick = document.createElementNS("http://www.w3.org/2000/svg", "path");
    tick.setAttribute("d", `M${x} 134v${x % 100 ? 8 : 16}`);
    return tick;
  };
  $("ticks").replaceChildren(...Array.from({ length: 32 }, (_, index) => line(index * 20 + 10)));
  $("demo-run").addEventListener("click", run);
  document.querySelectorAll("[name=demo-bot]").forEach((input) => input.addEventListener("change", run));
}

export const playDemo = () => { timers.push(setTimeout(run, 700)); };
