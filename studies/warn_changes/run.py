#!/usr/bin/env python
"""Run the layoff-notice change study on the archived copies.

    python -m deposit.fetch warn-changes                     # get the inputs, no keys needed
    python -m studies.warn_changes.run count   --out <folder>   # every candidate, unsorted
    (a reviewer sorts <folder>/to-sort.jsonl into <folder>/sorted.jsonl)
    python -m studies.warn_changes.run draw    --out <folder>   # the audit sample
    (a second reviewer writes <folder>/audited.jsonl)
    python -m studies.warn_changes.run verdict --out <folder>   # totals by state and the stop rule

It refuses to start unless the counting rules are already on the public main branch, unchanged. The
output folder must be outside the repository, because the working files name employers.
"""
import argparse
import hashlib
import json
import math
import pathlib
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta

from deposit import fetch as F
from studies.warn_changes import count as C
from studies.warn_changes import read as rd

REPO = pathlib.Path(__file__).resolve().parents[2]
RULES = ("studies/warn-changes/RULES.md", "studies/warn-changes/inputs.json")
HEALTH = "ops/state/health/warn.json"
FETCH_CODE = ("collectors/warn.py", "collectors/framework.py", "collectors/seed_warn.json",
              ".github/workflows/_collector.yml", ".github/workflows/collect-warn.yml")
SETTLE = timedelta(hours=24)          # from a commit to fetching code until every run surely used it
BRANCH = "origin/main"
ENTRY_TEST = ("MD", "WI", "PA")
NOT_BEFORE = {"WI": "2026-11-11T00:00:00Z"}       # RULES.md, section 3
LABELS = ("real edit", "noise", "unclear")


class Stop(SystemExit):
    pass


def git(*a):
    return subprocess.run(["git", "-C", str(REPO), *a], check=True, capture_output=True).stdout


def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def guard(out, show=git):
    """The rules were public first, this code is committed, and nothing private lands in the repo."""
    out = pathlib.Path(out).resolve()
    if out == REPO or REPO in out.parents:
        raise Stop("STOPPED: --out must be outside the repository")
    for p in RULES:
        try:
            public = show("show", f"{BRANCH}:{p}")
        except subprocess.CalledProcessError:
            raise Stop(f"STOPPED: {p} is not on {BRANCH} yet. Nothing is counted before it is.") from None
        if public.replace(b"\r\n", b"\n") != (REPO / p).read_bytes().replace(b"\r\n", b"\n"):
            raise Stop(f"STOPPED: {p} here differs from {BRANCH}")
    if show("status", "--porcelain", "--", "studies", "artifacts", "deposit").strip():
        raise Stop("STOPPED: uncommitted changes in the study code")
    return show("rev-parse", "HEAD").decode().strip()


def checks(cutoff, show=git):
    """{state: times of successful checks}, from the public history of the health record."""
    out = {}
    for h in show("log", "--format=%H", BRANCH, "--", HEALTH).decode().split():
        try:
            doc = json.loads(show("show", f"{h}:{HEALTH}"))
        except (ValueError, subprocess.CalledProcessError):
            continue
        for st, rec in doc.get("collectors", {}).get("warn", {}).get("states", {}).items():
            if rec.get("last_success") and when(rec["last_success"]) <= cutoff:
                out.setdefault(st, set()).add(when(rec["last_success"]))
    return out


def fetch_windows(show=git):
    times = [when(x) for x in show("log", "--format=%cI", BRANCH, "--", *FETCH_CODE).decode().split()]
    return [(t, t + SETTLE) for t in times]


def load(files, state, folder):
    copies, raws = [], {}
    for f in files:
        c = C.Copy(f["key"], f["sha256"], when(f["stored_at"]))
        blob = (folder / f["key"]).read_bytes()
        raw = F.unpack(f["key"], blob)
        if hashlib.sha256(raw).hexdigest() != f["sha256"]:
            c.why = "wrong hash"
        elif state in NOT_BEFORE and c.at < when(NOT_BEFORE[state]):
            c.why = "before the usable date"
        else:
            raws[c.key] = raw
            try:
                c.rows = rd.read(state, raw)
            except rd.Unreadable:
                c.rows = None
        copies.append(c)
    return sorted(copies, key=lambda c: c.at), raws


def excerpt(text, name, width=420, most=3):
    """What the copy shows around each mention of the employer."""
    words = [re.escape(w) for w in name.split()]
    if not words:
        return []
    return [" ".join(text[max(0, m.start() - 80):m.end() + width].split())
            for m in list(re.finditer(r"\W*\s*".join(words), text, re.I))[:most]]


def write(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def lines(path):
    return [json.loads(x) for x in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def do_count(out, folder=None):
    commit = guard(out)
    doc = json.loads((REPO / RULES[1]).read_text(encoding="utf-8"))
    folder = pathlib.Path(folder) if folder else REPO / ".cache" / "warn-changes"
    good, windows = checks(when(doc["cutoff_utc"])), fetch_windows()
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "summary.json").exists():
        raise Stop("STOPPED: this folder already holds a count. Use a new one and log why (RULES.md 7).")
    summary, cases, notices = {"commit": commit, "states": {}}, [], []
    for st, files in doc["states"].items():
        copies, raws = load(files, st, folder)
        if st in ENTRY_TEST:
            usable = C.choose(copies)
            for c in copies:                       # choose() runs again in Study, from a clean start
                c.why = "" if c.why in ("unreadable", "partial", "stale") else c.why
            three = [usable[0], usable[len(usable) // 2], usable[-1]] if usable else []
            test = rd.entry_test(st, [raws[c.key] for c in three])
            passed = bool(test) and all(ok for ok, _ in test)
            entry = {"passed": passed, "copies": [{"key": c.key, **facts} for c, (_, facts) in zip(three, test)]}
            if not passed:
                summary["states"][st] = {"entry_test": entry}
                continue
        else:
            entry = None
        s = C.Study(st, copies, good.get(st, ()), windows)
        texts = {}
        for c in s.cases:
            for k in (c["older"], c["newer"]):
                if k not in texts:
                    texts[k] = rd.raw_text(st, raws[k])
            c["evidence"] = C.evidence(c, raws[c["older"]], raws[c["newer"]])
            c["excerpt_older"] = excerpt(texts[c["older"]], c["employer"])
            c["excerpt_newer"] = excerpt(texts[c["newer"]], c["employer"])
            c["notice"] = f"{st}-{c.pop('track')}"
        cases += s.cases
        notices += [{"notice": f"{st}-{n}", "state": st, "headline": f["headline"],
                     "from_start": f["from_start"]}
                    for n, f in s.out.items() if f["headline"]]
        lost = Counter()                           # rows the evidence check cannot find, in every usable copy
        for c in s.use:
            source = rd.raw_rows(st, raws[c.key])
            lost[c.key] = sum(not rd.row_in(st, r.cells, source) for r in c.rows)
        summary["states"][st] = {"entry_test": entry, **s.totals(),
                                 "copies_with_rows_the_check_cannot_find": sum(n > 0 for n in lost.values()),
                                 "cases": len(s.cases), "cases_without_evidence": sum(not c["evidence"] for c in s.cases)}
    write(out / "cases.jsonl", cases)
    write(out / "notices.jsonl", notices)
    write(out / "to-sort.jsonl", blind(cases))
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8", newline="\n")
    return summary


def blind(cases):
    """What a reviewer sees: both copies' text, never the code's own label. In case-ID order."""
    seen = {c["id"]: {k: c[k] for k in ("id", "state", "older_text", "newer_text", "excerpt_older", "excerpt_newer")}
            for c in cases}
    return [seen[i] for i in sorted(seen)]


def draw(labels):
    """Section 8.3. `labels` is {case id: label}. -> the case ids to audit."""
    order = sorted(labels, key=lambda i: hashlib.sha256(f"20270101:{i}".encode()).hexdigest())
    if len(order) < 50:
        return order
    real = [i for i in order if labels[i] == "real edit"]
    rest = [i for i in order if labels[i] != "real edit"]
    a, b = min(30, len(real)), min(20, len(rest))
    a, b = min(len(real), 50 - b), min(len(rest), 50 - a)
    chosen = set(real[:a] + rest[:b])
    return [i for i in order if i in chosen]


def _labels(path, expected):
    got = {}
    for r in lines(path):
        if r["label"] not in LABELS or r["id"] in got:
            raise Stop(f"STOPPED: bad or repeated label for {r['id']} in {path}")
        got[r["id"]] = r["label"]
    if set(got) != set(expected):
        raise Stop(f"STOPPED: {path} has {len(got)} labels for {len(set(expected))} cases")
    return got


def verdict(cases, notices, labels, audit):
    """Sections 8 and 9."""
    sample = draw(labels)
    if set(audit) != set(sample):
        raise Stop("STOPPED: the audit does not cover exactly the drawn cases")
    agree = sum(audit[i] == labels[i] for i in sample)
    need = 48 if len(sample) == 50 else math.ceil(0.96 * len(sample))
    good = {c["notice"] for c in cases if c["counted"] and c["evidence"] and labels[c["id"]] == "real edit"
            and audit.get(c["id"], "real edit") == "real edit"}
    by = {}
    for n in notices:
        t = by.setdefault(n["state"], Counter())
        t["counted by the code"] += 1
        if n["notice"] in good:
            t["verified"] += 1
            t["verified " + n["headline"]] += 1
            t["verified, in the first copy" if n["from_start"] else "verified, appeared later"] += 1
    total = sum(t["verified"] for t in by.values())
    why = ([f"{total} verified changes, fewer than 30"] if total < 30 else []) + (
        [f"the audit agreed on {agree} of {len(sample)}, fewer than {need}"] if agree < need else [])
    return {"verified": total, "audited": len(sample), "agreed": agree, "needed": need,
            "stopped": bool(why), "why": why, "states": {k: dict(v) for k, v in sorted(by.items())},
            "labels": dict(Counter(labels.values()))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["count", "draw", "verdict"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", help="folder holding the inputs, if not .cache/warn-changes")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    if a.step == "count":
        s = do_count(out, a.data)
        print(json.dumps(s, indent=1))
        return 0
    guard(out)
    cases = lines(out / "cases.jsonl")
    labels = _labels(out / "sorted.jsonl", [c["id"] for c in cases])
    if a.step == "draw":
        show = {r["id"]: r for r in blind(cases)}
        keys = {c["id"]: c for c in cases}
        write(out / "to-audit.jsonl", [{**show[i], "older": keys[i]["older"], "newer": keys[i]["newer"]}
                                       for i in draw(labels)])
        print(f"{len(draw(labels))} cases to audit")
        return 0
    if (out / "verdict.json").exists():
        raise Stop("STOPPED: the stop rule was already judged on the first complete count (RULES.md 9)")
    v = verdict(cases, lines(out / "notices.jsonl"), labels, _labels(out / "audited.jsonl", draw(labels)))
    (out / "verdict.json").write_text(json.dumps(v, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(v, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
