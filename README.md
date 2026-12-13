# UC Phase 2 sponsor ranker

A small script that pulls every Phase 2 ulcerative colitis (UC) trial from the
[ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api) and ranks the
sponsors behind them, with a short reason for each position.

## Run it

```bash
pip install -r requirements.txt
python rank_sponsors.py            # top 15 in the terminal, full list in ranked_sponsors.csv
python rank_sponsors.py --top 30   # show more
```

It needs Python 3.9+ and an internet connection. No API key is needed.

## What it does

1. **Fetch.** Asks the API for trials with the condition "ulcerative colitis" and
   phase "PHASE2", following the page tokens until every page is downloaded.
   The phase filter also returns combined Phase 1/2 and Phase 2/3 trials. I kept
   them, because they are still Phase 2 work.
2. **Clean.** The API search is fuzzy and also returns some Crohn's, IBD and
   unrelated trials. I keep a trial only if "ulcerative colitis" appears in its
   conditions or its title. On the day I ran it, that kept 366 of 383 trials.
3. **Group.** Groups trials by lead sponsor, ignoring small spelling differences
   such as "Inc." or "S.A.".
4. **Score and rank.** Gives each sponsor a score (see below), sorts by score,
   and writes a reason built from the same numbers.

## How the ranking works

The question I asked was: **which sponsors are most likely to be planning a
trial soon, and so most likely to care about better trial design?**

Each trial earns points for its sponsor:

| Trial status | Points | Why |
|---|---|---|
| Running now (recruiting, not yet recruiting, active, by invitation) | 3 | They are working on UC today |
| Completed in the last 24 months | 2 | The next trial, often Phase 3, is probably being designed now |
| Completed longer ago | 0.5 | Some UC history, but less urgency |
| Terminated, withdrawn, suspended or unknown | 0 | No signal of current activity |

A sponsor's score is the sum over its trials. Universities and hospitals have
their score multiplied by 0.25: they run many trials but rarely buy software, so
I push them down without removing them. Ties go to the sponsor with the most
recent trial start date.

All the weights sit as constants at the top of `rank_sponsors.py`, so you can
change them in one place.

## Output

The terminal shows the top N. `ranked_sponsors.csv` has every sponsor with these
columns: rank, sponsor, type, score, active and recently finished trial counts,
total trials, latest start date, reason, and the NCT IDs, so every row can be
checked against the registry.

## Limitations

- **Subsidiaries aren't merged.** For example, Janssen counts separately from
  Johnson & Johnson, and Genentech separately from Roche.
- **Company size isn't measured.** Big pharma and a 20-person biotech score the
  same for the same trials, though they are very different customers.
- **Only the lead sponsor is counted.** Collaborators and CROs are ignored.
- **Registry data can be stale.** "Unknown" status means the sponsor hasn't
  updated the record in a long time.
- **Results change daily** as the registry updates, so rankings depend on the
  run date, which the script prints.

## What I'd add next

- A small-biotech boost, because those teams are less likely to have large
  in-house statistics groups.
- Extra credit for adaptive or seamless Phase 2/3 designs.
- Mapping subsidiaries to their parent company.
- A `--since` filter, to look only at trials started after a given year.
