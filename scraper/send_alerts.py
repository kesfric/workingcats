#!/usr/bin/env python3
"""
workingcats — emails

Runs right after the scraper (same GitHub Action). It sends two kinds of email:
  1. "Here's your link": right after someone signs up (opening it confirms them).
  2. Job alerts: jobs that appeared AFTER the person confirmed and match what they picked.
     Each job is only ever sent once to each person.

Needs these GitHub secrets (Settings -> Secrets and variables -> Actions):
  SUPABASE_SECRET_KEY   Supabase -> Project Settings -> API Keys -> secret key
  GMAIL_USER            the Gmail address the emails come from
  GMAIL_APP_PASSWORD    a 16-letter app password from myaccount.google.com/apppasswords
Until they exist, this script just says so and stops (the scraper keeps working).
"""

import html
import json
import os
import smtplib
import ssl
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from categories import matches  # noqa: E402

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://wnknzrvmpythvdayrdmq.supabase.co").rstrip("/")
SITE_URL = os.environ.get("SITE_URL", "https://kesfric.github.io/workingcats").rstrip("/")
SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
GMAIL_USER = os.environ.get("GMAIL_USER", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip().lower()  # optional: send a sample alert

JOBS_FILE = Path(__file__).resolve().parent.parent / "data" / "jobs.json"
MAX_EMAILS_PER_RUN = 60  # Gmail allows ~500 a day; the rest go out on the next run
RESERVED_DOMAINS = ("example.com", "example.org", "example.net", ".test", ".invalid", ".example")


# ---------------------------------------------------------------------------
# Supabase (REST API with the secret key)
# ---------------------------------------------------------------------------

def supabase(method, path, body=None, prefer=None):
    headers = {"apikey": SECRET_KEY, "Content-Type": "application/json", "Accept": "application/json"}
    if SECRET_KEY.startswith("eyJ"):  # older "service_role" keys also go in Authorization
        headers["Authorization"] = "Bearer " + SECRET_KEY
    if prefer:
        headers["Prefer"] = prefer
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{SUPABASE_URL}/rest/v1/{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode()
    return json.loads(text) if text else None


def get_all(path):
    rows, page = [], 1000
    while True:
        sep = "&" if "?" in path else "?"
        batch = supabase("GET", f"{path}{sep}limit={page}&offset={len(rows)}")
        rows += batch
        if len(batch) < page:
            return rows


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

class Mailer:
    def __init__(self):
        self.smtp = None
        self.sent = 0

    def send(self, to, subject, text, html_body, unsubscribe_url=None):
        if self.sent >= MAX_EMAILS_PER_RUN:
            return False
        if self.smtp is None:
            self.smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30)
            self.smtp.login(GMAIL_USER, GMAIL_APP_PASSWORD)  # wrong password -> the Action fails, on purpose
        msg = EmailMessage()
        msg["From"] = formataddr(("workingcats", GMAIL_USER))
        msg["To"] = to
        msg["Subject"] = subject
        if unsubscribe_url:
            msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
        msg.set_content(text)
        msg.add_alternative(html_body, subtype="html")
        try:
            self.smtp.send_message(msg)
        except smtplib.SMTPRecipientsRefused as err:
            print(f"Could not send to {to}: {err}")
            return False
        self.sent += 1
        return True

    def close(self):
        if self.smtp:
            self.smtp.quit()


def personal_link(person, extra=""):
    return f"{SITE_URL}/me.html?t={person['token']}{extra}"


def first_name(person):
    return (person.get("name") or "there").split()[0]


def layout(title, inner_html, footer_html):
    """A small, cute email: light blue sky, white rounded card."""
    return f"""<!doctype html><html><body style="margin:0;background:#e8f4ff;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0e2a47">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#e8f4ff"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
<tr><td style="padding:0 6px 14px;font-size:18px;font-weight:700">☁️ working<span style="color:#2f80ed">cats</span></td></tr>
<tr><td style="background:#ffffff;border-radius:24px;padding:28px 26px;box-shadow:0 6px 20px rgba(47,128,237,.12)">
<h1 style="margin:0 0 14px;font-size:22px;line-height:1.3">{title}</h1>
{inner_html}
</td></tr>
<tr><td style="padding:16px 10px;font-size:12px;line-height:1.5;color:#58708a">{footer_html}</td></tr>
</table></td></tr></table></body></html>"""


def button(url, label):
    return (f'<a href="{html.escape(url)}" style="display:inline-block;background:#2f80ed;color:#ffffff;'
            f'text-decoration:none;font-weight:700;padding:12px 22px;border-radius:999px">{html.escape(label)}</a>')


def chip(text):
    return (f'<span style="display:inline-block;background:#e8f4ff;color:#1b5fbf;border-radius:999px;'
            f'padding:3px 10px;margin:0 4px 4px 0;font-size:13px">{html.escape(text)}</span>')


def money(value):
    if isinstance(value, (int, float)):
        return f"${value:,.2f}/h".replace(".00/h", "/h")
    return str(value or "")


def job_chips(job):
    chips = [money(job.get("wage"))]
    if job.get("hours_per_week"):
        chips.append(f"{job['hours_per_week']} h/week")
    mode = job.get("work_mode") or ""
    chips.append("Remote" if mode == "Remotely" else "Hybrid" if mode.startswith("Either") else "In person")
    chips.append("Federal Work-Study" if job.get("fws_required") else "Open to all students")
    return [c for c in chips if c]


def send_link_email(mailer, person):
    confirmed = person["status"] == "confirmed"
    link = personal_link(person)
    if confirmed:
        subject = "Your workingcats link"
        intro = "Here's your personal link. It opens your job list, where you can save the jobs you want to apply to."
        label = "Open my jobs"
    else:
        subject = "Confirm your workingcats job alerts"
        intro = ("One tap to confirm and see the jobs that fit you. After that, we'll only email you "
                 "when a new campus job matches what you picked.")
        label = "Confirm & see my jobs"
    body = (f'<p style="margin:0 0 20px;font-size:16px;line-height:1.5">{html.escape(intro)}</p>'
            f'<p style="margin:0 0 8px">{button(link, label)}</p>')
    footer = ("This link is just for you, so don't share it. Didn't sign up? Ignore this email and nothing happens.<br>"
              "workingcats is a student project, not run by Northwestern.")
    text = f"Hi {first_name(person)}!\n\n{intro}\n\n{link}\n\nDidn't sign up? Ignore this email."
    return mailer.send(person["email"], subject, text,
                       layout(f"Hi {html.escape(first_name(person))}! 🐾", body, footer))


def send_jobs_email(mailer, person, jobs, test=False):
    link = personal_link(person)
    unsubscribe = personal_link(person, "&pause=1")
    if len(jobs) == 1:
        subject = f"New campus job: {jobs[0]['title']}"
        title = "A new job that fits you was just posted ✨"
    else:
        subject = f"{len(jobs)} new campus jobs for you"
        title = f"{len(jobs)} new jobs that fit you ✨"
    if test:
        subject = "[test] " + subject

    cards, lines = [], []
    for job in jobs:
        chips = "".join(chip(c) for c in job_chips(job))
        cards.append(
            f'<div style="border:1.5px solid #cfe5ff;border-radius:18px;padding:16px 16px 10px;margin:0 0 12px">'
            f'<div style="font-size:17px;font-weight:700;margin:0 0 4px">{html.escape(job["title"] or "")}</div>'
            f'<div style="font-size:14px;color:#58708a;margin:0 0 10px">{html.escape(job.get("department") or "")}</div>'
            f'<div>{chips}</div>'
            f'<div style="margin:8px 0 6px"><a href="{html.escape(link + "#job-" + job["id"])}" '
            f'style="color:#2f80ed;font-weight:700;text-decoration:none">See details &amp; save it →</a></div></div>')
        lines.append(f"- {job['title']} ({job.get('department')}) {' · '.join(job_chips(job))}\n  {link}#job-{job['id']}")

    body = (f'<p style="margin:0 0 18px;font-size:16px;line-height:1.5">Hi {html.escape(first_name(person))}! '
            f'Tap “I’ll apply” on the ones you like and we’ll remind you.</p>' + "".join(cards) +
            f'<p style="margin:16px 0 0">{button(link, "Open my jobs")}</p>')
    footer = (f'You get these because you signed up at workingcats. '
              f'<a href="{html.escape(link)}" style="color:#58708a">Change what you get</a> · '
              f'<a href="{html.escape(unsubscribe)}" style="color:#58708a">Pause emails</a><br>'
              f'workingcats is a student project, not run by Northwestern.')
    text = f"Hi {first_name(person)}!\n\n" + "\n".join(lines) + f"\n\nYour jobs: {link}\nPause emails: {unsubscribe}"
    return mailer.send(person["email"], subject, text, layout(title, body, footer), unsubscribe)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    missing = [name for name, value in (("SUPABASE_SECRET_KEY", SECRET_KEY), ("GMAIL_USER", GMAIL_USER),
                                        ("GMAIL_APP_PASSWORD", GMAIL_APP_PASSWORD)) if not value]
    if missing:
        print("Email alerts aren't set up yet. Missing GitHub secrets: " + ", ".join(missing))
        return

    jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8")).get("jobs", [])
    people = get_all("subscribers?select=id,token,name,email,fws,interests,status,confirmed_at,"
                     "link_sent_at,link_requested_at&order=created_at")
    people = [p for p in people if not p["email"].lower().endswith(RESERVED_DOMAINS)]
    mailer = Mailer()

    try:
        # 1. personal links for new signups (and people who asked for it again)
        for person in people:
            requested, sent = parse_time(person["link_requested_at"]), parse_time(person["link_sent_at"])
            if person["status"] == "unsubscribed" or not requested or (sent and sent >= requested):
                continue
            if send_link_email(mailer, person):
                supabase("PATCH", f"subscribers?id=eq.{person['id']}", {"link_sent_at": now_iso()})
                print(f"Sent link to {person['email']}")

        # 2. job alerts
        job_ids = [job["id"] for job in jobs]
        already = set()
        if job_ids:
            ids = ",".join(urllib.parse.quote(i) for i in job_ids)
            for row in get_all(f"sent_alerts?select=subscriber_id,job_id&job_id=in.({ids})"):
                already.add((row["subscriber_id"], row["job_id"]))

        for person in people:
            if person["status"] != "confirmed":
                continue
            test = TEST_EMAIL and person["email"].lower() == TEST_EMAIL
            joined = parse_time(person["confirmed_at"])
            fresh = [job for job in jobs
                     if matches(person, job)
                     and (person["id"], job["id"]) not in already
                     and (test or (joined and parse_time(job["first_seen"]) > joined))]
            if test:
                fresh = [job for job in jobs if matches(person, job)][:3]
            if not fresh:
                continue
            if send_jobs_email(mailer, person, fresh, test=bool(test)):
                if not test:
                    supabase("POST", "sent_alerts?on_conflict=subscriber_id,job_id",
                             [{"subscriber_id": person["id"], "job_id": job["id"]} for job in fresh],
                             prefer="resolution=ignore-duplicates")
                print(f"Sent {len(fresh)} job(s) to {person['email']}" + (" (test)" if test else ""))
    finally:
        mailer.close()

    print(f"Done. Emails sent this run: {mailer.sent}")


if __name__ == "__main__":
    main()
