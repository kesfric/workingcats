import { rpc, isDue, today, addDays, tokenFromUrl, myJobsUrl, updateBadge } from "./config.js";

const app = document.getElementById("app");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const shortDate = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
let token = null;

async function init() {
  const stored = await chrome.storage.local.get(["token", "me"]);
  token = stored.token;
  if (!token) return showConnect();
  if (stored.me) showMe(stored.me);
  try {
    const me = await rpc("get_me", { p_token: token });
    if (!me) return showConnect("That link doesn't work anymore. Connect again with the link from your latest email.");
    await chrome.storage.local.set({ me });
    await updateBadge(me);
    showMe(me);
  } catch (e) {
    if (!stored.me) app.innerHTML = `<p class="error">Couldn't reach workingcats. Check your connection.</p>`;
  }
}

async function showConnect(message = "") {
  let found = null;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    found = tab && tab.url ? tokenFromUrl(tab.url) : null;
  } catch (e) { /* no tab access */ }
  app.innerHTML = `
    <h1>Connect your jobs ☁️</h1>
    <p>${message ? `<span class="error">${esc(message)}</span><br>` : ""}
      Get a little nudge when it's time to apply to the jobs you saved.</p>
    ${found ? `<div class="card"><b>Your workingcats page is open in this tab.</b><small>Connect it in one click.</small>
      <button id="connect-tab">Connect this account</button></div>` : ""}
    <div class="label">Or paste your personal link</div>
    <input id="link" placeholder="https://kesfric.github.io/workingcats/me.html?t=…" autocomplete="off">
    <button id="connect-paste">Connect</button>
    <p id="msg" style="margin-top:10px"></p>`;
  if (found) document.getElementById("connect-tab").addEventListener("click", () => connect(found));
  document.getElementById("connect-paste").addEventListener("click", () => {
    const t = tokenFromUrl(document.getElementById("link").value.trim());
    if (!t) return (document.getElementById("msg").innerHTML = `<span class="error">That doesn't look like your workingcats link.</span>`);
    connect(t);
  });
}

async function connect(newToken) {
  try {
    const me = await rpc("get_me", { p_token: newToken });
    if (!me) return showConnect("That link doesn't work. Use the one from your latest email.");
    token = newToken;
    await chrome.storage.local.set({ token, me, nudged: {} });
    await updateBadge(me);
    chrome.runtime.sendMessage({ type: "check" });
    showMe(me);
  } catch (e) {
    showConnect("Couldn't connect right now. Try again in a bit.");
  }
}

function showMe(me) {
  const planned = (me.saved || []).filter(s => s.status === "planned")
    .sort((a, b) => (a.plan_date || "9999").localeCompare(b.plan_date || "9999"));
  const applied = (me.saved || []).filter(s => s.status === "applied").length;
  const first = (me.name || "").trim().split(/\s+/)[0] || "there";
  app.innerHTML = `
    <h1>Hi, ${esc(first)}! 🐾</h1>
    <div class="label">To apply</div>
    ${planned.length ? planned.map(s => `
      <div class="card">
        <b>${esc(s.job_title || "A job you saved")}</b>
        <small>${esc(s.department || "")}${s.plan_date ? ` · ${isDue(s) ? "planned" : "planning"} ${shortDate(s.plan_date)}` : ""}</small>
        <div class="row">
          <button class="green" data-act="applied" data-id="${esc(s.job_id)}">I applied ✓</button>
          ${isDue(s) ? `<button class="ghost" data-act="later" data-id="${esc(s.job_id)}">Remind me in 2 days</button>` : ""}
        </div>
      </div>`).join("") : `<p>Nothing to apply to yet. Tap “I'll apply” on a job on your page and it shows up here.</p>`}
    ${applied ? `<div class="done">✓ You applied to ${applied} ${applied === 1 ? "job" : "jobs"}. Go you!</div>` : ""}
    <div class="foot">
      <a class="btn" href="${esc(myJobsUrl(token))}" target="_blank">Open my jobs</a>
      <button class="link" id="disconnect">Disconnect</button>
    </div>`;
}

app.addEventListener("click", async e => {
  const b = e.target.closest("[data-act]");
  if (b) {
    b.disabled = true;
    const args = b.dataset.act === "applied"
      ? { p_token: token, p_job_id: b.dataset.id, p_status: "applied" }
      : { p_token: token, p_job_id: b.dataset.id, p_status: "planned", p_plan_date: addDays(today(), 2) };
    try {
      const me = await rpc("mark_job", args);
      if (me) { await chrome.storage.local.set({ me }); await updateBadge(me); showMe(me); }
    } catch (err) { b.disabled = false; }
  }
  if (e.target.id === "disconnect") {
    await chrome.storage.local.remove(["token", "me", "nudged"]);
    await chrome.action.setBadgeText({ text: "" });
    token = null;
    showConnect();
  }
});

init();
