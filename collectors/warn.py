"""C2 — WARN Watch fleet archiver (state layoff-notice ground truth for Shadow Layoffs).

Snapshots each state's PRIMARY WARN (Worker Adjustment and Retraining Notification) source
(collectors/seed_warn.json) to immutable storage, per-state content-hash dedupe, one shared 'warn'
logical heartbeat with per-state detail in HEALTH (SPEC-03 §1, mirrors the ats-boards fleet). WARN
notices are amended/removed silently → perishable; every uncollected day loses the diff.

W-004 steer (WORKPLAN): **store the raw payload ALWAYS**; parse what's parseable (a best-effort
notice count) as manifest metadata — a parse miss is metadata (`parse_ok=false`), NOT a quarantine.
Quarantine is reserved for FETCH failures (transport error / non-200 / block page) — those alarm and
withhold the heartbeat. Parsing is stdlib-only (no new R1 deps): CSV/JSON exactly; XLSX/HTML via
lightweight row counters; PDF/unknown → store raw, count withheld.

Covenant (SPEC-01 §4): honest UA (framework `DEFAULT_UA`), one polite pass per state per firing
(a source that splits its list over pages is read page by page, paused between requests),
primary state sources only (aggregators are cross-checks, never sources), no auth/ToS/CAPTCHA
surface (each seed entry is onboarding-verified). 403-ladder: a datacenter-IP 403 → run from the
operator box (step b); a collector-specific block/CAPTCHA → STOP + gate (never evade).
A seed entry with `"on_hold": "GATE-..."` is never requested, from anywhere, until the operator
decides that gate. Step (b) is not for a source whose terms refuse automated tools.

    python -m collectors.warn --verify [--local-root DIR] [--only CA] [--max-bytes N]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin

import zstandard as zstd

from .framework import (POLITE_PAUSE_S, LocalFSBackend, git_ref, http_get, load_state, polite_pause,
                        read_manifest, select_storage, sha256_hex, utcnow_iso)

# Formats stored as-is (already compressed); everything else is zstd-compressed before store.
_PRECOMPRESSED = {"xlsx", "xls", "pdf", "zip"}

# Version of the best-effort parsers below (SPEC-01 §3 "schema version"). Written into every
# manifest entry so a consumer can tell a real volume shift from a parser change (W-005c/F18).
# BUMP THIS on any change to parse_count / _RowTdCounter / _count_xlsx_rows behavior.
PARSER_VERSION = "warn-parse-v1"

# Volume-anomaly bands (SPEC-01 §5 / SPEC-03 §2), applied per state when the payload parses.
VOLUME_BAND = (0.5, 3.0)
VOLUME_EXTREME = (0.25, 5.0)
# A source that publishes one page per calendar year restarts from zero each January, so growth is
# judged against at least this many rows: 1 notice -> 6 in the first week is not an anomaly.
# The collapse side is NOT relaxed.
YEARLY_GROWTH_FLOOR = 20
# A closed year keeps being read until the end of March: notices filed in the last days of December
# are posted to the OLD year's page after the new one opens, and existing ones are still amended.
PRIOR_YEAR_MONTHS = 3
MAX_PAGES = 30                     # runaway guard; reaching it alarms, it never truncates silently


def load_seed(path):
    return json.load(open(path, encoding="utf-8")).get("states", [])


# --------------------------------------------------------------------------- source resolution
def resolve_data_url(entry, *, fetch=http_get):
    """Return the concrete data URL to fetch. Direct `data_url` wins; otherwise a `landing_url` +
    `link_regex` resolves the current link off the landing page (states rotate yearly filenames —
    mirrors cms_deficiencies.resolve_csv_url). Raises if a landing resolve finds nothing."""
    if entry.get("data_url"):
        return entry["data_url"]
    landing, rx = entry.get("landing_url"), entry.get("link_regex")
    if not (landing and rx):
        raise ValueError(f"seed entry for {entry.get('state')} has neither data_url nor landing_url+link_regex")
    _s, _h, body = fetch(landing, timeout=120)
    m = re.search(rx, body.decode("utf-8", errors="replace"))
    if not m:
        raise RuntimeError(f"{entry.get('state')}: link_regex matched nothing on {landing}")
    return urljoin(landing, m.group(m.lastindex or 0))


# --------------------------------------------------------------------------- best-effort parsing
class _RowTdCounter(HTMLParser):
    """Counts HTML table rows that hold at least one <td> (i.e. data rows, not <th> header rows)."""
    def __init__(self):
        super().__init__()
        self.rows = 0
        self._in_tr = False
        self._td_in_tr = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._in_tr, self._td_in_tr = True, False
        elif tag == "td" and self._in_tr:
            self._td_in_tr = True

    def handle_endtag(self, tag):
        if tag == "tr" and self._in_tr:
            if self._td_in_tr:
                self.rows += 1
            self._in_tr = False


def _count_xlsx_rows(raw: bytes):
    """Row count of the densest worksheet in an .xlsx (a zip of XML), stdlib-only. Best effort."""
    zf = zipfile.ZipFile(io.BytesIO(raw))
    sheets = [n for n in zf.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml")]
    if not sheets:
        raise ValueError("no worksheets")
    best = max(zf.read(n).count(b"<row ") for n in sheets)
    return max(best - 1, 0)  # minus header row


def parse_count(fmt: str, raw: bytes):
    """(parsed_rows, parse_ok). Never raises — a parse miss is metadata, not a failure."""
    fmt = (fmt or "").lower()
    try:
        if fmt in ("csv", "socrata-csv", "tsv"):
            import csv
            delim = "\t" if fmt == "tsv" else ","
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace")), delimiter=delim))
            return (max(len(rows) - 1, 0), True) if rows else (0, True)
        if fmt in ("json", "socrata-json"):
            j = json.loads(raw)
            if isinstance(j, list):
                return len(j), True
            for k in ("data", "results", "records", "value"):
                if isinstance(j.get(k), list):
                    return len(j[k]), True
            return None, False
        if fmt == "xlsx":
            return _count_xlsx_rows(raw), True
        if fmt in ("html", "html-table"):
            p = _RowTdCounter()
            p.feed(raw.decode("utf-8", errors="replace"))
            return p.rows, True
    except Exception:
        return None, False
    return None, False  # xls / pdf / unknown → store raw, no count


# --------------------------------------------------------------------------- archive one state
def _ext_for(fmt: str) -> str:
    fmt = (fmt or "").lower()
    return {"socrata-csv": "csv", "socrata-json": "json", "html-table": "html"}.get(fmt, fmt or "bin")


def _update_manifest(storage, datepath, entry, fname, full_hash, parsed_rows, parse_ok, source_url,
                     ref="", volume_band="ok"):
    mkey = f"raw/{datepath}/manifest.json"
    man = read_manifest(storage, mkey) or {
        "collector": f"warn-{entry['state'].lower()}", "state": entry["state"],
        "agency": entry.get("agency", ""), "date": datepath.split("/", 2)[-1],
        "git_ref": ref,                      # SPEC-01 §3: manifests carry the collector git ref
        "schema_version": PARSER_VERSION,    # ...and which parser produced parsed_rows (F18)
        "files": [],
    }
    man["files"].append({
        "file": fname, "sha256": full_hash, "format": entry.get("format", ""),
        "parsed_rows": parsed_rows, "parse_ok": parse_ok, "volume_band": volume_band,
        "schema_version": PARSER_VERSION, "source_url": source_url,
        "stored_at": utcnow_iso(),
    })
    storage.put(mkey, json.dumps(man, indent=2).encode())


def volume_band(rec, parsed_rows, parse_ok, growth_floor=0):
    """Per-state volume-anomaly detection (W-005c/F12). W-004 relaxed schema-drift quarantining to
    parse-as-metadata; it did NOT waive the volume detector, so a flagship state silently collapsing
    from ~800 parsed rows to 3 must still flag. States that legitimately always parse to 0 (PA/WI —
    link lists, not tables) have a 0 median and are exempt rather than permanently 'anomalous'."""
    if not parse_ok or parsed_rows is None:
        return "unparsed", rec.get("rows_history", [])
    hist = (rec.get("rows_history", []) + [parsed_rows])[-8:]
    prior = rec.get("rows_median")
    band = "ok"
    if prior:                                  # 0/None median -> no baseline to judge against
        lo, hi = VOLUME_BAND
        xlo, xhi = VOLUME_EXTREME
        up = max(prior, growth_floor)
        if parsed_rows < xlo * prior or parsed_rows > xhi * up:
            band = "extreme"
        elif parsed_rows < lo * prior or parsed_rows > hi * up:
            band = "anomaly"
    return band, hist


def _quarantine(rec, kind, extra=None):
    """Record a per-state quarantine + advance its fail streak. At 3 consecutive failures the state
    PAUSES itself and the fleet asks for one gate (SPEC-03 §2) — otherwise a state that rotates its
    yearly filename alarms 2x/day forever and never surfaces as a decision (W-005c/F05)."""
    streak = rec.get("fail_streak", 0) + 1
    rec.update(last_run=utcnow_iso(), last_action=kind, fail_streak=streak, **(extra or {}))
    if streak >= 3:
        rec.update(paused=True)
    return streak


def archive_state(storage, entry, dt, node, *, fetch=http_get, max_bytes=None, ref="", page=None):
    """Archive one fetch unit. `page` (optional list) receives the fetched bytes, so the caller can
    read the source's own pagination links without requesting the page twice."""
    state = entry["state"]
    rec = node["states"].setdefault(state, {})
    fmt = entry.get("format", "")
    if rec.get("paused"):                        # cleared only by an operator decision on the gate
        return {"state": state, "action": "paused"}
    # 1) resolve + fetch. Any transport error / non-200 → quarantine (alarm), never silent.
    try:
        url = resolve_data_url(entry, fetch=fetch)
        url = url.replace("{year}", f"{dt:%Y}")  # e.g. FL's ?year={year} → the current UTC year
        status, _headers, raw = fetch(url, max_bytes=max_bytes, timeout=300)
    except Exception as e:
        _quarantine(rec, "quarantined-fetch", {"last_error": f"{type(e).__name__}: {e}"})
        return {"state": state, "action": "quarantined", "alarm": True, "error": str(e)}
    if status != 200 or not raw:
        # keep the non-200 body for forensics (it may be a block/notice page) — quarantine, don't pollute raw/
        # Reachable in production since framework.http_get now RETURNS non-2xx instead of raising (F13).
        if raw:
            storage.put(f"quarantine/warn/{state}/{dt:%Y%m%d}-{sha256_hex(raw)[:12]}.{_ext_for(fmt)}", raw)
        _quarantine(rec, "quarantined-fetch", {"last_status": status})
        return {"state": state, "action": "quarantined", "alarm": True, "status": status}

    if page is not None:
        page.append(raw)
    full_hash = sha256_hex(raw)
    h12 = full_hash[:12]
    if rec.get("last_hash") == full_hash:  # per-state dedupe (also the cron-drift defense)
        rec.update(last_success=utcnow_iso(), last_action="unchanged", source_url=url, fail_streak=0)
        return {"state": state, "action": "unchanged", "hash": h12}

    # 2) STORE RAW ALWAYS (the archive is the deliverable). Compress unless already-compressed.
    ext = _ext_for(fmt)
    if fmt in _PRECOMPRESSED:
        blob, stored_ext = raw, ext
    else:
        blob, stored_ext = zstd.ZstdCompressor(level=10).compress(raw), f"{ext}.zst"
    datepath = f"warn/{state}/{dt:%Y}/{dt:%m}/{dt:%d}"
    fname = f"{dt:%H%M}-{h12}.{stored_ext}"
    storage.put(f"raw/{datepath}/{fname}", blob)

    # 3) parse what's parseable → manifest metadata (never gates), but volume anomalies still FLAG
    parsed_rows, parse_ok = parse_count(fmt, raw)
    # A {year} source is a different page each January. Judging the new, near-empty one against
    # last year's median failed the whole job on 2027-01-01 (FL: 0 rows vs 101) and would have kept
    # failing until the new year filled up. A new year starts a new baseline.
    yearly = "{year}" in (entry.get("data_url") or "")
    if yearly and rec.get("source_year") != dt.year:
        rec.pop("rows_history", None)
        rec.pop("rows_median", None)
        rec["source_year"] = dt.year
    band, hist = volume_band(rec, parsed_rows, parse_ok, YEARLY_GROWTH_FLOOR if yearly else 0)
    if entry.get("partial_list"):           # page 2+ of a list: its length is where the list ends,
        band = "ok" if parse_ok else band   # not a volume signal (page 1 carries that)
    _update_manifest(storage, datepath, entry, fname, full_hash, parsed_rows, parse_ok, url,
                     ref=ref, volume_band=band)
    rec.update(last_success=utcnow_iso(), last_action="stored", last_hash=full_hash, source_url=url,
               parsed_rows=parsed_rows, parse_ok=parse_ok, raw_bytes=len(raw), stored_bytes=len(blob),
               key=f"raw/{datepath}/{fname}", volume_band=band, fail_streak=0,
               rows_history=hist, rows_median=(sorted(hist)[len(hist) // 2] if hist else None))
    # Extreme volume still STORES (data is data) but alarms — SPEC-03 §2.
    return {"state": state, "action": "stored", "hash": h12, "parsed_rows": parsed_rows,
            "parse_ok": parse_ok, "bytes": len(raw), "volume_band": band,
            "alarm": band == "extreme"}


def _linked_pages(param, raw):
    """Page numbers the source itself links to. Nothing is guessed: no link, no request."""
    rx = rb"[?&;]" + re.escape(param).encode() + rb"=(\d{1,4})\b"
    return {int(n) for n in re.findall(rx, raw)}


def archive_paged(storage, entry, dt, node, *, fetch=http_get, max_bytes=None, ref="", pause=None):
    """Archive a {year}/paged source completely -> [result, ...], the state's own result first.

    FL lists 100 notices per page and one list per calendar year. Only page 1 of the current year
    was ever read, so older notices (and amendments to them) were never saved, and everything still
    being posted to the old year was dropped at midnight UTC on January 1.

    Every further page is its own unit, "<ST>-<year>[-p<n>]", with its own dedupe, fail streak,
    pause and `raw/warn/<unit>/` prefix. Page 1 of the current year keeps the plain state key and
    prefix, so readers of `raw/warn/<ST>/` still see exactly one list there."""
    pause = pause or (lambda: None)
    st, url_t, param = entry["state"], entry.get("data_url") or "", entry.get("page_param")
    if "{year}" not in url_t:
        return [archive_state(storage, entry, dt, node, fetch=fetch, max_bytes=max_bytes, ref=ref)]
    years = [dt.year] + ([dt.year - 1] if dt.month <= PRIOR_YEAR_MONTHS else [])
    for k in [k for k in node["states"] if re.fullmatch(re.escape(st) + r"-\d{4}(-p\d+)?", k)]:
        # a paused unit stays: only an operator decision clears a pause, not the calendar
        if int(k[len(st) + 1:][:4]) not in years and not node["states"][k].get("paused"):
            del node["states"][k]           # a closed year's dedupe cache; the archive keeps its bytes
    results = []
    for year in years:
        base = url_t.replace("{year}", str(year))
        unit = f"{st}-{year}"
        first = entry if year == dt.year else {**entry, "state": unit, "data_url": base}
        if results:
            pause()
        page = []
        results.append(archive_state(storage, first, dt, node, fetch=fetch, max_bytes=max_bytes,
                                     ref=ref, page=page))
        if not (param and page):
            continue
        last, n = max(_linked_pages(param, page[0]), default=1), 2
        while n <= last:
            if n > MAX_PAGES:
                results.append({"state": unit, "action": "error", "alarm": True,
                                "error": f"source links to page {last}; stopped at {MAX_PAGES}"})
                break
            pause()
            page = []
            results.append(archive_state(
                storage, {**entry, "state": f"{unit}-p{n}", "partial_list": True,
                          "data_url": f"{base}{'&' if '?' in base else '?'}{param}={n}"},
                dt, node, fetch=fetch, max_bytes=max_bytes, ref=ref, page=page))
            if page:                        # long lists only link to the next few pages
                last = max(last, max(_linked_pages(param, page[0]), default=1))
            n += 1
    return results


# --------------------------------------------------------------------------- fleet
def run_fleet(seed_path, storage, health_path=None, heartbeat_url=None, repo_root=".",
              fetch=http_get, max_bytes=None, only=None, pause_s=None, sleeper=None):
    seed = load_seed(seed_path)
    states = [e for e in seed if not e.get("on_hold")]
    held = sorted(e["state"] for e in seed if e.get("on_hold"))
    if only:
        want = {s.strip().upper() for s in (only if isinstance(only, (list, set)) else [only])}
        states = [e for e in states if e["state"].upper() in want]
    health = load_state(health_path)
    node = health.setdefault("collectors", {}).setdefault("warn", {})
    node.setdefault("states", {})
    dt = datetime.now(timezone.utc)
    ref = git_ref(repo_root)          # resolved once per fleet run (one subprocess, not one per state)
    results = []

    def pause():                       # SPEC-01 §4.1: rate-limit + jitter between same-fleet requests
        polite_pause(POLITE_PAUSE_S if pause_s is None else pause_s, sleeper=sleeper)

    for i, e in enumerate(states):
        if i:
            pause()
        try:
            results.extend(archive_paged(storage, e, dt, node, fetch=fetch, max_bytes=max_bytes,
                                         ref=ref, pause=pause))
        except Exception as ex:        # storage/manifest failure on ONE state must not end the run
            node["states"].setdefault(e.get("state", "?"), {}).update(
                last_run=utcnow_iso(), last_action="error", last_error=f"{type(ex).__name__}: {ex}")
            results.append({"state": e.get("state", "?"), "action": "error", "alarm": True,
                            "error": str(ex)})
    stored = sum(1 for r in results if r["action"] == "stored")
    quarantined = sum(1 for r in results if r["action"] in ("quarantined", "error"))
    # From the records, not this run's results: a paused unit of a closed year is no longer visited
    # after March, but only the operator clears a pause. A held state's pause is settled by its gate.
    active = {k: v for k, v in node["states"].items() if k.split("-")[0] not in held}
    paused = sorted(k for k, v in active.items() if v.get("paused"))
    extreme = [r["state"] for r in results if r.get("volume_band") == "extreme"]
    # last_action must REPORT the quarantine, or _collector.yml skips the state commit and the
    # quarantine/pause evidence never reaches main (W-005c/F01). last_success means what it says.
    node.update(last_action=("quarantined" if quarantined else ("stored" if stored else "unchanged")),
                git_ref=ref, state_count=len(states), quarantined=quarantined,
                paused_states=paused, held_states=held, volume_extreme=extreme)
    node.update(**({"last_success": utcnow_iso()} if not quarantined else {"last_run": utcnow_iso()}))
    gate = _fleet_gate(node, "warn", active)
    if health_path:
        health["generated"] = utcnow_iso()
        os.makedirs(os.path.dirname(health_path) or ".", exist_ok=True)
        json.dump(health, open(health_path, "w", encoding="utf-8"), indent=2)
    # An empty fleet is a silent stop, not a success — never ping the dead-man green (F15).
    empty = not states
    hb = _heartbeat(heartbeat_url, ok=(quarantined == 0 and not empty), withhold=("paused" if paused else None))
    return {"states": len(states), "stored": stored,
            "unchanged": sum(1 for r in results if r["action"] == "unchanged"),
            "quarantined": quarantined, "paused": paused, "empty": empty,
            "volume_extreme": extreme, "held": held, "needs_gate": gate, "heartbeat": hb, "results": results}


def _fleet_gate(node, collector, units):
    """Surface a paused unit as a node-level `needs_gate` so weekly.file_collector_gates — which
    only reads top-level collector records — can file exactly one source gate (W-005c/F05).
    The value ends up inside a gate FILENAME, so it must stay slug-safe."""
    paused = sorted(k for k, v in units.items() if v.get("paused"))
    if paused:
        names = "-".join(re.sub(r"[^A-Za-z0-9._-]+", "-", p) for p in paused)
        node["needs_gate"] = f"{collector}-fetch-3x-{names}"
    else:
        node.pop("needs_gate", None)
    return node.get("needs_gate")


def _heartbeat(url, ok=True, withhold=None):
    """Ping the logical 'warn' healthcheck (SPEC-02 §1). Inert if unset; any quarantine → /fail.
    Never raises into the caller.

    `withhold`: a state is paused, so nothing is collecting it. Pinging success would flip the check
    back to UP on the very next firing after the third failure, which is how CA stayed dark from
    2026-12-09 with every run green. Same rule as cms-pbj (W-007c/G03); a failure still pings. A
    state on hold does not withhold: that is a filed decision, listed in `held_states` on every run."""
    if ok and withhold:
        return f"withheld({withhold})"
    if not url:
        return "unset"
    target = url if ok else url.rstrip("/") + "/fail"
    try:
        http_get(target, timeout=15)
        return "pinged"
    except Exception as e:
        return f"err:{type(e).__name__}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--local-root", default="local-archive")
    ap.add_argument("--seed", default=os.path.join(os.path.dirname(__file__), "seed_warn.json"))
    ap.add_argument("--only", default=None, help="comma-separated state codes, e.g. CA,NY")
    ap.add_argument("--max-bytes", type=int, default=None)
    args = ap.parse_args()
    hp = os.path.join(args.local_root, "HEALTH.json") if args.verify else os.path.join("ops", "state", "health", "warn.json")
    storage = LocalFSBackend(args.local_root) if args.verify else select_storage(args.local_root)
    heartbeat = None if args.verify else os.environ.get("HC_WARN")
    only = args.only.split(",") if args.only else None
    res = run_fleet(args.seed, storage, health_path=hp, heartbeat_url=heartbeat, max_bytes=args.max_bytes, only=only)
    print(json.dumps({k: v for k, v in res.items() if k != "results"}, indent=2))
    for r in res["results"]:
        print("  ", r)
    # SPEC-02 §1 job contract: any quarantine → exit nonzero loudly (alarms via SPEC-03).
    # An empty fleet exits nonzero too: collecting nothing is the silent stop, not a clean run.
    raise SystemExit(2 if (res["quarantined"] or res["empty"] or res["volume_extreme"]) else 0)
