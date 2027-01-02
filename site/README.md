# site/

The public site. **Not live.** Going live is the operator's decision.

| Build | Command | What it makes |
|---|---|---|
| Record site (default) | `python -m sitegen.build` | Home, archive, both failed tests, method, corrections, status |
| Placeholder | `python -m sitegen.build --placeholder` | One page with no numbers |
| Layoff pages | `python -m sitegen.build --layoff-pages` | The older layoff, job-posting and feed pages. Off, kept for inspection. The workflow refuses to deploy them. |

Output goes to `site/dist/`, which git ignores. The code is in [`sitegen/`](../sitegen/), standard library only.

## Where the numbers come from

Nothing is typed into the pages. Counts and dates come from `catalogue/index.csv`, a listing of the
archive made by `python -m catalogue.build_index --write` (read-only, needs archive keys). Scores come
from the scorecards, check dates from `ops/state/health/`, and the reports and corrections are shown
from their own files. A damaged input stops the build before any page is replaced.

The reports, scorecards, corrections and collection notes are also held to a fingerprint in
`sitegen/pins.json`. After a change that is meant, read the file, then run
`python -m sitegen.record --approve`.

The index is a snapshot. Every page says when it was read.

## Going back to an earlier version

The site is built only from files in git, so any earlier version can be rebuilt:

1. In GitHub, open Actions, then **site**, then **Run workflow**.
2. Choose the tag or branch of the last good version, and the mode `record`.
3. Check the pages in the run's artifact before any deploy.

If a bad version is already live on Cloudflare Pages: open the project's deployments, find the last
good one and choose **Rollback to this deployment**. This needs no build.

The rebuild was tried on 2027-01-01 on a local machine: a changed version was built, the earlier
commit was rebuilt from git, and the two copies of the earlier version were identical byte for byte.
**The Cloudflare step has not been tried**, because nothing has been deployed.
