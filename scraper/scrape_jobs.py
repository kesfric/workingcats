#!/usr/bin/env python3
"""
workingcats — job board scraper

Reads the official Northwestern University Student Job Board (a public
Power BI report) through the same API the page itself uses, and saves a
clean list of jobs to data/jobs.json.

Run it from the root of the repo:
    python3 scraper/scrape_jobs.py

No packages to install: only Python's standard library.
"""

import gzip
import json
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from categories import BASE_CATEGORIES, is_standard_category  # noqa: E402

# ---------------------------------------------------------------------------
# Where the data comes from
# ---------------------------------------------------------------------------

BOARD_URL = (
    "https://app.powerbi.com/view?r=eyJrIjoiMmUwNDhmNjEtMGRhMS00OTlhLWE1NjQtM2VkZjFlYTg3MzNhIiwidCI6"
    "IjdkNzZkMzYxLTgyNzctNDcwOC1hNDc3LTY0ZTgzNjZjZDFiYyIsImMiOjN9&pageName=ReportSection"
)
API_URL = (
    "https://wabi-us-north-central-l-primary-api.analysis.windows.net"
    "/public/reports/querydata?synchronous=true"
)
# The "k" inside the base64 r= of the board URL. It is public: anyone with the link has it.
RESOURCE_KEY = "2e048f61-0da1-499a-a564-3edf1ea8733a"
MODEL_ID = 916214
DATASET_ID = "74beb7eb-4dde-4c13-a178-5a4fd4a31175"
REPORT_ID = "558f7c62-5859-4341-b905-c0fe1de20b72"
VISUAL_ID = "60cee73b6e2f0eda7a8a"  # the "Campus Jobs" table on the board
ENTITY = "Campus Jobs - Admin list"
MAX_ROWS = 500

# (column name in Power BI, key in jobs.json)
FIELDS = [
    ("Job ID", "id"),
    ("Position Name", "title"),
    ("Official Job Code/Title", "job_code"),
    ("Department Name", "department"),
    ("Division or School", "school"),
    ("Location", "location"),
    ("Building or Address", "building"),
    ("Federal Work-Study", "fws"),
    ("Hourly Wage", "wage"),
    ("Hours per week", "hours_per_week"),
    ("Positions Available", "openings"),
    ("Posted Date", "posted"),
    ("Approximate Start Date", "start"),
    ("Approximate End", "end"),
    ("Duties location", "work_mode"),
    ("General Nature of Work", "category"),
    ("Job Description", "description"),
    ("Job Responsibilities", "responsibilities"),
    ("Qualifications", "qualifications"),
    ("Candidates should provide", "how_to_apply"),
    ("Email contact", "contact_email"),
    ("Supervisor Job Title", "supervisor_title"),
]

FWS_REQUIRED = "Federal Work-Study Required"
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "jobs.json"


# ---------------------------------------------------------------------------
# 1. Ask the API for the data
# ---------------------------------------------------------------------------

def build_query(columns):
    """The same JSON the board sends, but asking for every column we want."""
    return {
        "version": "1.0.0",
        "queries": [{
            "Query": {"Commands": [{"SemanticQueryDataShapeCommand": {
                "Query": {
                    "Version": 2,
                    "From": [{"Name": "c", "Entity": ENTITY, "Type": 0}],
                    "Select": [
                        {"Column": {"Expression": {"SourceRef": {"Source": "c"}}, "Property": col},
                         "Name": "c." + col}
                        for col in columns
                    ],
                },
                "Binding": {
                    "Primary": {"Groupings": [{"Projections": list(range(len(columns)))}]},
                    "DataReduction": {"DataVolume": 3, "Primary": {"Window": {"Count": MAX_ROWS}}},
                    "Version": 1,
                },
                "ExecutionMetricsKind": 1,
            }}]},
            "QueryId": "",
            "ApplicationContext": {
                "DatasetId": DATASET_ID,
                "Sources": [{"ReportId": REPORT_ID, "VisualId": VISUAL_ID}],
            },
        }],
        "cancelQueries": [],
        "modelId": MODEL_ID,
    }


def fetch(body, attempts=3):
    data = json.dumps(body, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "Accept-Encoding": "gzip",
        "X-PowerBI-ResourceKey": RESOURCE_KEY,
        "Origin": "https://app.powerbi.com",
        "Referer": "https://app.powerbi.com/",
        "User-Agent": "Mozilla/5.0 (compatible; workingcats-jobs/1.0)",
    }
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(API_URL, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
            # The server sometimes compresses even when not asked, so check the bytes too.
            if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            elif encoding == "deflate":
                raw = zlib.decompress(raw)
            return json.loads(raw.decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            print(f"Attempt {attempt} failed: {err}", file=sys.stderr)
            if attempt == attempts:
                raise
            time.sleep(5 * attempt)


# ---------------------------------------------------------------------------
# 2. Unpack Power BI's compressed format (DSR) into plain rows
# ---------------------------------------------------------------------------

def decode(response):
    """
    Each row in DM0 has "C" (its values), and maybe:
      "R" = bitmask of columns that repeat the previous row (left out of C)
      "Ø" = bitmask of columns that are empty (left out of C)
    Text columns are stored as a position in a list inside ValueDicts.
    """
    result = response["results"][0]["result"]
    dsr = result.get("data", {}).get("dsr", {})
    if "DS" not in dsr:
        raise RuntimeError("Unexpected answer from Power BI: " + json.dumps(result)[:500])
    ds = dsr["DS"][0]
    if not ds.get("IC", True):
        raise RuntimeError(f"More than {MAX_ROWS} jobs: the answer came back incomplete.")

    rows = ds.get("PH", [{}])[0].get("DM0", [])
    if not rows:
        return []
    value_dicts = ds.get("ValueDicts", {})
    schema = rows[0]["S"]

    decoded, previous = [], [None] * len(schema)
    for row in rows:
        repeat_mask = row.get("R", 0)
        null_mask = row.get("\u00d8", 0)
        values = iter(row.get("C", []))
        current = []
        for i, col in enumerate(schema):
            if repeat_mask >> i & 1:
                value = previous[i]
            elif null_mask >> i & 1:
                value = None
            else:
                value = next(values)
                if "DN" in col and isinstance(value, int):
                    value = value_dicts[col["DN"]][value]
            current.append(value)
        leftover = next(values, None)
        if leftover is not None:
            raise RuntimeError("Row had more values than expected: the format may have changed.")
        decoded.append(current)
        previous = current
    return decoded


# ---------------------------------------------------------------------------
# 3. Clean up and save
# ---------------------------------------------------------------------------

def clean_text(value):
    if not isinstance(value, str):
        return value
    value = value.replace("\u00a0", " ").replace("\r\n", "\n").replace("\t", " ")
    lines = [" ".join(line.split()) for line in value.split("\n")]
    return "\n".join(lines).strip()


def to_number(value):
    if isinstance(value, str):
        try:
            return float(value) if "." in value else int(value)
        except ValueError:
            return value
    return value


def to_job(row):
    job = {key: clean_text(value) for (_, key), value in zip(FIELDS, row)}
    for key in ("wage", "hours_per_week", "openings"):
        job[key] = to_number(job[key])
    if isinstance(job["posted"], (int, float)):
        # Power BI sends dates as milliseconds since 1970 (UTC).
        job["posted"] = datetime.fromtimestamp(job["posted"] / 1000, timezone.utc).isoformat()
    job["fws_required"] = job["fws"] == FWS_REQUIRED
    return job


def load_previous():
    if OUTPUT.exists():
        try:
            return json.loads(OUTPUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"jobs": []}


def main():
    columns = [column for column, _ in FIELDS]
    response = fetch(build_query(columns))
    jobs = [to_job(row) for row in decode(response)]

    previous = load_previous()
    old_jobs = previous.get("jobs", [])
    if not jobs and old_jobs:
        # An empty answer is more likely a broken scraper than an empty board.
        sys.exit("Got 0 jobs but had jobs before. Not overwriting data/jobs.json.")

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    first_seen = {job["id"]: job.get("first_seen") for job in old_jobs}
    for job in jobs:
        job["first_seen"] = first_seen.get(job["id"]) or now
    jobs.sort(key=lambda job: job["id"], reverse=True)  # IDs grow over time: newest first

    new_ids = [job["id"] for job in jobs if job["id"] not in first_seen]
    closed_ids = [job_id for job_id in first_seen if job_id not in {job["id"] for job in jobs}]

    if jobs == old_jobs and "all_categories" in previous:
        print(f"No changes ({len(jobs)} jobs).")
        return

    categories = {}
    for job in jobs:
        if job["category"]:
            categories[job["category"]] = categories.get(job["category"], 0) + 1
    # Every real category ever seen, so the signup form's list grows by itself
    all_categories = set(previous.get("all_categories", [])) | set(BASE_CATEGORIES)
    all_categories |= {name for name in categories if is_standard_category(name)}

    output = {
        "source": BOARD_URL,
        "updated_at": now,
        "count": len(jobs),
        "fws_required_count": sum(job["fws_required"] for job in jobs),
        "open_to_all_count": sum(not job["fws_required"] for job in jobs),
        "categories": [
            {"name": name, "count": count}
            for name, count in sorted(categories.items(), key=lambda item: (-item[1], item[0]))
        ],
        "all_categories": sorted(all_categories),
        "jobs": jobs,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(jobs)} jobs. New: {new_ids or 'none'}. Closed: {closed_ids or 'none'}.")


if __name__ == "__main__":
    main()
