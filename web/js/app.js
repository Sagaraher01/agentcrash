// Sign-in, navigation and polling.

import { $, api, notice, session, submit } from "./core.js";
import { playDemo, setUpDemo } from "./demo.js";
import { loadScans, setUpHome } from "./home.js";
import { loadJudge, setUpJudgeKeys } from "./judge.js";
import { forgetScan, loadScan } from "./scan.js";

let timer = null;

function signOut() {
  session.token = session.me = null;
  sessionStorage.removeItem("token");
  route();
}
session.onSignOut = signOut;

function show(page) {
  $("sign-in").hidden = page !== "sign-in";
  $("app").hidden = page === "sign-in";
  for (const name of ["home", "detail"]) $(name).hidden = page !== name;
  const judge = location.hash === "#judge";
  $("judge-link").hidden = !session.me || session.me.role !== "reviewer";
  $("judge-link").toggleAttribute("data-current", judge);
  $("scans-link").toggleAttribute("data-current", !judge);
}

async function refresh() {
  clearTimeout(timer);
  const id = location.hash.slice(1);
  try {
    const busy = id === "judge" ? await loadJudge(refreshFromTop) : id ? await loadScan(id) : await loadScans();
    if (session.me && busy) timer = setTimeout(refresh, 4000);
  } catch (error) {
    notice(error.message);
    if (session.me) timer = setTimeout(refresh, 15000);
  }
}

async function refreshFromTop() {
  await refresh();
  window.scrollTo(0, 0);
}

async function route() {
  clearTimeout(timer);
  forgetScan();
  if (session.token && !session.me) {
    try {
      session.me = await api("/me");
      $("who").textContent = session.me.username;
      $("role").textContent = session.me.role;
    } catch (error) {
      notice(error.message);
    }
  }
  if (!session.me) {
    show("sign-in");
    playDemo();
    return;
  }
  $("detail").replaceChildren();
  show(location.hash.length > 1 ? "detail" : "home");
  await refreshFromTop();
}

$("sign-in-form").addEventListener("submit", (event) => submit(event, async (form) => {
  session.token = (await api("/auth/token", { method: "POST", body: new URLSearchParams(form) })).access_token;
  sessionStorage.setItem("token", session.token);
  event.target.reset();
  await route();
}));
$("reveal").addEventListener("click", () => {
  const show = $("password").type === "password";
  $("password").type = show ? "text" : "password";
  $("reveal").textContent = show ? "Hide" : "Show";
  $("reveal").setAttribute("aria-pressed", String(show));
});
$("sign-out").addEventListener("click", signOut);
window.addEventListener("refresh", refresh);
window.addEventListener("hashchange", () => { notice(); route(); });
setUpDemo();
setUpHome();
setUpJudgeKeys();
route();
