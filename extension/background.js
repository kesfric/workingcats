// Checks once an hour. Shows at most ONE "Did you apply?" notification per check,
// and never the same job more than once every 2 days.
import { rpc, isDue, today, addDays, myJobsUrl, updateBadge } from "./config.js";

const TWO_DAYS = 2 * 24 * 3600 * 1000;

function schedule() {
  chrome.alarms.create("check", { delayInMinutes: 1, periodInMinutes: 60 });
}
chrome.runtime.onInstalled.addListener(schedule);
chrome.runtime.onStartup.addListener(schedule);
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === "check") check(); });

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message && message.type === "check") {
    check().then(() => reply({ ok: true }));
    return true; // answer later
  }
});

async function check() {
  const { token, nudged = {} } = await chrome.storage.local.get(["token", "nudged"]);
  if (!token) return chrome.action.setBadgeText({ text: "" });

  let me;
  try {
    me = await rpc("get_me", { p_token: token });
  } catch (e) {
    return; // offline: try again next hour
  }
  if (!me) {
    await chrome.storage.local.set({ me: null, broken: true });
    return chrome.action.setBadgeText({ text: "!" });
  }
  await chrome.storage.local.set({ me, broken: false, checkedAt: Date.now() });
  await updateBadge(me);

  const now = Date.now();
  const next = (me.saved || []).filter(isDue).find(s => now - (nudged[s.job_id] || 0) > TWO_DAYS);
  if (!next) return;
  nudged[next.job_id] = now;
  await chrome.storage.local.set({ nudged });
  chrome.notifications.create("apply:" + next.job_id, {
    type: "basic",
    iconUrl: "icons/icon128.png",
    title: "Did you apply? 🐾",
    message: next.job_title || "A job you saved",
    contextMessage: next.department || "workingcats",
    buttons: [{ title: "Yes, I applied ✓" }, { title: "Not yet, remind me in 2 days" }],
    priority: 0,
  });
}

chrome.notifications.onButtonClicked.addListener(async (id, index) => {
  if (!id.startsWith("apply:")) return;
  const jobId = id.slice("apply:".length);
  const { token } = await chrome.storage.local.get("token");
  chrome.notifications.clear(id);
  if (!token) return;
  try {
    const me = await rpc("mark_job", index === 0
      ? { p_token: token, p_job_id: jobId, p_status: "applied" }
      : { p_token: token, p_job_id: jobId, p_status: "planned", p_plan_date: addDays(today(), 2) });
    if (me) {
      await chrome.storage.local.set({ me });
      await updateBadge(me);
    }
  } catch (e) { /* the page still has the buttons */ }
});

chrome.notifications.onClicked.addListener(async id => {
  const { token } = await chrome.storage.local.get("token");
  const jobId = id.startsWith("apply:") ? id.slice("apply:".length) : "";
  chrome.tabs.create({ url: myJobsUrl(token, jobId) });
  chrome.notifications.clear(id);
});
