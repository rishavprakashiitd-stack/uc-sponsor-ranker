"""
Rank the sponsors of Phase 2 ulcerative colitis trials on ClinicalTrials.gov.

The question I'm trying to answer: if BF Labs wanted to talk to UC teams,
who should be at the top of the list? My answer is "the companies running
Phase 2 UC trials right now, or that just finished one", because those are the
teams designing their next trial.

Usage:
    python rank_sponsors.py              # prints the top 15, saves a CSV
    python rank_sponsors.py --top 25
"""

import argparse
import csv
import re
from collections import defaultdict
from datetime import date

import requests

API_URL = "https://clinicaltrials.gov/api/v2/studies"

# How many points a single trial is worth. A sponsor's score is the sum
# over its trials, so a company with several live trials rises to the top.
POINTS_ACTIVE = 3          # recruiting or running: they're busy with UC today
POINTS_JUST_FINISHED = 2   # finished in the last 2 years: next trial is being planned
POINTS_OLDER_FINISHED = 0.5  # finished a while ago: some UC history, not much urgency
# Terminated, withdrawn, suspended or unknown trials get 0 points.

# Universities and hospitals run lots of trials but rarely buy software,
# so their score is scaled down rather than dropped.
NON_INDUSTRY_WEIGHT = 0.25

ACTIVE_STATUSES = {
    "RECRUITING",
    "NOT_YET_RECRUITING",
    "ACTIVE_NOT_RECRUITING",
    "ENROLLING_BY_INVITATION",
}
RECENT_MONTHS = 24


# ---------------------------------------------------------------------------
# 1. Get the trials
# ---------------------------------------------------------------------------

def fetch_trials():
    """Download every Phase 2 UC trial, following the API's page tokens."""
    params = {
        "query.cond": "ulcerative colitis",
        "filter.advanced": "AREA[Phase]PHASE2",  # also matches Phase 1/2 and 2/3
        "pageSize": 200,
    }
    trials = []
    while True:
        response = requests.get(API_URL, params=params, timeout=30)
        response.raise_for_status()
        page = response.json()
        trials.extend(page.get("studies", []))

        next_page = page.get("nextPageToken")
        if not next_page:
            break
        params["pageToken"] = next_page
    return trials


def is_really_uc(study):
    """The API search is fuzzy (it pulls in some Crohn's and other IBD trials),
    so keep a trial only if 'ulcerative colitis' is in its conditions or title."""
    protocol = study["protocolSection"]
    conditions = protocol.get("conditionsModule", {}).get("conditions", [])
    title = protocol["identificationModule"].get("briefTitle", "")
    text = " ".join(conditions + [title]).lower()
    return "ulcerative colitis" in text


# ---------------------------------------------------------------------------
# 2. Turn the raw JSON into something simple
# ---------------------------------------------------------------------------

def months_ago(date_string, today):
    """'2024-05' or '2024-05-17' -> how many months before today. None if missing."""
    if not date_string:
        return None
    year, month = int(date_string[:4]), int(date_string[5:7])
    return (today.year - year) * 12 + (today.month - month)


def simplify(study, today):
    protocol = study["protocolSection"]
    status_info = protocol["statusModule"]
    lead = protocol["sponsorCollaboratorsModule"]["leadSponsor"]

    status = status_info["overallStatus"]
    completed = status_info.get("completionDateStruct", {}).get("date")
    finished_months_ago = months_ago(completed, today)

    if status in ACTIVE_STATUSES:
        stage = "active"
    elif status == "COMPLETED" and finished_months_ago is not None and finished_months_ago <= RECENT_MONTHS:
        stage = "just_finished"
    elif status == "COMPLETED":
        stage = "older_finished"
    else:
        stage = "stopped"

    return {
        "nct_id": protocol["identificationModule"]["nctId"],
        "sponsor": lead["name"],
        "is_industry": lead.get("class") == "INDUSTRY",
        "status": status,
        "stage": stage,
        "start_date": status_info.get("startDateStruct", {}).get("date", ""),
    }


def sponsor_key(name):
    """Group small spelling differences together, e.g. 'Abivax S.A.' and 'Abivax'."""
    name = name.lower()
    name = re.sub(r"[.,]", "", name)
    name = re.sub(r"\b(inc|llc|ltd|limited|corp|corporation|co|gmbh|ag|sa|plc|nv|bv)\b", "", name)
    return " ".join(name.split())


# ---------------------------------------------------------------------------
# 3. Score each sponsor and explain the score
# ---------------------------------------------------------------------------

def plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def score_sponsor(trials):
    stages = [t["stage"] for t in trials]
    active = stages.count("active")
    just_finished = stages.count("just_finished")
    older_finished = stages.count("older_finished")
    recruiting = sum(t["status"] == "RECRUITING" for t in trials)
    is_industry = trials[0]["is_industry"]

    score = (active * POINTS_ACTIVE
             + just_finished * POINTS_JUST_FINISHED
             + older_finished * POINTS_OLDER_FINISHED)
    if not is_industry:
        score *= NON_INDUSTRY_WEIGHT

    latest_start = max((t["start_date"] for t in trials), default="")

    # Build the reason from the same numbers that made the score,
    # so the explanation can never disagree with the ranking.
    reasons = []
    if active:
        text = f"{plural(active, 'trial')} running now"
        if recruiting:
            text += f" ({recruiting} recruiting)"
        reasons.append(text)
    if just_finished:
        reasons.append(f"{just_finished} finished in the last 2 years, so a next trial is likely being planned")
    if (active or just_finished) and older_finished:
        reasons.append(f"plus {older_finished} older completed")
    if not active and not just_finished:
        reasons.append(f"no live trials, {plural(len(trials), 'past trial')}, latest started {latest_start[:4] or 'n/a'}")
    if not is_industry:
        reasons.append("academic/non-profit sponsor, so weighted down as a buyer")

    reason = "; ".join(reasons)
    return {
        "score": round(score, 2),
        "type": "Industry" if is_industry else "Academic/other",
        "active": active,
        "just_finished": just_finished,
        "total_trials": len(trials),
        "latest_start": latest_start,
        "reason": reason[0].upper() + reason[1:],
        "trial_ids": " ".join(t["nct_id"] for t in trials),
    }


def rank_sponsors(trials):
    by_sponsor = defaultdict(list)
    for trial in trials:
        by_sponsor[sponsor_key(trial["sponsor"])].append(trial)

    rows = []
    for group in by_sponsor.values():
        row = score_sponsor(group)
        row["sponsor"] = group[0]["sponsor"]
        rows.append(row)

    # Highest score first. Ties go to whoever started a trial most recently.
    rows.sort(key=lambda r: (r["score"], r["latest_start"]), reverse=True)
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
    return rows


# ---------------------------------------------------------------------------
# 4. Show and save the results
# ---------------------------------------------------------------------------

def print_table(rows, top):
    print(f"\n{'#':>3}  {'Sponsor':<38} {'Score':>5}  Reason")
    print("-" * 110)
    for row in rows[:top]:
        print(f"{row['rank']:>3}  {row['sponsor'][:38]:<38} {row['score']:>5}  {row['reason']}")


def save_csv(rows, path):
    columns = ["rank", "sponsor", "type", "score", "active", "just_finished",
               "total_trials", "latest_start", "reason", "trial_ids"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="Rank sponsors of Phase 2 UC trials.")
    parser.add_argument("--top", type=int, default=15, help="how many sponsors to print")
    parser.add_argument("--out", default="ranked_sponsors.csv", help="where to save the full list")
    args = parser.parse_args()

    today = date.today()
    raw = fetch_trials()
    uc_only = [s for s in raw if is_really_uc(s)]
    trials = [simplify(s, today) for s in uc_only]
    rows = rank_sponsors(trials)

    print(f"Fetched {len(raw)} Phase 2 trials, kept {len(uc_only)} that are about UC, "
          f"from {len(rows)} sponsors (as of {today}).")
    print_table(rows, args.top)
    save_csv(rows, args.out)
    print(f"\nFull list saved to {args.out}")


if __name__ == "__main__":
    main()
