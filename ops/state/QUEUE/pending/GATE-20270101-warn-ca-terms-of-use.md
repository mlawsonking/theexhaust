# GATE: California WARN: EDD's terms do not allow automated collection
type: source
created: 2027-01-01  by: session:collection-repairs
expires: 2027-01-29
default_on_expiry: no-action
## What & why now
EDD publishes California's layoff notices as a workbook. Its Conditions of Use (https://edd.ca.gov/en/about_edd/conditions_of_use/, dated February 26, 2025, read 2027-01-01) list as not allowed the use of bots, spiders or other automated tools to scrape data unless explicitly allowed. Our onboarding on 2026-07-28 checked robots.txt only and missed this. Since 2026-12-07 EDD's CDN has also refused the collector with a 403. CA is switched off (on_hold in collectors/seed_warn.json) until this is decided.
## Evidence
Collected under those terms: every CA copy from 2026-07-28 to 2026-12-04, before anyone had read them. One more copy was fetched from the operator PC during the repairs, raw/warn/CA/2027/01/02/0127-ed417624987b.xlsx, also before they were read; with hindsight it should have waited for this gate (SPEC-04 §2 lists ladder step (b) as an operator decision). Nothing in the archive was deleted or changed.
## Options
A ask EDD in writing for permission to fetch the one workbook once a day, and keep CA off until they agree (recommended) / B drop CA and say so wherever WARN coverage is stated / C request the records under the California Public Records Act. Whether the copies already archived may be used was a separate question; see notes for what has been decided. Not offered: fetching from another address, which would go round a refusal. To carry it out: for A, once EDD agrees, remove `on_hold` from CA in collectors/seed_warn.json; for B or C, remove the CA entry. In each case also delete the CA record under `states` in ops/state/health/warn.json, which still says `paused` and would otherwise withhold the heartbeat of the whole fleet.
DECISION: 
notes: 2027-01-01, operator: the layoff-notice change study may use the 37 copies stored from 2026-07-28 to 2026-12-04. That covers the study only. The study's rules say how the copies were collected and report California's totals like any other state's (studies/warn-changes/RULES.md, sections 3 and 10). California's raw files stay out of the data package. Collection stays off; this note does not change that.
