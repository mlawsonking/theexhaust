# Counting rules: changes to state layoff notices after posting

**Version 1, written 2027-01-01. No counting has been done.** These rules are published before the
count so that anyone can check the order from the repository's public history. Nothing is run over
the archive until the pull request that adds this file is merged.

## 1. The question

For the states where we hold the state's full published list: between a layoff notice's first
appearance in our archive and its last sighting, how many notices did the state's published file
show as **amended**, **rescinded** or **removed**?

A "change" here means a change in what the state published. We cannot see who asked for it or why,
and nothing in this study will say so.

## 2. What was already known when these rules were written

- **A throwaway replay was run during an internal review on 2027-01-01, before these rules existed.
  It saw 28 cases in California of a notice vanishing and then returning.** It was not checked and
  its output is not used. It is the reason rule 6.3 exists, so that rule is not blind.
- In July 2026, while building pages that were never released, we compared two California copies
  stored 44 minutes apart and reported 12 new notices. New notices are not what this study counts.
- A free outside service publishes its own counts of changed and vanished notices across many more
  states. We have seen those totals.
- To write these rules we opened the first stored copy for each state, and for Wisconsin three later
  copies, each opened on its own, to learn the layout. We also read the list of stored files: dates, sizes, hashes. No two
  copies were compared. Maryland's first copy already carries one notice marked as rescinded.

## 3. Data and cutoff

- **Cutoff: copies stored on or before 2026-12-31 23:59:59 UTC.** Later copies are out, whatever
  they show. That includes a California copy stored on 2027-01-02, which was fetched from a
  different machine.
- The exact files are listed with their SHA-256 hashes in [`inputs.json`](inputs.json). That file's
  own SHA-256 is `1e15bd048858f93790b2012933ce3ec3dedc21f8d6482b831d3dde575406d932` (LF line ends).
- A check that found the file unchanged stored no new copy. The dated check record is the git
  history of `ops/state/health/warn.json`.

| State | Copies in scope | First | Last | Known limits |
|---|---|---|---|---|
| California | 37 | 2026-07-28 | 2026-12-04 | Last successful check 2026-12-06, then the state's server refused us. Nothing after that is known. |
| New Jersey | 38 | 2026-07-28 | 2026-12-17 | Gives the month a notice was posted, not the day. |
| Maryland | 300 | 2026-07-28 | 2026-12-31 | One page per calendar year. |
| Wisconsin | 300 | 2026-07-28 | 2026-12-31 | **Copies before 2026-11-11 hold no notices**: the page loaded them by script. Only later copies can be used. |
| Pennsylvania | 44 | 2026-07-28 | 2026-12-23 | Notices sit in page blocks, not a table. |

**How the California copies were collected.** An automated program collected all 37, before we had read
the state's [conditions of use](https://edd.ca.gov/en/about_edd/conditions_of_use/). Those conditions let
people copy most information, but do not allow automated tools to collect it without permission. We had
only checked the site's robots.txt file, which did not rule it out. We did not have permission. We read
the conditions on 2027-01-01 and have switched automated collection of this file off. The 37 copies are
used in this study. That was settled before any count under these rules, but after the replay described
in section 2 had seen California cases.

**Left out.** Florida and Washington: we stored only the first page of their lists. New York: its
page is a retired table. Texas and Illinois: 2 and 3 stored copies. No claim will be made about them.

**Entry test.** California and New Jersey are in. Maryland, Wisconsin and Pennsylvania enter only if
their pages parse cleanly. The test uses the first, middle and last usable copy, each on its own.
In all three, the reader's notice count must equal a second count made from the raw text by a
different method, every notice must have an employer, and at least 95% must have two or more other
fields. A state that fails is reported as failed and left out.

## 4. Which copies are usable

A copy is dropped, and listed with the reason, if any of these holds:

1. Its bytes do not match the listed hash.
2. It does not open, or its expected table headings or notice blocks are missing.
3. It holds fewer than half as many notices as both the usable copy before it and the one after it.
   That is a partial download or a broken page.
4. Its notice content is identical to an earlier copy, and a copy between the two differed. That is
   an old page served again by the state's web cache. This rule applies only where the content then
   moves on again; if it stays to the end of the record it is kept, and rule 6.4 applies.

A copy dropped under 3 or 4 still counts as a sighting. A notice that appears in it has returned.

## 5. What counts as the same notice

Text is first put in a plain form: Unicode normalised, whitespace collapsed, case ignored, dates and
whole numbers read as values. Rows are paired between consecutive usable copies in this order:

1. **Identical rows** pair first, one for one.
2. **Same identity.** Remaining rows pair if their identity fields match and the match is one to one.
3. **Near match.** Remaining rows pair if the match is one to one and exactly one identity field
   differs while every detail field is the same.
4. A same-identity group that is not one to one is **unclear**. It is never counted as a change.

| State | Identity fields | Detail fields that count |
|---|---|---|
| California | company, address, notice date | effective date, layoff or closure type, number of employees |
| New Jersey | year sheet, company, city, month posted | effective date, workforce affected |
| Maryland | company, location, notice date | effective date, total employees, type, rescinded mark |
| Wisconsin | company, city, date received | layoff date, affected workers, notice or update type |
| Pennsylvania | company, address, year and month heading | effective date, number affected, closure or layoff |

Other columns (industry, processed date, region, county, Maryland's local area) are read but never
counted.

- **State marks.** Words, codes and footnote signs a state adds to a name or address, such as
  `*RESCINDED*`, `(UPDATED)` or `UPDATE 1 -`, are taken off before pairing and kept as a field of
  their own.
- **Which part is read.** California: only the sheet named "Detailed WARN Report". Wisconsin: only
  the notice tables, not the short summary tables of updates. Wisconsin's update rows are tied to
  the notice they update and are not counted as notices themselves.
- **Cells with several dates.** All the dates in the cell are compared, not just the first.
- **Duplicates.** If a list shows two identical rows and later shows one, that is a dropped
  duplicate, not a removal.

## 6. Outcomes

Each notice gets at most one headline outcome. If more than one applies, the order is removed,
rescinded, amended.

### 6.1 Amended
A paired notice whose counted detail field, or notice date, has a different value in a later copy.
Not counted: changes only in spacing, case, punctuation or date style; spelling or wording changes
to an employer name or address, which are reported separately as text corrections; and a blank
becoming filled, which is reported separately as a completion.

If a state adds a separate row or entry that it labels as an update to an earlier notice, that is an
amendment of the earlier notice when it can be tied to exactly one notice we had already seen. If
the state's label or code says the notice is rescinded, it is a rescission instead.

### 6.2 Rescinded
A notice we had already seen gains the state's own words or code for rescinded, cancelled or
withdrawn. A notice that carried the mark when we first saw it is not counted.

### 6.3 Removed
A notice is missing from **every** usable copy after its last sighting, and all of these hold:

- **No return.** If it comes back in any later copy, under any pairing rule in section 5, it is a
  **vanish and return**. That is reported separately and is never a removal. Any lasting difference
  between the last copy before and the first copy after is still judged under 6.1.
- **Watched long enough.** Successful checks went on for at least 14 days after the first copy that
  lacks the notice. Otherwise the outcome is **unresolved**.
- **Not roll-off.** The notice is not older than every dated notice still listed, and its whole
  year, month section or sheet did not go with it. If either is true it is **roll-off**.
- **Not a bulk drop.** If one step loses five or more notices and they are over 10% of the list, all
  of them are a **bulk drop**, reported separately.
- **Not a possible replacement.** If that step or any later one adds an unpaired row for the same
  employer, the outcome is **unclear**. "Same employer" means the same name once case, punctuation
  and legal endings such as Inc. or LLC are taken off.

### 6.4 Lasting changes only
A notice is amended if its last value differs from its first, and the last value stood for at least 3
days, measured from the first copy that shows it to the last successful check that still does. The
same 3 days apply to a rescission and to a separate update row. A value that changes and then goes
back to the first one is a **reversal**, reported separately.

### 6.5 List-wide edits
If one step changes the same field in more than 25% of paired notices, and in at least five, that is a
change of format or a mass update. It is reported as one event and none of its rows are counted.

## 7. Our own changes are not the state's changes

- **Parser.** One reader, at one commit, reads every copy from the stored raw bytes. Counts made at
  collection time are not used. If the reader has to be fixed after counting starts, the whole count
  is run again from the first copy, and the fix, with the totals before and after, is logged.
- **Columns.** If a state adds or drops a column, only columns present in both copies are compared.
- **Fetching.** The collector stores the bytes as received. No change is counted across a step where
  the source address, the fetch route or the collector's fetching code changed. Such cases are
  reported separately.
- **Gaps.** A change is dated to the interval between two copies, never to a day. If California's
  missing weeks or any gap over 7 days bears on a figure, the figure says so.

## 8. Checking

A case is one notice at one step. Its ID is the SHA-256 of
`state|older copy hash|newer copy hash|older row text|newer row text`.

1. **Evidence.** For every candidate, the value before and after must be found in the raw bytes of
   the two named copies. A candidate without both is not verified. For a removal, the "after" check
   is that the employer name is absent, or that each remaining entry for it pairs with another notice.
2. **Sorting.** A reviewer who did not write the code sorts every candidate into **real edit**,
   **noise** or **unclear** from the raw excerpts, without seeing the code's label. "Candidate" means
   every changed or missing notice, including those the rules above exclude.
3. **Audit.** A second reviewer checks 50 sorted items against the raw bytes without seeing the
   sorter's answer: 30 from "real edit" and 20 from the rest, topped up from the other group if one
   is short. They are drawn by sorting SHA-256 of `20270101:` plus the case ID. If there are fewer
   than 50 items, all are checked. The audit agrees with the sorting when both give the same one of
   the three labels.

Both reviewers are AI models working under these rules, and the write-up will say so. A notice is
**verified** only if the code counts it, the sorter calls it a real edit, and the evidence check
passes. Only amended, rescinded and removed count as verified changes. A case the audit finds wrong is
taken out of the total. The audit never adds to it.

## 9. Stop rule

The study stops, and a short null result is written, if **either**:

- fewer than **30** notices have a verified change, all states together; or
- the audit agrees with the sorting on fewer than **48 of 50** items. If fewer than 50 items exist,
  the bar is 96% of them, rounded up.

The total counts notices, not events: one notice amended three times is one. The bars will not move.

The stop rule is judged on the first complete count that has been sorted and audited. No later fix to
the reader and no later change to these rules can reverse a stop.

## 10. What will be reported

- Totals by state only. No employer, address or person is named.
- For each state: copies used and dropped, dates watched, longest gap, notices seen, and counts of
  amended, rescinded, removed, vanish and return, reversal, roll-off, bulk drop, text correction,
  completion, unclear and unresolved.
- Notices already listed in the first copy are shown apart from those that first appeared later,
  because we cannot know what happened to the first group before we started.
- California's totals are reported in the same way as any other state's. The write-up repeats the
  statement in section 3 on how its copies were collected.
- No national figure, no rate for a state we did not cover, and no ranking of states. The states
  publish in different ways and were watched for different lengths of time.
- No statement about why a notice changed, or that anyone did anything wrong.

## 11. Changing these rules

After merge, any change is a dated entry below, with the reason and whether results had been seen.

*None.*
