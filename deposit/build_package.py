#!/usr/bin/env python
"""Put the deposit together in a local folder. It uploads nothing.

    python -m deposit.build_package --out <folder>              # documents and code only
    python -m deposit.build_package --out <folder> --with-data  # also the cleared raw files

Layout:
    README.md  KNOWN-GAPS.md  TERMS.md  CITATION.cff  CORRECTIONS.md  INDEX.csv
    FILES.csv      every file here with its size and SHA-256
    code/          the repository parts needed to check or re-run the work, from one commit
    data/          raw files, only from collections marked include in sources.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import pathlib
import subprocess
import sys
import tarfile

REPO = pathlib.Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from deposit import fetch as F  # noqa: E402

# A list of what goes in, so a new folder in the repository cannot slip into a permanent record.
CODE = ["CORRECTIONS.md", "CITATION.cff", "requirements.txt", "indexes", "retrocast", "catalogue", "studies", "deposit"]
TOP = {"deposit/README.md": "README.md", "deposit/TERMS.md": "TERMS.md", "CITATION.cff": "CITATION.cff",
       "CORRECTIONS.md": "CORRECTIONS.md", "catalogue/index.csv": "INDEX.csv"}


class PackageError(Exception):
    pass


def rules():
    return json.loads((REPO / "deposit" / "sources.json").read_text(encoding="utf-8"))["collections"]


def choose(rows, allowed):
    """Rows that may be included. An unlisted collection stops the build. Set-aside files stay out."""
    out = []
    for r in rows:
        if r["collection"].startswith("quarantine/"):
            continue
        if r["collection"] not in allowed:
            raise PackageError(f"{r['collection']} has no entry in sources.json")
        if allowed[r["collection"]]["include"] is True:
            if r["manifest"] != "yes" or len(r["sha256"]) != 64:
                raise PackageError(f"{r['key']} has no recorded fingerprint")
            out.append(r)
    return out


def set_aside(rows):
    """{collection id: number of files kept but not counted}"""
    n = {}
    for r in rows:
        if r["collection"].startswith("quarantine/"):
            c = r["collection"][len("quarantine/"):]
            n[c] = n.get(c, 0) + 1
    return n


def known_gaps(collections, allowed, aside):
    unexplained = [c["id"] for c in collections if aside.get(c["id"]) and not c.get("set_aside")]
    if unexplained or set(aside) - {c["id"] for c in collections}:
        raise PackageError(f"set-aside files with no explanation in collections.json: {unexplained or aside}")
    lines = ["# Known gaps", "",
             "Made from `code/catalogue/collections.json` when this package was built. Dates, counts and "
             "sizes for every file are in `INDEX.csv`.", "",
             "A new copy is normally saved only when the source's file changes, so a small number of copies "
             "can mean either that little changed or that something was missed.", ""]
    for c in collections:
        a = allowed[c["id"]]
        lines += [f"## {c['title']} (`{c['id']}`)", "", c["about"], "",
                  ("**Raw files: included.** " if a["include"] else "**Raw files: not included.** ")
                  + a["reason"] + ".", ""]
        gaps = list(c["gaps"])
        if aside.get(c["id"]):
            gaps.append(f"Set aside: {aside[c['id']]} {c['set_aside']} They are not in this package.")
        lines += [f"- {g}" for g in gaps] or ["- None known."]
        lines.append("")
    return "\n".join(lines)


def build(out, with_data=False, get=F.download, commit="HEAD", log=print):
    out = pathlib.Path(out)
    if out.exists() and any(out.iterdir()):
        raise PackageError(f"{out} is not empty")
    allowed = rules()
    rows = list(csv.DictReader(io.StringIO((REPO / "catalogue" / "index.csv").read_text(encoding="utf-8"))))
    cols = json.loads((REPO / "catalogue" / "collections.json").read_text(encoding="utf-8"))["collections"]
    if {c["id"] for c in cols} != set(allowed):
        raise PackageError("sources.json and collections.json list different collections")
    picked = choose(rows, allowed)

    git = lambda *a: subprocess.run(["git", "-C", str(REPO), *a], check=True, capture_output=True).stdout
    dirty = git("status", "--porcelain", "--untracked-files=no", "--", *CODE).decode().strip()
    if dirty:
        raise PackageError(f"uncommitted changes would not be in the package:\n{dirty}")
    sha = git("rev-parse", commit).decode().strip()
    (out / "code").mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", sha, *CODE))) as tar:
        tar.extractall(out / "code", filter="data")
    for src, dst in TOP.items():
        (out / dst).write_bytes((out / "code" / src).read_bytes())
    (out / "COMMIT.txt").write_text(f"https://github.com/mlawsonking/theexhaust/commit/{sha}\n",
                                    encoding="utf-8", newline="\n")
    (out / "KNOWN-GAPS.md").write_text(known_gaps(cols, allowed, set_aside(rows)), encoding="utf-8", newline="\n")
    if with_data:
        F.fetch([(r["key"], r["sha256"], out / "data" / r["key"]) for r in picked], get=get, log=log)

    lines = ["path,bytes,sha256"]
    for p in sorted(x for x in out.rglob("*") if x.is_file()):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{p.relative_to(out).as_posix()},{p.stat().st_size},{h.hexdigest()}")
    (out / "FILES.csv").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    log(f"{len(lines) - 1} files from commit {sha[:12]}; raw files {'in' if with_data else 'left out of'} "
        f"this build: {len(picked)}, {sum(int(r['stored_bytes']) for r in picked) / 1e6:,.0f} MB")
    return picked


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--with-data", action="store_true")
    a = ap.parse_args()
    try:
        build(a.out, a.with_data)
    except (PackageError, F.WrongFile) as e:
        raise SystemExit(f"STOPPED: {e}")
