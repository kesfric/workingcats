# workingcats

Unofficial job alerts for Northwestern on-campus student jobs. Not run by Northwestern.

- **signup.html**: sign up for email alerts (one question at a time)
- **me.html**: your personal page: jobs that fit you, “I'll apply”, “Applied”
- **extension/**: Chrome extension that nudges you about the jobs you said you'd apply to
- **scraper/scrape_jobs.py**: reads the official [Student Job Board](https://app.powerbi.com/view?r=eyJrIjoiMmUwNDhmNjEtMGRhMS00OTlhLWE1NjQtM2VkZjFlYTg3MzNhIiwidCI6IjdkNzZkMzYxLTgyNzctNDcwOC1hNDc3LTY0ZTgzNjZjZDFiYyIsImMiOjN9&pageName=ReportSection) and saves `data/jobs.json`
- **scraper/send_alerts.py**: emails new signups their link and sends job alerts
- **.github/workflows/update-jobs.yml**: runs both every 5 minutes
- **supabase/schema.sql**: the database (subscribers, saved jobs, sent alerts)

## Secrets the workflow needs

Settings → Secrets and variables → Actions → New repository secret:

| Name | Where it comes from |
|---|---|
| `SUPABASE_SECRET_KEY` | Supabase → Project Settings → API Keys → Secret key |
| `GMAIL_USER` | the Gmail address the emails come from |
| `GMAIL_APP_PASSWORD` | myaccount.google.com/apppasswords (needs 2-Step Verification) |

## Chrome extension (for now)

chrome://extensions → turn on Developer mode → Load unpacked → pick the `extension` folder.
