# How the code settles points the rules leave open

Written 2027-01-01, before any count. [`RULES.md`](RULES.md) decides. Where it left a choice, the
choice below was made without seeing any comparison between copies, and nearly always in the direction
that counts **fewer** changes. Code: `studies/warn_changes/`.

**Values**
- `TBD`, `unknown`, `n/a`, `none` and a dash are treated as blank. Going from one of these to a real
  value is a completion, not an amendment. Going from a value to blank is reported as **blanked** and
  not counted.
- A head-count cell is compared by the whole numbers in it. Wisconsin's bracketed change figure is ignored.
- A date cell is compared by its dates. Other text in it matters only if it holds digits.
- Lines under an employer name that start with `*` are notes, not part of the name.

**Pairing**
- A notice caught once in an unclear group stays unclear to the end and is never counted.
- A near match needs at least one filled detail field.
- A changed notice date counts as an amendment in California, Maryland and Wisconsin. New Jersey's
  year and month posted and Pennsylvania's heading say where a notice is filed, not its date, so a
  change there is reported as a text correction.
- A Pennsylvania entry listing several sites is one notice per `# AFFECTED` label. An entry without
  that label is one notice, whatever it holds.

**Copies**
- Two or more partial copies in a row are all judged against the first later copy of normal size.
- A notice seen in a copy dropped as partial or stale counts as having returned.

**Changes**
- If the last value of a field stood for under 3 days, the field is **too recent** and not counted,
  even if an earlier change stood for longer.
- A list-wide edit, or a step where our fetching code changed, splits a notice's record in two. Each
  side is judged alone.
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
- The evidence check looks for the whole row, its cells side by side and in order, in text taken from the
  copy without the reader. A value found somewhere else on the page is not enough.
