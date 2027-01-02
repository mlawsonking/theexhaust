#!/usr/bin/env python
"""Provision the healthchecks.io dead-man checks for the collector fleet (SPEC-03 §1).

OPERATOR ERRAND (W-003 item 1) — needs a healthchecks.io project API key, which only the operator
can mint. Once you have it, this replaces the whole manual dashboard dance:

  1. healthchecks.io -> your project -> Settings -> API Access -> create a key with
     "read/write" scope. Copy it.
  2. In the HC dashboard -> Integrations, add an **ntfy** integration once, pointed at topic
     `theexhaust-75Z` (the phone-confirmed topic). Every check below is created with channels="*",
     so it inherits this (and any other) integration automatically — no per-check wiring.
  3. From the repo root:
         # dry run (no network, no secrets) — prints the plan:
         C:\\ProgramData\\miniconda3\\python.exe ops/setup/healthchecks_setup.py
         # do it for real (creates/updates checks + sets HC_<COLLECTOR> Actions secrets via gh).
         # Asks for the key with hidden input; HEALTHCHECKS_API_KEY is used instead if it is set.
         # --retire pauses the old single check, which expects a daily ping from a Mon/Thu job. It
         # waits until the replacement has had its first ping: run the "collect-nhtsa-recalls"
         # workflow once, then run this same command again:
         C:\\ProgramData\\miniconda3\\python.exe ops/setup/healthchecks_setup.py --apply --retire theexhaust

Idempotent: checks are keyed unique on name, so re-running updates rather than duplicates. This also
re-homes nhtsa-recalls from the ad-hoc BUILD-00 check (named `theexhaust`) onto a properly-scheduled
check; --retire pauses the old one. The weekly-session + site-publish checks in the
SPEC-03 §1 budget are intentionally NOT created here: their runners don't exist yet, and a check for a
not-yet-running job just false-alarms. Add them when the weekly Task Scheduler job / the publisher land.
"""
from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
import urllib.error

# the old check -> the collector that used to ping it
REPLACED_BY = {"theexhaust": "nhtsa-recalls"}

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from opscore import healthchecks as hc  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Provision healthchecks.io collector checks (SPEC-03 §1).")
    ap.add_argument("--apply", action="store_true",
                    help="actually create/update checks and set Actions secrets (default: dry run)")
    ap.add_argument("--no-secrets", action="store_true",
                    help="with --apply, create checks but do NOT set HC_<COLLECTOR> Actions secrets")
    ap.add_argument("--retire", choices=sorted(REPLACED_BY), default=None,
                    help="with --apply, pause (not delete) this old check once its replacement is up")
    ap.add_argument("--repo", default=None, help="gh --repo target (default: this checkout's remote)")
    ap.add_argument("--repo-root", default=_REPO_ROOT)
    args = ap.parse_args(argv)
    if args.retire and args.no_secrets:
        ap.error("--retire needs the secrets set: without them no collector pings the new checks")

    wf_dir = os.path.join(args.repo_root, ".github", "workflows")
    specs = hc.collector_specs(wf_dir)

    print(f"Planned checks ({len(specs)}) from {wf_dir}:")
    print(f"  {'collector':<20} {'secret':<24} {'cron':<16} {'max-gap':>8} {'grace':>10}")
    for s in specs:
        print(f"  {s['collector']:<20} {s['secret']:<24} {s['cron']:<16} "
              f"{s['max_gap_hours']:>6}h  {s['grace'] // 3600:>7}h")

    if not args.apply:
        print("\n(dry run) re-run with --apply and HEALTHCHECKS_API_KEY set to create these.")
        return 0

    key = os.environ.get("HEALTHCHECKS_API_KEY", "").strip()
    if not key and sys.stdin.isatty():
        key = getpass.getpass("\nPaste the healthchecks.io read/write API key (nothing will show), then Enter: ").strip()
    if not key:
        print("\nERROR: HEALTHCHECKS_API_KEY is not set — cannot create checks.", file=sys.stderr)
        return 2
    if not key.isascii() or not key.isprintable() or " " in key:
        print("\nERROR: that does not look like an API key (spaces or line breaks in it).", file=sys.stderr)
        return 2
    try:
        return _apply(args, wf_dir, key)
    except (urllib.error.URLError, subprocess.CalledProcessError, OSError) as e:
        hint = " (403 on create: wrong key, a read-only key, or the plan's check limit)" \
            if getattr(e, "code", None) in (401, 403) else ""
        print(f"\nERROR: stopped part-way: {e}{hint}\nRunning the same command again is safe.", file=sys.stderr)
        return 1


def _apply(args, wf_dir: str, key: str) -> int:
    print("\nApplying...")
    results = hc.apply(wf_dir, key, set_secrets=not args.no_secrets, repo=args.repo)
    for r in results:
        flag = "secret set" if r["secret_set"] else "secret NOT set"
        print(f"  {r['collector']:<20} grace={r['grace'] // 3600}h  {flag}")       # never the ping URL: it is a secret
    problems = hc.verify(wf_dir, key)
    unset = [r["collector"] for r in results if not r["secret_set"]] if not args.no_secrets else []
    waiting = hc.waiting_for_first_ping(wf_dir, key)
    if waiting:
        print("\nNot guarding yet (each starts at its collector's next good run): " + ", ".join(waiting))
    retired = True
    if args.retire:
        # only once the replacement can really raise an alarm — otherwise nothing would be watching
        heir = REPLACED_BY[args.retire]
        if problems or unset:
            outcome = "left alone, the new checks are not complete"
        elif not hc.is_up(heir, key):
            outcome = (f"left alone until the new check is up. Run the collect-{heir} workflow once, "
                       "then run this same command again")
        else:
            outcome = hc.pause_check(args.retire, key)
        retired = outcome == "paused"
        print(f"\nold check {args.retire!r}: {outcome}")
    if problems or unset:
        for p in problems + [f"{c}: Actions secret not set" for c in unset]:
            print(f"  PROBLEM  {p}", file=sys.stderr)
        return 1
    if not retired:
        return 1
    print("\nDone: every check read back with the planned schedule. Confirm the checks show 'new'/'up' in the HC dashboard and that the ntfy "
          "integration is attached, then run the kill-one-collector drill (ops/playbooks/kill-drill.md).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
