# The Exhaust: data and results package

**Draft. Not deposited anywhere, and it has no DOI.**

This package holds dated copies of some US public data files, a list of every file in the wider
archive, and the full record of two forecasting tests. Both tests failed. The only state
layoff-notice file in `data/` is New Jersey's; the others are listed but left out.

## What you can use it for

- Check our results, or re-run the nursing-home test, from the exact files we used.
- See which version of a listed file we saved on which day, and confirm a copy you hold is the same.
- Use the two tests as worked examples of methods recorded before scoring, and of failure.

Do not use it to count layoffs, or as a complete history of any source. Read `KNOWN-GAPS.md` first.
CMS publishes its own dated nursing-home citation files going back further than ours.

## What is inside

| Item | What it is |
|---|---|
| `INDEX.csv` | Every file in the archive: key, SHA-256 of the unpacked file, size as stored, time saved, source address. The 21 set-aside files have only a key and a size |
| `data/` | Raw files, only from sources whose terms let us pass them on |
| `code/retrocast/` | Methods (`PRE-REGISTRATION-v1.md`), code, scorecards, reports and reviews for both tests |
| `code/indexes/` | The constants both methods were fixed with |
| `code/studies/` | Counting rules and input list for a study of changes to layoff notices |
| `CORRECTIONS.md` | What we got wrong |
| `KNOWN-GAPS.md` | What is missing, source by source, and why some raw files are left out |
| `TERMS.md` | The sources' terms and how we read them |
| `FILES.csv` | Size and SHA-256 of every other file in this package, exactly as it sits here. For a `.zst` file that is the packed file, so it differs from the one in `INDEX.csv` |
| `COMMIT.txt` | The exact version of the public repository the code came from |

`data/` may be absent if you have the small version of the package.

## Columns in INDEX.csv

| Column | Meaning |
|---|---|
| `collection` | Source, for example `cms-pbj` or `warn/NJ`. `quarantine/` marks files that did not match the expected layout |
| `key` | The file's place in the archive, and its path under `data/` |
| `sha256` | Fingerprint of the file as the source sent it, after unpacking `.zst`. Empty for the 21 set-aside files, as are the next columns except size |
| `stored_bytes` | Size as stored, often compressed |
| `stored_at` | When we saved it, in UTC, by our own clock |
| `source_url` | Where it came from |
| `manifest` | `yes` if our daily record lists the file |

## Check a file

Unpack it if the name ends in `.zst` (the free `zstd` tool does this), then compare its SHA-256 with
the index. A match shows it is the file we saved. The times are our own record. No outside party
certified them.

Links inside `CORRECTIONS.md` and the reports work from `code/` or on GitHub, not from the top folder.

## Re-run the nursing-home test

You need Python 3.11 or later, git, about 2 GB of disk and no account or key. The test checks from git
history that its method was recorded before its code ran, so it needs a full clone, not the `code/`
folder here.

```
git clone https://github.com/mlawsonking/theexhaust
cd theexhaust
git checkout <the commit in COMMIT.txt>
pip install numpy zstandard
python -m deposit.fetch nursing-homes
python -m retrocast.hospital_care.run_v1 --out rerun
```

Add `--data <this package>/data` to the fetch line to use the files here instead of downloading.
Compare `rerun/scorecard.json` with `retrocast/hospital-care/results/v1/scorecard.json`. The
`metrics`, `bars` and `pass` parts should match exactly. The date and commit will differ. A few numbers
in `comparators`, `model`, `diagnostics` and `operating_threshold` may differ in about the 15th
significant digit, which is rounding in the arithmetic library, not a different result. We did this from a
fresh copy with no keys on 2027-01-01 and got exactly that, in about three minutes after the download.

## The vehicle-recall test

Its code and results are here, but you cannot re-run it from this package. One input is NHTSA's
complaints file, which holds vehicle numbers and text written by drivers, so we left it out. NHTSA
publishes that file itself. Our saved copy is also in our public archive, and the report gives its address.
The code checks the file's fingerprint and refuses any other version, including NHTSA's current one.

## The layoff-notice study

`code/studies/warn-changes/RULES.md` has the counting rules, and `inputs.json` lists each file with its
fingerprint. `python -m deposit.fetch warn-changes` gets those files from our public archive and checks
them. Most are not in `data/`, because the states' terms do not clearly let anyone pass them on. Whether
the archive should go on serving them is an open question for its operator.

## Who made it

Most of the code, tests and reviews were written by AI tools working for one person. No outside expert
has reviewed the work.

## Licence

None chosen yet. Until one is, the code and text here are not licensed for reuse. Raw files stay under
their sources' terms.
