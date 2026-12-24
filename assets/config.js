// workingcats: settings and helpers shared by every page.
// (The Chrome extension has its own copy in extension/config.js.)
window.WC = (() => {
  const SUPABASE_URL = "https://wnknzrvmpythvdayrdmq.supabase.co";
  // Public "publishable" key: it's fine for this to be in the website.
  // It can only call the functions in supabase/schema.sql, never read the tables.
  const SUPABASE_KEY = "sb_publishable_f3hc5yucEWlHMOyEWGj7yQ_PwSdS3HP";
  const JOBS_URL = "https://raw.githubusercontent.com/kesfric/workingcats/main/data/jobs.json";
  const BOARD_URL = "https://app.powerbi.com/view?r=eyJrIjoiMmUwNDhmNjEtMGRhMS00OTlhLWE1NjQtM2VkZjFlYTg3MzNhIiwidCI6IjdkNzZkMzYxLTgyNzctNDcwOC1hNDc3LTY0ZTgzNjZjZDFiYyIsImMiOjN9&pageName=ReportSection";

  // Same rules as scraper/categories.py
  const ANYTHING = "Anything: send me every new job";
  const SOMETHING_ELSE = "Something else";
  const BASE_CATEGORIES = [
    "Administrative & Office Work",
    "Research",
    "Laboratory Work",
    "Technical",
    "Academic Support",
    "Tutorial",
    "Youth Development and Education",
    "Communications and Multi-media Production",
    "Marketing, Communications, Graphic Design, Outreach and Event Support",
    "Program Support and Administration",
  ];
  const SMALL_WORDS = new Set(["and", "or", "of", "the", "for", "to", "in", "a", "an", "&"]);

  function isStandardCategory(name) {
    if (!name) return false;
    const words = name.replace(/,/g, " ").split(/\s+/).filter(w => w && !SMALL_WORDS.has(w.toLowerCase()));
    return words.length > 0 && words.every(w => !/[a-z]/i.test(w[0]) || w[0] === w[0].toUpperCase());
  }

  function matches(person, job) {
    if (person.fws === "no" && job.fws_required) return false;
    const interests = new Set(person.interests || []);
    if (interests.size === 0 || interests.has(ANYTHING)) return true;
    if (interests.has(job.category)) return true;
    return interests.has(SOMETHING_ELSE) && !isStandardCategory(job.category);
  }

  function interestOptions(data) {
    const extra = ((data && data.all_categories) || []).filter(c => !BASE_CATEGORIES.includes(c));
    return [...BASE_CATEGORIES, ...extra.sort(), SOMETHING_ELSE, ANYTHING];
  }

  async function rpc(name, args) {
    const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${name}`, {
      method: "POST",
      headers: { apikey: SUPABASE_KEY, "Content-Type": "application/json" },
      body: JSON.stringify(args),
    });
    const text = await res.text();
    if (!res.ok) {
      let message = text;
      try { message = JSON.parse(text).message || text; } catch (e) { /* not JSON */ }
      throw new Error(message || `Error ${res.status}`);
    }
    return text ? JSON.parse(text) : null;
  }

  async function loadJobs() {
    for (const url of [JOBS_URL, "data/jobs.json"]) {
      try {
        const res = await fetch(url, { cache: "no-cache" });
        if (res.ok) return await res.json();
      } catch (e) { /* try the next one */ }
    }
    return null;
  }

  // Plan dates are Chicago dates (YYYY-MM-DD)
  function today() {
    return new Date().toLocaleDateString("en-CA", { timeZone: "America/Chicago" });
  }
  function addDays(isoDate, days) {
    const d = new Date(isoDate + "T12:00:00");
    d.setDate(d.getDate() + days);
    return d.toISOString().slice(0, 10);
  }
  // "Did you apply?" is due on the planned day, or 3 days after saving if there's no date
  function isDue(saved) {
    if (saved.status !== "planned") return false;
    if (saved.plan_date) return saved.plan_date <= today();
    return Date.now() - new Date(saved.created_at).getTime() >= 3 * 24 * 3600 * 1000;
  }

  return {
    SUPABASE_URL, SUPABASE_KEY, JOBS_URL, BOARD_URL, ANYTHING, SOMETHING_ELSE, BASE_CATEGORIES,
    isStandardCategory, matches, interestOptions, rpc, loadJobs, today, addDays, isDue,
  };
})();
