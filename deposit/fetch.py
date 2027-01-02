#!/usr/bin/env python
"""Get the exact input files for a re-run, with no account and no keys.

    python -m deposit.fetch nursing-homes     # inputs of the nursing-home test, about 500 MB
    python -m deposit.fetch warn-changes      # inputs of the layoff-notice study, about 20 MB

Files come from a deposit's own `data/` folder if there is one (--data), otherwise from the public
archive address. Every file is unpacked and its SHA-256 compared with the one written down when the
test or study was fixed. One mismatch stops the run and nothing bad is kept.

The vehicle-recall test needs NHTSA's complaints file, which holds personal details. This tool
does not fetch it. Our saved copy is in the public archive and the report gives its address.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import sys
import time
import urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
BASE = "https://archive.theexhaust.org/"


class WrongFile(Exception):
    """The bytes are not the bytes that were used."""


def unpack(key, blob):
    if not key.endswith(".zst"):
        return blob
    import zstandard
    with zstandard.ZstdDecompressor().stream_reader(blob) as r:
        return r.read()


def check(key, blob, sha256):
    got = hashlib.sha256(unpack(key, blob)).hexdigest()
    if got != sha256:
        raise WrongFile(f"{key}\n  expected {sha256}\n  got      {got}")


def download(key):
    req = urllib.request.Request(BASE + key, headers={"User-Agent": "theexhaust-rerun/1"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def targets(what, out):
    """-> [(archive key, sha256, where to put it)]"""
    if what == "nursing-homes":
        from retrocast.hospital_care import run_v1
        pins = [run_v1.DEFICIENCIES] + list(run_v1.PBJ_VINTAGES.values())
        folder = pathlib.Path(out) if out else REPO / ".cache" / "hospital-care"
        # The test looks for its inputs under this name, and hashes them again itself.
        return [(p["r2_key"], p["sha256"], folder / (p["sha256"][:16] + ".zst")) for p in pins]
    doc = json.loads((REPO / "studies" / "warn-changes" / "inputs.json").read_text(encoding="utf-8"))
    folder = pathlib.Path(out) if out else REPO / ".cache" / "warn-changes"
    return [(f["key"], f["sha256"], folder / f["key"]) for files in doc["states"].values() for f in files]


def fetch(jobs, data=None, get=download, pause=0.1, log=print):
    done = {"already here": 0, "from the deposit": 0, "downloaded": 0}
    for key, sha, dest in jobs:
        dest = pathlib.Path(dest)
        local = pathlib.Path(data) / key if data else None
        if dest.exists():
            check(key, dest.read_bytes(), sha)
            done["already here"] += 1
            continue
        if local is not None and local.exists():
            blob, how = local.read_bytes(), "from the deposit"
        else:
            blob, how = get(key), "downloaded"
            time.sleep(pause)
        check(key, blob, sha)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        part.write_bytes(blob)
        os.replace(part, dest)
        done[how] += 1
    log(f"{len(jobs)} files, every fingerprint matches: {done}")
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["nursing-homes", "warn-changes"])
    ap.add_argument("--data", default=None, help="the data/ folder of a deposit, to avoid downloading")
    ap.add_argument("--out", default=None, help="where to put the files")
    a = ap.parse_args(argv)
    data = a.data or (REPO.parent / "data" if (REPO.parent / "data").is_dir() else None)
    try:
        fetch(targets(a.what, a.out), data)
    except WrongFile as e:
        print(f"STOPPED. This is not the file that was used:\n{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
