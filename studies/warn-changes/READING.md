# How the code settles points the rules leave open

Written 2027-01-01, before any count. [`RULES.md`](RULES.md) decides. Where it left a choice, the
choice below was made without seeing any comparison between copies, and nearly always in the direction
that counts **fewer** changes. Code: `studies/warn_changes/`.

**Values**
- `TBD`, `unknown`, `n/a`, `none` and a dash are treated as blank. Going from one of these to a real
  value is a completion, not an amendment. Going from a value to blank is reported as **blanked** and
  not counted.
- A head-count cell is compared by the whole numbers in it. Wisconsin's bracketed change figure is ignored.
- A date cell is compared by the different dates in it. Their order, and a date written twice, do not
  matter. `12/1-12/15/26` and `12/1/26-12/15` are read as two dates. Other text in the cell matters only if it holds digits.
- Lines under an employer name that start with `*` are notes, not part of the name.

**Pairing**
- A notice caught once in an unclear group stays unclear to the end and is never counted.
- A near match needs at least one filled detail field, and the same marks and update number.
- A row that lost its notice date or other cells is still a notice. Blank rows, totals and footnotes are not.
- An update row, or a separate entry labelled updated or rescinded, is tied to a notice only if the
  employer and the place both match. If the entry gives no place, the employer alone must match exactly one
  notice. Place means address in California and Pennsylvania, location in Maryland, city elsewhere. An
  entry marked only as rescinded must also share the notice date or, in New Jersey and Pennsylvania, the
  effective date. So a rescission posted as a new row with a new date is missed. A labelled entry that cannot be tied is unclear and never counted.
- Legal endings such as Inc. are ignored wherever they stand in a name, except as its first word.
- A changed notice date counts as an amendment in California, Maryland and Wisconsin. New Jersey's
  year and month posted and Pennsylvania's heading say where a notice is filed, not its date, so a
  change there is reported as a text correction.
- A Pennsylvania entry listing several sites is one notice per `# AFFECTED` label. An entry without
  that label is one notice, whatever it holds.

**Copies**
- A copy with no notices at all is unusable. Wisconsin copies from before 2026-11-11 are left out by date.
- A missing detail column is left out of the comparison. Notices that only that column could tell apart
  become unclear. A copy missing the employer, place or date
  column is unusable.
- Two or more partial copies in a row are all judged against the first later copy of normal size.
- A notice seen in a copy dropped as partial or stale counts as having returned.

**Changes**
- If the last value of a field stood for under 3 days, the field is **too recent** and not counted,
  even if an earlier change stood for longer.
- A list-wide edit splits the record of the field it touched. A step where our fetching code changed
  splits every field. Each side is judged alone.
- Notices lost from an unclear group count toward the size of a bulk drop.
- A rescission row adds nothing if the notice already carried the mark.
- A mark is a word such as RESCINDED or UPDATED on a line of its own under the name, in brackets, between stars, after a
  dash, or in capitals at the end of the name. Only a date, a number or a few fixed words ("notice", "on", "as of", "by the company") may follow.
  "Acme (Withdrawal from California)" is a name. An UPDATED mark between stars may have any words after it.
- A changed note beside an employer name is shown to the reviewer but never counted.
- Our fetching code is treated as changing for 24 hours after any commit to it. That covers every step
  from the first copies until 2026-07-31.
- An update row that disappears while its notice stays is a reversal.
- A missing notice with no readable date is unclear, because roll-off cannot be ruled out.

**Entry test**
- The second count for Maryland and Wisconsin counts table rows in the page source. For Pennsylvania it
  counts entry titles, plus extra `# AFFECTED` labels within an entry. A first version counted labels
  only and missed one entry that has none. It was changed after looking at the first stored copy alone,
  before any other Pennsylvania copy was opened.
- "Two or more other fields" counts filled cells of any kind except the employer and the page heading.

**Checking**
- A notice's headline outcome is verified only through a case for that same outcome. If it fails, the
  notice is not moved down to a lesser outcome.
- The evidence check works from the bytes without the reader. One row of the copy must hold every cell of
  the notice. For a missing notice, the newer copy may not name the employer more often than the notices
  still listed explain.
- A notice that vanished and came back unchanged is still shown to the reviewer, as the rules define a
  candidate, though it can never count.
- Two notices with identical text at the same step share one case ID, so one label covers both.
- The code refuses a second count or verdict in the same folder. A rerun in a new folder is a matter for
  the log that section 7 requires.

## Independent check

On 2027-01-01 an AI reviewer that had not written the code ran about 60 invented histories through it and
found ten faults, seven of which would have counted changes that no state made. A second round of about 40
found eight more in and around the fixes, four of that kind. A third round, aimed at counts that come out
too high, found five, three of that kind. All are fixed and are now tests. The reviewer
confirmed those, except one case that was then closed by the stricter date rule above. No real copies
were compared.

One known limit: a removal stays unverified if the employer's name still appears somewhere else in the
newer copy, such as on another sheet. That can only make the count lower.
