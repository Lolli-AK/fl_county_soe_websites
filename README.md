# fl-county-watch

Daily snapshots of the election pages of all 67 Florida Supervisors of
Elections, kept as git history.

<!-- shared:start -->
<!-- Everything between shared:start and shared:end is identical in
     tx-county-watch and fl-county-watch. Edit it in both READMEs at once;
     tests/test_readme_shared.py fails when the two copies differ. -->

## What this repo does

It saves a copy of a fixed list of county election web pages on a schedule and
stores each run as one git commit, so you can see how the pages change over
time, especially before and after an election. The commit history is the
dataset.

There are two sibling repos that work the same way:

| repo | covers |
|---|---|
| [tx-county-watch](https://github.com/Lolli-AK/tx_county_websites) | Texas, 254 counties |
| [fl-county-watch](https://github.com/Lolli-AK/fl_county_soe_websites) | Florida, 67 counties |

This top part of the README is the same in both. What differs by state is under
**State notes** at the bottom.

## What's in the data

`manifest/targets.csv` lists the pages: one row per county and page type.
`manifest/counties.csv` is the county list it was built from.

The page types are `homepage`, `elections`, `voter_registration`, `polling`,
`early_voting`, `results` and `uocava` (military and overseas voters).

Each captured page is a folder, `snapshots/<county>/<page_type>/`, holding three
files:

| file | what it is |
|---|---|
| `page.txt` | the page's visible text. Start here: it has the least noise. |
| `page.html` | the cleaned HTML, for changes to links and layout |
| `meta.json` | URL, redirects, HTTP status, fetch time, content hashes, the two flags below, and any error |

**Gaps are data.** When a county has no separate HTML page of some type (common
for small counties, which often post PDFs instead), its row in `targets.csv` has
an empty `url` and the reason in `notes`, and there is no snapshot folder.

The fetch time is stored only in `meta.json`, so `meta.json` changes on every
run, while `page.txt` and `page.html` change only when the page itself does.

## County attributes

`attributes/county_attributes.csv` has one row per county: FIPS code, population,
registered voters, urban-rural code, website platform, and what the county spent
on elections in fiscal years 2022 to 2025. Both repos use the same columns, so
the two files can be stacked.

Use `fips` to match it to other data; county names are often spelled differently
from one source to another. To match it to the captures here, use
`snapshot_folder`, which is the county's folder name under `snapshots/`.

[`attributes/README.md`](attributes/README.md) gives the source of each column
and what to watch for. **Spending is not measured the same way in the two
states**, so read that first before comparing them.

## The two flags

`meta.json` carries two yes/no flags, both computed from `page.txt`:

- **`noncitizen_voting`**: does the page discuss non-citizen voting (proof of
  citizenship, the SAVE database, and similar)? Ordinary eligibility text such
  as "you must be a U.S. citizen" does not count. It is almost always `false`,
  so read any `true` by hand.
- **`uocava`**: does the page carry information for military and overseas
  voters? This one is common, so it is for comparing counties. A `false` means
  the captured pages don't mention it, not that the county publishes nothing.

Each flag also lists the `terms` that matched. The word lists are narrow on
purpose and live in `scripts/noncitizen.py` and `scripts/uocava.py`. To
recompute either flag across every past snapshot:

```bash
python scripts/scan_noncitizen.py --history --csv noncitizen.csv
python scripts/scan_uocava.py --history --csv uocava.csv
```

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

Requires Python 3.11+ and `git`.

## Run

```bash
.venv/bin/python scripts/snapshot.py                      # every page, then one commit
.venv/bin/python scripts/snapshot.py --no-commit          # write files, don't commit
.venv/bin/python scripts/snapshot.py --county <name>      # one county (repeatable)
.venv/bin/python scripts/snapshot.py --county <name> --page-type results
.venv/bin/python scripts/snapshot.py --resume             # finish an interrupted run
```

Logs go to `logs/` (not committed). You normally don't need to run this
yourself: GitHub Actions does it (see Schedule).

## Reading the history

GitHub Actions commits a new snapshot several times a day, so a local copy goes
out of date quickly. Run `git pull` before reading the history.

```bash
git log --oneline                                       # one line per run
git log -p -- snapshots/<county>/elections/page.txt     # history of one page
git diff <before> <after> -- 'snapshots/**/page.txt'    # everything that changed between two runs
```

Before you count a change as real, check `meta.json`. If `error` is not `null`,
the page wasn't captured properly (for example, a bot check that never cleared),
so leave it out. Filter on `error`, not on `http_status`: some sites answer 403
first and then serve the real page.

## How it works

- **Fetching.** Each page is fetched with a plain HTTP request. If that fails or
  returns an empty JavaScript shell, it is loaded in a headless browser instead.
  `meta.json` records which way was used (`render_mode`).
- **Cleaning.** `scripts/normalize.py` strips markup that changes on every
  request (session tokens, rotating banners, random ids), so a page that hasn't
  changed produces no diff. If an unchanged page shows a diff, the fix belongs
  in `normalize.py`. The two repos' copies are nearly the same (Florida's has
  a few extra rules), so a fix that applies to both states belongs in both.
- **Being polite.** Requests are spaced out and run a few at a time; the
  settings are in `config.json`. The scraper behaves like an ordinary browser
  and never tries to get around a site's bot protection.

## Editing the manifest

No code changes are needed to fix, add or remove a page.

- **Fix a URL.** Edit the row's `url` in `manifest/targets.csv`, then check it
  with `.venv/bin/python scripts/audit_targets.py --county <name>`.
- **Record a gap.** Clear the `url` and give the reason in `notes`.
- **Check your edit.** Run the tests (below).

Rebuilding a county's rows from scratch differs by state; see State notes.

## Tests

```bash
.venv/bin/python -m pytest tests/ -q
```

The tests need no network. They check that the manifest and the snapshot
folders agree, that every gap explains itself, and that known wrong websites are
still rejected.

## Schedule

`.github/workflows/snapshot.yml` runs the scraper:

- every day at 08:00 UTC;
- every 3 hours during an election window, whose dates are set in the workflow
  (setting the repository variable `ELECTION_WINDOW` to `true` turns it on at
  any time);
- every hour on election night.

`.github/workflows/freshness.yml` checks every 3 hours that a run has captured
something recently, and fails (which sends an email) if none has.

## Not included

PDFs, screenshots, crawling whole sites, and alerts when content changes.

## More detail

[`docs/methods.md`](docs/methods.md) is the earlier, longer version of this
README. It covers each cleaning rule, how county websites were found and
checked, and what was learned about bot protection. Its counts are from when it
was written.

<!-- shared:end -->

## State notes: Florida

**Scope.** All 67 counties. `targets.csv` has 469 rows (67 × 7 page types):
413 captured pages and 56 gaps, as of December 2026.

**`homepage` means the Supervisor of Elections' site.** Each Florida county
elects a Supervisor of Elections (SOE) who runs a website separate from the
county government's. This repo follows the SOE site, so every page comes from
the office that runs elections. Almost nothing is on another domain (1
`external` page).

**Most counties publish everything.** 31 of 67 counties have all seven page
types and none has fewer than four, because an SOE office exists only to run
elections.

**Where the homepages came from.** The Florida Division of Elections publishes
a directory of SOE websites. Each URL was checked: `batch = 1` means the
directory's URL was right; `batch = 2` means it was out of date and the live
site was found instead. `counties.csv` also has an `office_city` column, because
some SOE offices are not in the county seat, and either city counts as a match.

**Statewide sites are never county pages.** `registertovoteflorida.gov`,
`floridaelectionwatch.gov` and `dos.fl.gov` look right for a county's row but
are the same for every county. A test rejects them, so a county that only links
to one of them has a gap there.

**Rebuilding a county's rows.** Run the corrections script last; the merge
would otherwise undo the hand corrections.

```bash
.venv/bin/python scripts/discover_homepages.py --county <Name>
.venv/bin/python scripts/discover_pages.py --batch 1 --county <Name>
.venv/bin/python scripts/merge_targets.py --batch 1
.venv/bin/python scripts/_apply_qa_corrections.py
```

**The spreadsheet.** `manifest/fl-county-election-pages.xlsx` is generated from
`targets.csv` by `scripts/export_xlsx.py`. Edit the CSV and regenerate; don't
edit the workbook.

**Election window (2026 general).** Every 3 hours from Oct 20 to Nov 17;
hourly from Nov 3 12:00 to Nov 5 12:00 UTC.

**Other scripts.** Several scripts in `scripts/` are separate analyses
(consistency, language access, election-day digest, vendor and failover
studies) and write to `manifest/`. None of them runs during snapshots.
