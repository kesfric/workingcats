"""Shared rules for job categories ("General Nature of Work") and for matching jobs to people.

The same rules live in assets/config.js for the website. If you change one, change the other.
"""

ANYTHING = "Anything: send me every new job"
SOMETHING_ELSE = "Something else"

# Categories seen on the board so far. New ones are added automatically to
# data/jobs.json ("all_categories") by the scraper.
BASE_CATEGORIES = [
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
]

SMALL_WORDS = {"and", "or", "of", "the", "for", "to", "in", "a", "an", "&"}


def is_standard_category(name):
    """The board's dropdown options are Title Case ("Laboratory Work").
    Things people typed in "Other" usually aren't ("exam proctoring")."""
    if not name:
        return False
    words = [w for w in name.replace(",", " ").split() if w.lower() not in SMALL_WORDS]
    return bool(words) and all(w[0].isupper() for w in words if w[0].isalpha())


def matches(person, job):
    """Should this person hear about this job?"""
    if person.get("fws") == "no" and job.get("fws_required"):
        return False
    interests = set(person.get("interests") or [])
    if not interests or ANYTHING in interests:
        return True
    category = job.get("category") or ""
    if category in interests:
        return True
    return SOMETHING_ELSE in interests and not is_standard_category(category)
