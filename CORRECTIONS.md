# Corrections

What we got wrong, when we found it, and what is true. Newest first. The original wording stays in
the file it came from. Where we could add a dated note beside it, we did. Pre-registrations, results
files and published data files are unchanged, so for those this page is the note.

No correction below changes a test result, a pass mark or a pre-registration. Both forecasts failed
when they were scored, and both still fail.

## C-008 · 2027-01-01 · Both tests covered ground others had worked

- **Where:** [`retrocast/nhtsa-recalls/REPORT.md`](retrocast/nhtsa-recalls/REPORT.md), [`retrocast/hospital-care/REPORT.md`](retrocast/hospital-care/REPORT.md)
- **What was missing:** The vehicle-recall report did not point readers to earlier work, although our own [scan](retrocast/nhtsa-recalls/prior-art-scan.md) listed some.
- **What is true:** Using complaints to look for recalls early is an established idea, and staffing levels have been linked to nursing-home citations for years. Our addition is a forecast written down in advance, scored in public, and failed. Our scans were short searches made in July 2026, not systematic reviews. The nursing-home scan never asked whether past citations out-predict staffing, so we cannot say whether that result is new. A [dataset on complaint lead times](https://zenodo.org/records/25805991) by Imane Rouichat was published on 2026-12-30; we have not read its findings.
- **Effect on results:** None.

## C-007 · 2027-01-01 · Six layoff counts were not of a state's whole current list

- **Where:** six records in `site/receipts/warn-watch/`: `FL-level-2026-07-28` (100 notices), `WA-level-2026-07-29` and `WA-level-2026-07-30` (15 each), `IL-level-2026-07-28` (16), `NY-level-2026-07-29` and `NY-level-2026-07-30` (69 each)
- **We said:** "WARN notices on the state's published list"
- **What is true:**
  1. Florida: we had stored only the first page. That page itself says "195 Record(s) found".
  2. Washington: we had stored only the first of more than ten pages.
  3. Illinois: the count is from one monthly report, not the state's full set of reports.
  4. New York: the count is from an old table. The page says new notices stopped going there on 4/1/2025 and moved to a dashboard we do not collect.
- **How we know:** We opened one stored copy each for Florida, Washington and New York. Illinois follows from the address the collector fetches, which is a single monthly file.
- **Effect on results:** None on either forecast. The records are in this public repository and are left as they were, with this note. None of them is a state total.

## C-006 · 2027-01-01 · Wisconsin's stored pages held no notices until November 2026

- **Where:** `collectors/seed_warn.json` (Wisconsin note) and `docs/04-BUILDLOG.md`
- **We said:** The stored page holds "company names + dates in the link text".
- **What is true:** It did not. The page loaded its notices by script after opening, and we store only the page itself. Copies from 2026-07-28 up to 2026-11-11 contain no notices. Copies from 2026-11-11 22:55 UTC on do contain them. Later copies list notices back to January 2026, so most of the earlier notices are probably there. What is lost is how the list looked in those months: any earlier wording, and anything taken down before 2026-11-11.
- **How we know:** We opened the first copy, one from 2026-10-11 and the last. The change date comes from a jump in stored file size. A second AI session working on the collectors opened every Wisconsin copy and found the same.
- **Effect on results:** None on either forecast. It limits what can be said about Wisconsin.

## C-005 · 2027-01-01 · Vehicle recalls: most positive weeks were outside the scored set

- **Where:** [`retrocast/nhtsa-recalls/REPORT.md`](retrocast/nhtsa-recalls/REPORT.md) section 4, and finding F-3 of its hostile review
- **We said:** Weeks with no recent complaint were "near-certain negatives", and "59.4M cell-weeks" of them were set against a prevalence of 0.714%.
- **What is true:** In the held-out years, 27,143,982 such weeks were left out. About 99.4% were negative, but they still held 163,581 of the 211,949 positive weeks, or 77%. The report did not say so. The 59.4 million figure covers all of 2015 to 2025, while the 0.714% covers only the held-out years, so the two should not have been paired.
- **How we know:** Worked out from `scorecard.json`: 211,949 positives in the full held-out grid, less 48,368 in the scored set.
- **Effect on results:** None. The score was always for weeks with a recent complaint. This makes the limit of that choice plain: a method that looks only there cannot see most of the weeks that come before a recall.

## C-004 · 2027-01-01 · Vehicle recalls: explanations stronger than the evidence

- **Where:** [`retrocast/nhtsa-recalls/REPORT.md`](retrocast/nhtsa-recalls/REPORT.md) and [`retrocast/DEAD-REGISTRATIONS.md`](retrocast/DEAD-REGISTRATIONS.md)
- **What is true:**
  1. We said recalls are "overwhelmingly" started on evidence complaints do not carry. We never measured what started any recall. We measured that 57.8% of the held-out recall events had no scored week in the 26 weeks up to and including the week of the recall report.
  2. We said 57.8% is a floor because every bias runs the same way. One runs the other way: if the two files spell a make, model or part differently, complaints that exist look missing. It is a floor only for our exact matching.
  3. We said the design "actively destroys the one thing that predicts a recall". Complaint volume was in the model, with a positive weight. Volume alone ranked better than the full model (0.0331 against 0.0280), but we did not remove features one at a time, so we cannot say which choice cost what.
  4. We said only volume and severity had positive weights. Acceleration did too (+0.014).
  5. We said the registration came fifteen days before "the code that produced any number". It came before all of it, but the scoring code was written under three hours later. Only the recall-specific code came fifteen days later.
  6. The report names `2f914c2` as the results code. That is the checkout the run used, and it is a fair record of it, but the commit itself changed only notes. The code came from earlier commits, the last of them `43d5d6d`.
  7. We said predicted risk ran from 0.009 to 0.037. Those are averages of ten groups. Nine single cell-weeks scored near 1.0.
- **Effect on results:** None.

## C-003 · 2027-01-01 · Nursing homes: explanations stronger than the evidence

- **Where:** [`retrocast/hospital-care/REPORT.md`](retrocast/hospital-care/REPORT.md), its hostile review, and [`retrocast/DEAD-REGISTRATIONS.md`](retrocast/DEAD-REGISTRATIONS.md)
- **What is true:**
  1. We said every meaningful weight pointed the way the literature predicts. Registered-nurse hours did not (+0.113, so more nurse hours went with more predicted harm), and that weight is about as large as the one for contract staff (+0.119) that we did cite.
  2. We said a critic with no API key can rerun every number. The script fetches its inputs with our private storage keys unless they are already on disk, and the forecast's own requirements file leaves out `boto3` and `zstandard`, which are listed only in the repository's main one. The inputs themselves are public.
  3. We called the one passed mark, lead time, a real result. The comparison that flags every home in every week also passes it, at 161 days against our 154. Passing shows no skill at timing.
  4. We gave a "second cause", that the six-month window is short. Nothing tested that.
  5. The margin of 0.0755 comes from our scoring method, which draws straight lines between points. Many homes tie at a past rate of zero, and that flatters the comparison. In our recomputation a step method gives about 0.067. That figure is not in the published results. The forecast loses either way.
  6. The precision interval of 0.1773 to 0.1815 treats repeated weeks at one home as independent. The true uncertainty is wider.
  7. We called 3.48 hours "the CMS minimum". CMS had [published a repeal](https://www.federalregister.gov/documents/2025/12/03/2025-21792/medicare-and-medicaid-programs-repeal-of-minimum-staffing-standards-for-long-term-care-facilities) of that standard in December 2025, before our test was registered. It was only a cut-off in one input.
  8. We cited a "~110-day median gap between surveys". Nothing in this repository supports that figure.
  9. The report says its hostile review cleared six of six items. The same session that ran the test wrote that review. The independent check it asked for had not been done as of 2027-01-01.
  10. The hostile review and the list of failed tests cite an independent solve that agreed with the model, and the review cites a 20,000-epoch refit. Both were done during the session. Nothing in this repository reruns them.
- **Effect on results:** None.

## C-002 · 2027-01-01 · Nursing homes: a required second run was left out of the report

- **Where:** [`retrocast/hospital-care/REPORT.md`](retrocast/hospital-care/REPORT.md)
- **What was missing:** The workbook required a second run without homes that changed name, "published beside the headline". It was run and saved in `scorecard.json`, but the report never mentioned it.
- **What is true:** In that run recall was **0.5003, which is above the 0.50 pass mark**; the main run's 0.4605 is below it. The other two failures stand: precision 0.1537 against a mark of 0.35, and a ranking score of 0.1696 against 0.2443 for past citations. The second run as a whole fails too.
- **Worth knowing:** That run dropped the weeks of 2,457 renamed homes, and its alarm level was reset lower (0.1507, against 0.1686). It still counted all 4,643 harm events, so those at the dropped homes were automatic misses. That makes 0.5003 a different thing from recall among the homes that stayed. The registration lists this run as reported, not graded.
- **Effect on results:** None. The main run is the registered test and it fails three of four marks.

## C-001 · 2027-01-01 · CMS does keep old nursing-home files

- **Where:** [`retrocast/hospital-care/REPORT.md`](retrocast/hospital-care/REPORT.md) section 5, its hostile review (H-02), its pre-registration (section 1), [`retrocast/DEAD-REGISTRATIONS.md`](retrocast/DEAD-REGISTRATIONS.md), and [`indexes/hospital-care/WORKBOOK.md`](indexes/hospital-care/WORKBOOK.md)
- **We said:** CMS overwrites the citation file, so older versions would "exist nowhere else", and a second version of the test would have to wait for our own collection.
- **What is true:** CMS publishes [dated archives of its nursing-home files](https://data.cms.gov/provider-data/archived-data/nursing-homes) going back to January 2019, roughly monthly with a few months missing. Its [FAQ](https://data.cms.gov/provider-data/about/faq) says the snapshots made before July 2026 hold every dataset for the topic, and that newer archives hold only files that changed. CMS says it keeps seven years, so the oldest will drop off in time.
- **So:** Older citation files could have been used in July 2026. Having one version was our oversight, not a limit of the data. Our archive is not the only source of this history, and "the archive is the repair" was wrong.
- **How we know:** Read on the live CMS pages on 2027-01-01. We did not open the archive files. CMS's server refused a request from our script, and we did not try to get round that.
- **Effect on results:** None. The pre-registration is frozen and keeps its original words.
