#!/usr/bin/env python3
"""Check whether each county states the key operational facts, and states them right.

Four facts a voter needs, checked per county across every captured page:

    poll hours              statutory in Florida, so any deviation is an error
    next election date      the general following the primary
    registration deadline   book closing, set centrally per election
    early voting window     bounded by statute; counties choose within the bounds

Two checks per fact:

  * **against the authoritative value** (below). This is what makes all 67 counties
    checkable. A pure county-vs-itself check is barely possible: a county can only
    contradict itself where it states the same fact on two or more pages, and on
    this corpus that is 7-20 counties depending on the fact.
  * **internally**, where a county does state a fact more than once.

Three outcomes per (county, fact): `matches`, `conflicts`, `not stated`. "Not stated"
is a finding in its own right, not missing data — a county that never tells you when
the polls close has a coverage gap regardless of consistency.

Every row carries the matched text, so no cell has to be taken on trust.

AUTHORITATIVE VALUES ARE A CONFIG, NOT A CLAIM. `EXPECTED` below is the one place
they live. Poll hours (7 a.m.-7 p.m.) are statutory and safe; the dates come from the
2026 calendar were VERIFIED on 2026-08-25 against the Division of Elections calendar
PDF — see the citation on the EXPECTED block. Getting these wrong would turn correct
counties into false positives, so they live in one editable block rather than being
scattered through the regexes, and the source is named beside them.

Usage:
    python scripts/check_consistency.py
    python scripts/check_consistency.py --out manifest/fl-consistency.csv
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPS = ROOT / "snapshots"
MANIFEST = ROOT / "manifest" / "targets.csv"
OUT = ROOT / "manifest" / "fl-consistency.csv"

# --------------------------------------------------------------------------- #
# The authoritative values. VERIFY THESE before publishing anything.
# --------------------------------------------------------------------------- #
# VERIFIED 2026-08-25 against the Florida Division of Elections "Election Dates and
# Activities Calendar, 2026 Election Cycle" (files.floridados.gov/media/711204/
# 2026-calendar-20260713.pdf). Quoted entries for the General Election:
#   "Voter Registration Deadline (book closing)  October 5, 2026"
#   "Early Voting - Mandatory (8-day period) (A county may offer up to 6 more days
#    of voting days)  October 24 - 31, 2026"
#   "General Election Day  November 3, 2026"
# The same calendar gives the PRIMARY's book closing as July 20, 2026 and its
# mandatory early voting as August 8-15, 2026 — which is exactly what the counties
# flagged below still display, confirming those are stale rather than wrong.
EXPECTED = {
    # Florida statute sets polling hours statewide; a county stating anything else
    # is simply wrong, which makes this the cleanest of the four checks.
    "poll_hours": {"label": "7 a.m. - 7 p.m.", "authority": "Fla. Stat. 100.011"},
    "election_date": {"label": "November 3, 2026",
                      "authority": "FL DOE 2026 calendar, General Election Day"},
    "registration_deadline": {"label": "October 5, 2026",
                              "authority": "FL DOE 2026 calendar, book closing"},
    # The mandatory core is Oct 24-31; a county may add up to 6 further days, so the
    # outer envelope is Oct 19 - Nov 1. A date inside that envelope is a legitimate
    # local choice, not an error, and only dates outside it are flagged.
    "early_voting": {"label": "Oct 24-31 mandatory, Oct 19 - Nov 1 with optional days",
                     "authority": "FL DOE 2026 calendar, early voting"},
}

MONTHS = ("january|february|march|april|may|june|july|august|september|october|"
          "november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")

# Any stated polling-hours range. Captures both ends so a wrong one is visible.
_HOURS_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\s*(?:to|until|-|–|—)\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", re.I)

# A date with an explicit year, spelled-out month.
_DATE_RE = re.compile(rf"\b({MONTHS})\.?\s+(\d{{1,2}}),?\s+(20\d\d)\b", re.I)
# ...and the numeric form. Omitting this was a real gap: Bradford publishes
# "Book Closing - 10/05/2026", the correct general-election deadline, and the
# spelled-out-month-only pattern never saw it — so a county that states the right
# answer was reported as stating the wrong one, and every numeric-format date
# across the corpus fell into "never states it".
_DATE_NUM_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")

# A date RANGE elides the repeated parts: the year, and often the month, appear
# only on the LAST endpoint. _DATE_RE requires month+day+year adjacent, so the
# Division of Elections' literal "Early voting period (mandatory period):
# October 24 - 31, 2026" produced NO value at all and read as "not stated".
#
# One regex, so the range must be contiguous -- a year must never reach backwards
# across a sentence and pair up unrelated dates.
_RANGE_SEP = r"(?:-|–|—|\bto\b|\bthrough\b|\bthru\b|\buntil\b|\btill\b)"
_DATE_RANGE_RE = re.compile(
    rf"\b({MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*{_RANGE_SEP}\s*"
    rf"(?:({MONTHS})\.?\s+)?(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", re.I)
_NUM_RANGE_RE = re.compile(
    rf"\b(\d{{1,2}})/(\d{{1,2}})\s*{_RANGE_SEP}\s*(\d{{1,2}})/(\d{{1,2}})/(20\d\d)\b")

# A BARE date omits the year entirely ("Book closing: October 5", "Early voting
# October 24-31"). A month+day+year regex cannot see it, though a reader has no
# trouble: the year is established elsewhere on the page.
#
# The year is RESOLVED, never guessed - taken from a +/-2 line window around the
# date, and only when that window pins exactly ONE year. The window keeps the
# same contiguity discipline as the range regexes: a year is not allowed to
# reach across a whole page to date an unrelated deadline.
_BARE_RANGE_RE = re.compile(
    rf"\b({MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*{_RANGE_SEP}\s*"
    rf"(?:({MONTHS})\.?\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_BARE_DATE_RE = re.compile(rf"\b({MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_YEAR_RE = re.compile(r"\b(20\d\d)\b")
_YEAR_WINDOW = 2


def _mask(text: str, regexes) -> str:
    """Blank out spans already consumed, preserving offsets."""
    chars = list(text)
    for rx in regexes:
        for m in rx.finditer(text):
            for i in range(m.start(), m.end()):
                chars[i] = " "
    return "".join(chars)


def _resolve_year(window: str) -> int | None:
    years = {int(y) for y in _YEAR_RE.findall(window)}
    return years.pop() if len(years) == 1 else None


def _bare_dates(line: str, year: int) -> list[tuple[int, int, int]]:
    """Yearless month-day dates on this line, dated from the window's year."""
    out: list[tuple[int, int, int]] = []
    masked = _mask(line, (_DATE_RANGE_RE, _NUM_RANGE_RE, _DATE_RE, _DATE_NUM_RE))
    for m in _BARE_RANGE_RE.finditer(masked):
        m1, d1, m2, d2 = m.groups()
        mo1 = _month(m1)
        mo2 = _month(m2) if m2 else mo1
        if mo1 and mo2:
            out.append((year, mo1, int(d1)))
            out.append((year, mo2, int(d2)))
    for m in _BARE_DATE_RE.finditer(_mask(masked, (_BARE_RANGE_RE,))):
        mo = _month(m.group(1))
        if mo:
            out.append((year, mo, int(m.group(2))))
    return out


def _range_dates(line: str) -> list[tuple[int, int, int]]:
    """Both endpoints of every contiguous date range on the line."""
    out = []
    for m in _DATE_RANGE_RE.finditer(line):
        mon1, d1, mon2, d2, y = m.groups()
        mm1 = _month(mon1)
        mm2 = _month(mon2) if mon2 else mm1
        if mm1 and mm2:
            out.append((int(y), mm1, int(d1)))
            out.append((int(y), mm2, int(d2)))
    for m in _NUM_RANGE_RE.finditer(line):
        a1, b1, a2, b2, y = (int(g) for g in m.groups())
        out.append((y, a1, b1))
        out.append((y, a2, b2))
    return out

# Lines that are talking about registration closing.
# "Registration Books Close" (Baker, Brevard) and "New Registration/Party Change
# Deadline" (Gadsden) were missed by the narrower form.
_REG_CONTEXT = re.compile(r"books?\s*clos|registration[^.\d]{0,40}deadline|"
                          r"deadline to register|last day to register", re.I)
# Lines that are talking about early voting.
# "Early Vote Dates" (Escambia) and "Early Vote" (Okeechobee) were missed.
_EV_CONTEXT = re.compile(r"early vot|vote early", re.I)
# Lines that are talking about POLLS being open on election day. Without this the
# hours regex matches any time range on the page and reports the office's business
# hours ("8:30 a.m. - 5 p.m.") or an early-voting site's hours ("10 a.m. - 6 p.m.")
# as though they were statutory polling hours — which turned 64 of 67 counties into
# false positives on the first run.
_POLL_HOURS_CONTEXT = re.compile(
    r"polls?\s+(?:are\s+|will\s+be\s+)?(?:open|close)|"
    r"polling (?:place|location|site)s?[^.]{0,40}(?:open|hours)|"
    r"election day[^.]{0,60}(?:open|hours|7)", re.I)
# A bare "Hours: 10 AM - 6 PM" was also being accepted, which is how Calhoun's
# office hours became a statutory violation. Dropped: too loose to be worth its
# recall.
# Statewide 2026 election dates. Hours are only judged against the statute when the
# line is about one of these: Florida municipal and special elections can lawfully
# run different hours, and Manatee's "March 10, 2026 ... 12:00 pm - 8:00 pm" is a
# correct statement about a municipal election, not an error.
_STATEWIDE_DATES = re.compile(
    r"(august|aug\.?)\s*18,?\s*2026|(november|nov\.?)\s*3,?\s*2026", re.I)
_OTHER_DATE = re.compile(rf"\b({MONTHS})\.?\s+\d{{1,2}},?\s+20\d\d\b", re.I)
# ...but NOT when the line is about early voting, whose hours differ legitimately and
# are often described with the same word. Washington says "Polls open from 8am-5pm
# daily, Mon-Sat" on its EARLY VOTING page: correct information, and reporting it as
# a statutory violation was a false positive.
_EV_EXCLUDE = re.compile(r"early voting|early vote|vote early", re.I)
# "Polls open at 7 a.m. and close at 7 p.m." — two separate times rather than a
# range, so the range regex alone misses it.
_OPEN_CLOSE_RE = re.compile(
    r"open[^.]{0,24}?(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?[^.]{0,24}?"
    r"clos\w*[^.]{0,24}?(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", re.I)

MONTH_NUM = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
     "dec"], start=1)}


def _month(tok: str) -> int:
    t = tok.lower()[:3]
    return MONTH_NUM.get("sep" if t == "sep" else t, 0)


def _norm_date(m: re.Match) -> tuple[int, int, int]:
    return (int(m.group(3)), _month(m.group(1)), int(m.group(2)))


FACTS = ["poll_hours", "election_date", "registration_deadline", "early_voting"]

# Table and card layouts put the label on its own line and the dates below it:
#   Election Dates / Book Closing Date / Election Date / General Election 2026 /
#   October 05, 2026 / November 03, 2026            (Pasco homepage, Sep 2026)
# Line-scoped attribution filed every such date as an election date, so 28
# counties that state the deadline this way read "not stated". A date line with
# no context of its own now also records the date as a NEARBY registration value
# when a registration label sits within the previous _LABEL_WINDOW lines. Column
# layouts mix the election date in with it, so a nearby value can confirm the
# deadline but never contradict it: see judge().
# The "Dates to Remember" card used by one vendor's template (Jefferson, Levy,
# Madison, Suwannee, Taylor, Union and others) puts each label on the line BELOW
# its date, so the line immediately after a date is checked too, when it carries
# no date of its own.
_LABEL_WINDOW = 6
NEARBY_REG = "registration_deadline_nearby"

# Early voting has the same layout problem ("General Election" / "October 19 -
# 31, 2026"), most often on the county's own early-voting page. It needs a
# stricter rule than registration: judge() accepts any single date inside the
# statutory window, and the mail-ballot request deadline (Oct 22) falls inside
# it, so a single nearby date would credit Leon's "October 22" printed next to
# an "Early Voting" label. A NEARBY early-voting value is therefore a full
# RANGE, start and end, and it counts only if both ends lie in the window.
# Context is the page type itself, an early-voting label within _LABEL_WINDOW
# lines above (nearest label wins), or one on the line below. A yearless range
# takes its year from _EV_YEAR_WINDOW lines either side, still only when that
# window names exactly one year.
NEARBY_EV = "early_voting_nearby"

# Polling hours have the same layout problem: "Election Day:" / "November 3,
# 2026, 7 am - 7 pm" (Nassau), "Election Day Poll Times:" / "7:00AM to 7:00PM"
# (Hardee), "POLLS OPEN" / "7am - 7pm Election Day" (Citrus). A time range is
# a NEARBY poll-hours value when its own line, or the nearest labelled line up
# to _POLL_LABEL_WINDOW above, is about Election Day. An early-voting label
# that is nearer wins, so Hillsborough's early-voting "7 AM to 7 PM" stays out,
# and the early_voting page is still skipped. Office hours sit under the same
# labels, so a nearby value can confirm 7-7 but never create a conflict.
NEARBY_POLL = "poll_hours_nearby"
_POLL_LABEL_WINDOW = 3
_ELECTION_DAY_LABEL = re.compile(
    r"election\s+day|election\s+date|polls?\s+(?:are\s+|will\s+be\s+)?open|"
    r"poll(?:ing)?\s+(?:times|hours)|assigned\s+precinct|"
    r"(?:august|aug\.?)\s*18(?:st|th)?,?\s*2026|(?:november|nov\.?)\s*3(?:rd)?,?\s*2026",
    re.I)
# On the early_voting page only words count as a label, never a date: such pages
# head their early-voting hours with "General Election - November 3, 2026".
# St. Lucie's real "Election Day:" block sits on that page, so it is not skipped.
_ELECTION_DAY_WORDS = re.compile(
    r"election\s+day|polls?\s+(?:are\s+|will\s+be\s+)?open|poll(?:ing)?\s+(?:times|hours)",
    re.I)
_EV_YEAR_WINDOW = 6
_WEEKDAYS = r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?"
_BETWEEN_PAIR = re.compile(
    rf"^[\s,]*(?:@?\s*\d{{1,2}}(?::\d\d)?\s*[ap]\.?m\.?)?[\s,]*{_RANGE_SEP}[\s,]*"
    rf"(?:{_WEEKDAYS})?[\s,]*$", re.I)


def _ev_ranges(line: str, year: int | None) -> list[str]:
    """Every start..end date range on the line, as 'YYYY-MM-DD..YYYY-MM-DD'."""
    out = []
    for m in _DATE_RANGE_RE.finditer(line):
        mon1, d1, mon2, d2, y = m.groups()
        mm1, mm2 = _month(mon1), (_month(mon2) if mon2 else _month(mon1))
        if mm1 and mm2:
            out.append(((int(y), mm1, int(d1)), (int(y), mm2, int(d2))))
    for m in _NUM_RANGE_RE.finditer(line):
        a1, b1, a2, b2, y = (int(g) for g in m.groups())
        out.append(((y, a1, b1), (y, a2, b2)))
    masked = _mask(line, (_DATE_RANGE_RE, _NUM_RANGE_RE))
    if year:
        for m in _BARE_RANGE_RE.finditer(_mask(masked, (_DATE_RE, _DATE_NUM_RE))):
            m1, d1, m2, d2 = m.groups()
            mo1, mo2 = _month(m1), (_month(m2) if m2 else _month(m1))
            if mo1 and mo2:
                out.append(((year, mo1, int(d1)), (year, mo2, int(d2))))
        masked = _mask(masked, (_BARE_RANGE_RE,))
    # Two separate dates joined by a separator, with at most a weekday between:
    # "Monday, October 19, 2026, through Saturday, October 31, 2026".
    toks = [(m.start(), m.end(), _norm_date(m)) for m in _DATE_RE.finditer(masked)]
    if year:
        rest = _mask(masked, (_DATE_RE,))
        toks += [(m.start(), m.end(), (year, _month(m.group(1)), int(m.group(2))))
                 for m in _BARE_DATE_RE.finditer(rest) if _month(m.group(1))]
    toks.sort()
    for (s1, e1, a), (s2, e2, b) in zip(toks, toks[1:]):
        if _BETWEEN_PAIR.match(masked[e1:s2]):
            out.append((a, b))
    return [f"{a[0]:04d}-{a[1]:02d}-{a[2]:02d}..{b[0]:04d}-{b[1]:02d}-{b[2]:02d}"
            for a, b in out]


def _fmt(s, sm, sap, e, em, eap) -> str:
    return (f"{int(s)}{':' + sm if sm and sm != '00' else ''} {sap.lower()}.m. - "
            f"{int(e)}{':' + em if em and em != '00' else ''} {eap.lower()}.m.")


def extract(text: str, page_type: str = "") -> dict[str, list[str]]:
    """Return, per fact, the distinct stated values found on this page."""
    out: dict[str, list[str]] = {f: [] for f in FACTS + [NEARBY_REG, NEARBY_EV,
                                                          NEARBY_POLL]}

    # Hours only count when the line is about polls opening or closing AND is not
    # about early voting. The early_voting page is skipped wholesale for the same
    # reason: essentially every hours statement on it is an early-voting hour.
    if page_type != "early_voting":
        for line in text.splitlines():
            if _EV_EXCLUDE.search(line):
                continue
            if not _POLL_HOURS_CONTEXT.search(line):
                continue
            # If the line names a date, it must be a statewide one for the statutory
            # 7-7 rule to apply.
            if _OTHER_DATE.search(line) and not _STATEWIDE_DATES.search(line):
                continue
            for m in _HOURS_RE.finditer(line):
                val = _fmt(*m.groups())
                if val not in out["poll_hours"]:
                    out["poll_hours"].append(val)
            for m in _OPEN_CLOSE_RE.finditer(line):
                val = _fmt(*m.groups())
                if val not in out["poll_hours"]:
                    out["poll_hours"].append(val)

    label_rx = _ELECTION_DAY_WORDS if page_type == "early_voting" else _ELECTION_DAY_LABEL
    if text:
        plines = text.splitlines()
        for i, line in enumerate(plines):
            if _EV_EXCLUDE.search(line):
                continue
            vals = [_fmt(*m.groups()) for m in _HOURS_RE.finditer(line)]
            vals += [_fmt(*m.groups()) for m in _OPEN_CLOSE_RE.finditer(line)]
            if not vals:
                continue
            labelled = bool(label_rx.search(line))
            if not labelled:
                for prev in reversed(plines[max(0, i - _POLL_LABEL_WINDOW): i]):
                    if _EV_EXCLUDE.search(prev):
                        break
                    if label_rx.search(prev):
                        labelled = True
                        break
            if labelled:
                for v in vals:
                    if v not in out[NEARBY_POLL]:
                        out[NEARBY_POLL].append(v)

    # Dates, split by what the surrounding line is about. Line-scoped rather than
    # document-scoped: a page can carry an election date and a registration
    # deadline, and attributing both to the same fact would be nonsense.
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        # Ranges first; their leading endpoint is invisible to _DATE_RE.
        found: list[tuple[int, int, int]] = _range_dates(line)
        found += [_norm_date(m) for m in _DATE_RE.finditer(line)]
        found += [(int(m.group(3)), int(m.group(1)), int(m.group(2)))
                  for m in _DATE_NUM_RE.finditer(line)]
        # Bare dates are dated from the window but still attributed by THIS
        # line, so a deadline and an election date on adjacent lines stay apart.
        year = _resolve_year(" ".join(
            lines[max(0, i - _YEAR_WINDOW): i + _YEAR_WINDOW + 1]))
        if year:
            found += _bare_dates(line, year)
        if not _REG_CONTEXT.search(line):
            ev_ctx = bool(_EV_CONTEXT.search(line)) or page_type == "early_voting"
            if not ev_ctx:
                for prev in reversed(lines[max(0, i - _LABEL_WINDOW): i]):
                    if _REG_CONTEXT.search(prev):
                        break
                    if _EV_CONTEXT.search(prev):
                        ev_ctx = True
                        break
            if (not ev_ctx and i + 1 < len(lines)
                    and _EV_CONTEXT.search(lines[i + 1])
                    and not (_DATE_RE.search(lines[i + 1])
                             or _DATE_NUM_RE.search(lines[i + 1]))):
                ev_ctx = True
            if ev_ctx:
                ev_year = _resolve_year(" ".join(
                    lines[max(0, i - _EV_YEAR_WINDOW): i + _EV_YEAR_WINDOW + 1]))
                for r in _ev_ranges(line, ev_year):
                    if r not in out[NEARBY_EV]:
                        out[NEARBY_EV].append(r)
        if not found:
            continue
        reg, ev = bool(_REG_CONTEXT.search(line)), bool(_EV_CONTEXT.search(line))
        nearby_reg = False
        if not (reg or ev):
            # Walk back to the nearest labelled line; an early-voting label
            # closer than the registration one wins, so EV schedules stay out.
            for prev in reversed(lines[max(0, i - _LABEL_WINDOW): i]):
                if _EV_CONTEXT.search(prev):
                    break
                if _REG_CONTEXT.search(prev):
                    nearby_reg = True
                    break
            if (not nearby_reg and i + 1 < len(lines)
                    and _REG_CONTEXT.search(lines[i + 1])
                    and not _EV_CONTEXT.search(lines[i + 1])
                    and not (_DATE_RE.search(lines[i + 1])
                             or _DATE_NUM_RE.search(lines[i + 1]))):
                nearby_reg = True
        for y, mo, d in found:
            if not (1 <= mo <= 12 and 1 <= d <= 31):
                continue
            val = f"{y:04d}-{mo:02d}-{d:02d}"
            key = ("registration_deadline" if reg
                   else "early_voting" if ev else "election_date")
            if val not in out[key]:
                out[key].append(val)
            if nearby_reg and val not in out[NEARBY_REG]:
                out[NEARBY_REG].append(val)
    return out


def judge(fact: str, values: list[str], nearby: list[str] = ()) -> tuple[str, str]:
    """Return (verdict, detail) for one fact given every value a county stated.

    `nearby` (registration only) holds dates found under a registration label on
    an earlier line. They can establish a match; they are never a conflict.
    """
    if fact == "registration_deadline" and "2026-10-05" in nearby \
            and "2026-10-05" not in values:
        return "matches", "2026-10-05 (under a nearby registration label)"
    if fact == "poll_hours" and not values and any(
            v.startswith("7 a.m. - 7 p.m.") for v in nearby):
        return "matches", "7 a.m. - 7 p.m. (under a nearby Election Day label)"
    if fact == "early_voting" and not any("2026-10-19" <= v <= "2026-11-01"
                                          for v in values):
        inside = [r for r in nearby
                  if "2026-10-19" <= r[:10] <= r[12:] <= "2026-11-01"]
        if inside:
            return "matches", "; ".join(inside[:2]) + " (range under a nearby early-voting label)"
    if not values:
        return "not stated", ""

    if fact == "poll_hours":
        ok = [v for v in values if v.startswith("7 a.m. - 7 p.m.")]
        bad = [v for v in values if not v.startswith("7 a.m. - 7 p.m.")]
        if ok and not bad:
            return "matches", "; ".join(ok[:3])
        if ok and bad:
            # Both a correct and an incorrect statement present.
            return "conflicts", f"states {'; '.join(bad[:3])} as well as 7-7"
        return "conflicts", "; ".join(bad[:3])

    if fact == "election_date":
        # Post-primary, a county should be pointing at the general. Naming the
        # already-held primary is not an error — results pages legitimately do — so
        # failing to name the general is a COVERAGE gap, not a contradiction.
        # Reporting it as "conflicts" would overstate what the data shows.
        if "2026-11-03" in values:
            return "matches", "2026-11-03"
        return "next election not named", ("names " + ", ".join(values[:4])
                                           + " but not the Nov 3 general")

    if fact == "registration_deadline":
        if "2026-10-05" in values:
            return "matches", "2026-10-05"
        # A results archive indexes every past election by its book-closing
        # date ("Book Closing - 2007 June 26 - Special General"). Those parse
        # correctly and are not claims about the current deadline; calling them
        # a contradiction would invent a conflict out of a filing cabinet.
        past = [v for v in values if v < "2026-01-01"]
        if past and len(past) == len(values):
            return "conflicts", ("only past-election dates: "
                                 + ", ".join(past[:4]))
        return "conflicts", "states " + ", ".join(values[:4])

    if fact == "early_voting":
        # A date inside the statutory range is a legitimate local choice.
        inside = [v for v in values if "2026-10-19" <= v <= "2026-11-01"]
        past = [v for v in values if v < "2026-09-01"]
        if inside:
            return "matches", "; ".join(inside[:4])
        if past and not inside:
            return "conflicts", ("only past-election dates: "
                                 + ", ".join(past[:4]))
        return "conflicts", "states " + ", ".join(values[:4])

    return "not stated", ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    counties = sorted({r["county"].strip()
                       for r in csv.DictReader(MANIFEST.open(encoding="utf-8"))})

    rows = []
    for county in counties:
        slug = county.lower().replace(" ", "_")
        # fact -> {value: [page types stating it]}
        seen: dict[str, dict[str, list[str]]] = {f: defaultdict(list)
                                                 for f in FACTS + [NEARBY_REG, NEARBY_EV,
                                                                   NEARBY_POLL]}
        pages = 0
        for f in sorted((SNAPS / slug).glob("*/page.txt")) if (SNAPS / slug).exists() else []:
            pages += 1
            ptype = f.parent.name
            got = extract(f.read_text(encoding="utf-8", errors="ignore"), ptype)
            for fact, vals in got.items():
                for v in vals:
                    seen[fact][v].append(ptype)

        for fact in FACTS:
            values = list(seen[fact])
            verdict, detail = judge(fact, values,
                                    list(seen[NEARBY_REG]) if fact == "registration_deadline"
                                    else list(seen[NEARBY_EV]) if fact == "early_voting"
                                    else list(seen[NEARBY_POLL]) if fact == "poll_hours" else ())
            # Internal disagreement: two or more DIFFERENT values, each asserted by
            # at least one page. Only meaningful where the county is redundant.
            pages_stating = len({p for ps in seen[fact].values() for p in ps})
            # Not applied to election_date: a county naming both the primary it just
            # held and the general it is heading into is correct, not inconsistent,
            # so flagging it would make 40 of 67 look broken for no reason.
            internal = ("yes" if fact != "election_date" and len(values) > 1
                        and pages_stating >= 2 else "")
            rows.append({
                "county": county,
                "fact": fact,
                "verdict": verdict,
                "internally_inconsistent": internal,
                "expected": EXPECTED[fact]["label"],
                "authority": EXPECTED[fact]["authority"],
                "stated_values": " | ".join(values[:6]),
                "pages_stating": pages_stating,
                "detail": detail,
            })

    with Path(args.out).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"wrote {args.out} ({len(rows)} county-fact rows)\n")
    print(f"{'fact':<24}{'matches':>9}{'conflicts':>11}{'not stated':>12}"
          f"{'internal':>10}")
    for fact in FACTS:
        sub = [r for r in rows if r["fact"] == fact]
        c = Counter(r["verdict"] for r in sub)
        ic = sum(1 for r in sub if r["internally_inconsistent"])
        print(f"{fact:<24}{c['matches']:>9}{c['conflicts']:>11}"
              f"{c['not stated']:>12}{ic:>10}")

    print("\ncounties with at least one conflict:",
          len({r["county"] for r in rows if r["verdict"] == "conflicts"}))
    print("counties stating all four facts   :",
          len([c for c in counties
               if all(r["verdict"] != "not stated"
                      for r in rows if r["county"] == c)]))
    bad_hours = [r for r in rows
                 if r["fact"] == "poll_hours" and r["verdict"] == "conflicts"]
    if bad_hours:
        print("\npoll-hours conflicts (statutory, so unambiguous):")
        for r in bad_hours[:12]:
            print(f"  {r['county']:<14}{r['detail'][:76]}")


if __name__ == "__main__":
    main()
