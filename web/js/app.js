// Sign-in, navigation and polling.

import { $, api, notice, session, submit } from "./core.js";
import { loadCases } from "./cases.js";
import { loadBots } from "./bots.js";
import { loadScans, setUpHome } from "./home.js";
import { loadLive } from "./live.js";
import { loadJudge, setUpJudgeKeys } from "./judge.js";
import { forgetScan, loadScan } from "./scan.js";
import { shakeBot, startShowcase, stopShowcase } from "./showcase.js";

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
  const { hash } = location;
  $("judge-link").hidden = !session.me || session.me.role !== "reviewer";
  $("judge-link").toggleAttribute("data-current", hash === "#judge");
  $("cases-link").toggleAttribute("data-current", hash === "#cases");
  $("live-link").toggleAttribute("data-current", hash === "#live");
  $("bots-link").toggleAttribute("data-current", hash === "#bots");
  $("scans-link").toggleAttribute("data-current", !["#judge", "#cases", "#bots", "#live"].includes(hash));
}

async function refresh() {
  clearTimeout(timer);
  const id = location.hash.slice(1);
  try {
    const busy = id === "judge" ? await loadJudge(refreshFromTop) : id === "cases" ? await loadCases(refreshFromTop)
      : id === "live" ? await loadLive()
      : id === "bots" ? await loadBots(refreshFromTop)
      : id ? await loadScan(id) : await loadScans();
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
      const { username, role } = session.me;
      const title = role[0].toUpperCase() + role.slice(1);
      $("avatar").textContent = username[0].toUpperCase();
      $("who").textContent = $("menu-name").textContent = username;
      $("role").textContent = title;
      $("menu-role").textContent = role === "reviewer" ? "Reviewer, can approve fixes" : "Member, can start scans";
    } catch (error) {
      notice(error.message);
    }
  }
  if (!session.me) {
    show("sign-in");
    startShowcase();
    return;
  }
  stopShowcase();
  $("detail").replaceChildren();
  show(location.hash.length > 1 ? "detail" : "home");
  await refreshFromTop();
}

$("sign-in-form").addEventListener("submit", (event) => submit(event, async (form) => {
  try {
    session.token = (await api("/auth/token", { method: "POST", body: new URLSearchParams(form) })).access_token;
  } catch (error) {
    shakeBot();
    throw error;
  }
  sessionStorage.setItem("token", session.token);
  event.target.reset();
  await route();
}));
$("reveal").addEventListener("click", () => {
  const show = $("password").type === "password";
  $("password").type = show ? "text" : "password";
  $("reveal").setAttribute("aria-label", show ? "Hide password" : "Show password");
  $("reveal").setAttribute("aria-pressed", String(show));
});

function toggleMenu(open) {
  $("profile-menu").hidden = !open;
  $("profile").setAttribute("aria-expanded", String(open));
}
$("profile").addEventListener("click", () => toggleMenu($("profile-menu").hidden));
document.addEventListener("click", (event) => { if (!event.target.closest(".profile")) toggleMenu(false); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape") toggleMenu(false); });

function setSide(open) {
  $("app").toggleAttribute("data-slim", !open);
  localStorage.setItem("side", open ? "open" : "slim");
  const label = open ? "Close the menu" : "Open the menu";
  $("side-toggle").setAttribute("aria-expanded", String(open));
  $("side-toggle").setAttribute("aria-label", label);
  $("side-toggle").title = label;
}
$("side-toggle").addEventListener("click", () => setSide($("app").hasAttribute("data-slim")));
setSide(localStorage.getItem("side") !== "slim");

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("theme", theme);
  const other = theme === "dark" ? "light" : "dark";
  $("theme-icon").setAttribute("href", `icons.svg#${other === "dark" ? "moon" : "sun"}`);
  $("theme-label").textContent = other === "dark" ? "Dark theme" : "Light theme";
}
$("theme").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
setTheme(localStorage.getItem("theme") === "dark" ? "dark" : "light");
$("sign-out").addEventListener("click", () => { toggleMenu(false); signOut(); });
window.addEventListener("refresh", refresh);
window.addEventListener("hashchange", () => { notice(); route(); });
setUpHome();
setUpJudgeKeys();
route();
