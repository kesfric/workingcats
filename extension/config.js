// Same settings as assets/config.js on the website.
export const SUPABASE_URL = "https://wnknzrvmpythvdayrdmq.supabase.co";
export const SUPABASE_KEY = "sb_publishable_f3hc5yucEWlHMOyEWGj7yQ_PwSdS3HP"; // public key
export const SITE_URL = "https://kesfric.github.io/workingcats";

export async function rpc(name, args) {
  const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${name}`, {
    method: "POST",
    headers: { apikey: SUPABASE_KEY, "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!res.ok) throw new Error(`workingcats: ${name} failed (${res.status})`);
  const text = await res.text();
  return text ? JSON.parse(text) : null;
}

export function today() {
  return new Date().toLocaleDateString("en-CA", { timeZone: "America/Chicago" });
}

export function addDays(isoDate, days) {
  const d = new Date(isoDate + "T12:00:00");
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

// "Did you apply?" is due on the planned day, or 3 days after saving if there's no date
export function isDue(saved) {
  if (saved.status !== "planned") return false;
  if (saved.plan_date) return saved.plan_date <= today();
  return Date.now() - new Date(saved.created_at).getTime() >= 3 * 24 * 3600 * 1000;
}

export function tokenFromUrl(url) {
  try {
    const u = new URL(url);
    if (u.pathname.endsWith("/me.html")) return u.searchParams.get("t");
  } catch (e) { /* not a URL */ }
  return null;
}

export function myJobsUrl(token, jobId = "") {
  return `${SITE_URL}/me.html?t=${encodeURIComponent(token || "")}${jobId ? "#job-" + jobId : ""}`;
}

export async function updateBadge(me) {
  const due = ((me && me.saved) || []).filter(isDue).length;
  await chrome.action.setBadgeBackgroundColor({ color: "#2f80ed" });
  await chrome.action.setBadgeText({ text: due ? String(due) : "" });
}
