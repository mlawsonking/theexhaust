#!/usr/bin/env python
"""Write catalogue/index.csv: one line for every file held in the archive.

    python -m catalogue.build_index            # print a summary, change nothing
    python -m catalogue.build_index --write    # also write catalogue/index.csv and index-meta.json

READ-ONLY against the archive: it lists objects and reads the small manifest files. It never
writes, moves or deletes an archived object.

Each line comes from two records that must agree: the bucket's own listing (the file exists, and is
this many bytes) and the day's manifest (the full SHA-256, when it was stored, where it came from).
A manifest entry with no file behind it stops the run. A file with no manifest entry is kept and
marked, because leaving it out would hide it.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

INDEX = os.path.join(ROOT, "catalogue", "index.csv")
META = os.path.join(ROOT, "catalogue", "index-meta.json")
FIELDS = ["collection", "key", "sha256", "stored_bytes", "stored_at", "source_url", "manifest"]
HASH12 = re.compile(r"-([0-9a-f]{12})\.")


class ArchiveMismatch(Exception):
    """The archive's own records contradict each other. Nothing is written."""


def collection_of(key):
    """raw/warn/CA/... -> warn/CA; raw/ats-boards/ashby/Ramp/... -> ats-boards/ashby/Ramp;
    raw/cms-pbj/2026Q1/... -> cms-pbj. Quarantined files carry a quarantine/ prefix."""
    parts = key.split("/")
    head, name = parts[0], parts[1]
    if name == "warn":
        # A backfill prefix such as IL-2026-07 belongs to its state.
        name = "warn/" + parts[2].split("-")[0]
    elif name == "ats-boards":
        name = "/".join(parts[1:4])
    return name if head == "raw" else f"{head}/{name}"


def rows_from(listing, manifests):
    """listing: {key: bytes}; manifests: {manifest key: parsed dict} -> (rows, unlisted keys)."""
    rows, seen = [], set()
    for mkey in sorted(manifests):
        folder = mkey.rsplit("/", 1)[0]
        for f in manifests[mkey].get("files", []):
            key = f"{folder}/{f['file']}"
            if key not in listing:
                raise ArchiveMismatch(f"{mkey} lists {f['file']}, but the archive does not hold it")
            m = HASH12.search(f["file"])
            if not re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) or (m and m.group(1) != f["sha256"][:12]):
                raise ArchiveMismatch(f"{key}: the hash in the manifest does not match the file name")
            if key in seen:
                continue
            seen.add(key)
            rows.append({"collection": collection_of(key), "key": key, "sha256": f["sha256"],
                         "stored_bytes": listing[key], "stored_at": f.get("stored_at", ""),
                         "source_url": f.get("source_url", ""), "manifest": "yes"})
    for key in sorted(listing):
        if key in seen or key.endswith("/manifest.json") or key.split("/")[0] not in ("raw", "quarantine"):
            continue
        rows.append({"collection": collection_of(key), "key": key, "sha256": "",
                     "stored_bytes": listing[key], "stored_at": "", "source_url": "",
                     "manifest": "no"})
    rows.sort(key=lambda r: r["key"])
    return rows


def render_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def read_archive():
    from collectors.framework import select_storage
    st = select_storage("catalogue")
    listing = {}
    for page in st.s3.get_paginator("list_objects_v2").paginate(Bucket=st.bucket):
        for o in page.get("Contents", []):
            listing[o["Key"]] = o["Size"]
    mkeys = [k for k in listing if k.endswith("/manifest.json")]
    with ThreadPoolExecutor(12) as ex:
        manifests = dict(zip(mkeys, ex.map(lambda k: json.loads(st.get(k)), mkeys)))
    return listing, manifests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    listing, manifests = read_archive()
    rows = rows_from(listing, manifests)
    text = render_csv(rows)
    import hashlib
    meta = {"read_at": started, "files": len(rows), "stored_bytes": sum(r["stored_bytes"] for r in rows),
            "without_manifest": sum(r["manifest"] == "no" for r in rows),
            "index_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    print(json.dumps(meta, indent=2))
    if args.write:
        with open(INDEX, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        with open(META, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, indent=2)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
