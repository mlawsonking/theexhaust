"""The public record site: what the archive holds, two failed forecasts, method, corrections, status.

This is the DEFAULT site. The older layoff, job-posting and feed pages still exist in build.py and
stay off unless they are asked for by name.

Two rules shape this file:

* No figure is typed here. Every count, date, size and score comes from a file in the repository:
  catalogue/index.csv (a listing of the archive), the scorecards, the health files, or the reports
  and corrections themselves. `tests/test_record.py` fails if a figure is typed into the prose.
* A damaged input stops the build. Nothing is skipped quietly, and nothing is written until every
  page has been made, so the last good site stays where it is.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import posixpath
import re
from datetime import datetime, timedelta, timezone

from sitegen import build as core
from sitegen import markdown

esc = html.escape
REPO = core.REPO_URL

PINS = "sitegen/pins.json"
PINNED = ("CORRECTIONS.md", "catalogue/collections.json", "retrocast/hospital-care/REPORT.md",
          "retrocast/nhtsa-recalls/REPORT.md", "retrocast/hospital-care/results/v1/scorecard.json",
          "retrocast/nhtsa-recalls/results/v1/scorecard.json")

NAV = [("index.html", "Home"), ("archive.html", "Archive"), ("nursing-homes.html", "Nursing homes"),
       ("vehicle-recalls.html", "Vehicle recalls"), ("method.html", "Method"),
       ("corrections.html", "Corrections"), ("status.html", "Status")]
PAGES = tuple(href for href, _ in NAV) + ("index.csv",)

REPORTS = {"hospital-care": "nursing-homes.html", "nhtsa-recalls": "vehicle-recalls.html"}
LINK_MAP = {"CORRECTIONS.md": "corrections.html",
            "retrocast/hospital-care/REPORT.md": "nursing-homes.html",
            "retrocast/nhtsa-recalls/REPORT.md": "vehicle-recalls.html"}

CSS = core.CSS + """
h1,h2,h3,header.site .brand{font-family:Georgia,"Times New Roman",serif}
h3{font-size:17px;margin:1.6em 0 .4em}
main{max-width:800px}footer{max-width:800px}
nav a[aria-current=page]{color:var(--fg);font-weight:600}
.scroll{overflow-x:auto;margin:14px 0}.scroll table{min-width:520px}
blockquote{margin:16px 0;padding:2px 16px;border-left:3px solid var(--warn);background:var(--warnbg)}
pre{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:12px}
pre code{border:0;padding:0;background:none}code{overflow-wrap:anywhere}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.entry{border-top:1px solid var(--line);padding:6px 0 14px}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;margin:.5em 0}dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
@media (max-width:560px){header.site nav{margin-left:0;gap:8px 14px}dl{grid-template-columns:1fr;gap:0}dd{margin-bottom:8px}}
"""


class RecordInputError(core.RefusedBuild):
    """An input to the record site is missing, damaged or contradicts itself."""


# ------------------------------------------------------------------ inputs
def _read(root, rel):
    try:
        with open(os.path.join(root, *rel.split("/")), encoding="utf-8", newline="") as f:
            return f.read().replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as e:
        raise RecordInputError(f"{rel} cannot be read ({type(e).__name__}: {e})") from e


def _json(root, rel):
    try:
        doc = json.loads(_read(root, rel))
    except ValueError as e:
        raise RecordInputError(f"{rel} is not valid JSON ({e})") from e
    if not isinstance(doc, dict):
        raise RecordInputError(f"{rel} is not a JSON object")
    return doc


def _need(doc, path, where):
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise RecordInputError(f"{where} has no {path!r}")
        cur = cur[part]
    return cur


def fingerprints(root):
    return {rel: hashlib.sha256(_read(root, rel).encode("utf-8")).hexdigest() for rel in PINNED}


def check_pins(root):
    """Hand-written and frozen inputs must be exactly the ones somebody last read and approved. A
    report cut in half is still valid Markdown, so only a fingerprint can catch it."""
    pins, now = _json(root, PINS), fingerprints(root)
    changed = sorted(rel for rel in PINNED if pins.get(rel) != now[rel])
    if changed:
        raise RecordInputError(f"changed since last approved: {', '.join(changed)}. If the change is "
                               f"meant, read it and run: python -m sitegen.record --approve")


def check_verdicts(cards):
    """Work out each pass or fail again from the scores and marks, and compare."""
    for name, c in cards.items():
        every = [(name, c)] + [(f"{name}/{k}", v) for k, v in c["comparators"].items() if isinstance(v, dict)]
        for label, x in every:
            m, b, det = x["metrics"], c["bars"], x["pass_detail"]
            lead = m["median_lead_days"]
            want = {"beats_baseline": m["pr_auc"] >= m["baseline_pr_auc"] + b["auc_margin"],
                    "precision_ok": m["precision"] >= b["precision"],
                    "recall_ok": m["event_recall"] >= b["recall"],
                    "lead_ok": lead is not None and lead >= b["median_lead_days"]}
            wrong = [k for k, v in want.items() if det.get(k) != v]
            if wrong:
                raise RecordInputError(f"scorecard {label}: {wrong} contradict the scores")


def load_index(root):
    text = _read(root, "catalogue/index.csv")
    meta = _json(root, "catalogue/index-meta.json")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != _need(meta, "index_sha256", "index-meta.json"):
        raise RecordInputError("catalogue/index.csv does not match the fingerprint in index-meta.json")
    rows = list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        r["stored_bytes"] = int(r["stored_bytes"])
    if len(rows) != meta["files"] or sum(r["stored_bytes"] for r in rows) != meta["stored_bytes"]:
        raise RecordInputError("catalogue/index.csv and index-meta.json disagree on totals")
    return rows, meta, text


def load_collections(root, rows):
    doc = _json(root, "catalogue/collections.json")
    cols = _need(doc, "collections", "collections.json")
    if len({c["id"] for c in cols}) != len(cols):
        raise RecordInputError("collections.json lists a collection twice")
    described = {c["id"] for c in cols}
    held = {r["collection"] for r in rows}
    missing = {h for h in held if not h.startswith("quarantine/")} - described
    if missing or described - held:
        raise RecordInputError(f"collections.json does not match the archive: undescribed "
                               f"{sorted(missing)}, described but not held {sorted(described - held)}")
    return doc


def load_health(root, cols):
    """{health key: record}. Every collection needs one: a missing file is an error, not silence."""
    out, files = {}, {}
    for c in cols:
        name, _, part = c["health"].partition(":")
        if name not in files:
            files[name] = _need(_json(root, f"ops/state/health/{name}.json"),
                                f"collectors.{name}", f"health/{name}.json")
        rec = files[name]
        if part:
            rec = _need(rec, f"states.{part}", f"health/{name}.json")
        _moment(_need(rec, "last_success", f"health record {c['health']}"))
        out[c["health"]] = rec
    return out


def load_corrections(root):
    text = _read(root, "CORRECTIONS.md")
    entries = re.findall(r"^## (C-\d{3}) · (\d{4}-\d{2}-\d{2}) · (.+)$", text, re.M)
    if not entries or len(entries) != len(re.findall(r"^## ", text, re.M)):
        raise RecordInputError("CORRECTIONS.md has no entries, or one without a number, date and title")
    nums = [int(e[0][2:]) for e in entries]
    if nums != list(range(len(nums), 0, -1)):
        raise RecordInputError(f"CORRECTIONS.md entries are not numbered newest first without gaps: {nums}")
    return text, entries


# ------------------------------------------------------------------ small helpers
def _moment(iso):
    """A full UTC time, not before the archive's first year and not in the future."""
    try:
        t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError) as e:
        raise RecordInputError(f"{iso!r} is not a UTC time") from e
    if t.year < 2026 or t > datetime.now(timezone.utc) + timedelta(hours=1):
        raise RecordInputError(f"{iso!r} cannot be right: before the archive began, or in the future")
    return t


def _day(iso):
    d = _moment(iso)
    return f"{d.day} {d:%B %Y}"


def _size(n):
    for unit, div in (("GB", 10 ** 9), ("MB", 10 ** 6), ("KB", 10 ** 3)):
        if n >= div:
            return f"{n / div:,.1f} {unit}"
    return f"{n} bytes"


def _pct(x):
    return f"{100 * x:.1f}%"


def _linker(source_rel):
    """Turn a link written inside a repository file into one that works on the site."""
    base = posixpath.dirname(source_rel)

    def link(url):
        if url.startswith(("http://", "https://")):
            return url
        if ":" in url.split("/")[0]:
            return None                                   # javascript:, mailto:, data: are not links
        path, _, frag = url.partition("#")
        full = posixpath.normpath(posixpath.join(base, path)) if path else source_rel
        frag = f"#{frag}" if frag else ""
        return LINK_MAP[full] + frag if full in LINK_MAP else f"{REPO}/blob/main/{full}{frag}"
    return link


def _render_file(root, rel, shift=1):
    """Show a repository file as written, minus its title line (the page has its own)."""
    text = re.sub(r"\A# .*\n", "", _read(root, rel))
    out = markdown.render(text, _linker(rel), shift)
    # "(C-003)" in a label points at the page; point it at the entry itself.
    return re.sub(r'href="corrections\.html">(C-\d{3})', r'href="corrections.html#\1">\1', out)


def shell(title, body, active, as_of):
    nav = "".join(f'<a href="{h}"{" aria-current=page" if h == active else ""}>{esc(t)}</a>' for h, t in NAV)
    return (f'<!doctype html>\n<html lang=en><head><meta charset=utf-8>'
            f'<meta name=viewport content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)} · {core.BRAND}</title><style>{CSS}</style></head><body>"
            f"<header class=site><span class=brand>{core.BRAND}</span><nav>{nav}</nav></header>"
            f"<main>{body}</main>"
            f'<footer>Archive read on {_day(as_of)}. Nothing here is live. All dates are UTC. '
            f'<a href="{REPO}">Code and records</a> · <a href="{REPO}/issues">Report a mistake</a>'
            f"</footer></body></html>\n")


# ------------------------------------------------------------------ pages
def home(d):
    first = min(r["stored_at"] for r in d["rows"] if r["stored_at"])
    n_fail = sum(not c["pass"] for c in d["cards"].values())
    if n_fail != len(d["cards"]):
        raise RecordInputError("the home page says every forecast failed; a scorecard disagrees")
    latest = d["entries"][0]
    b = [f"<h1>A record of public data, and of two forecasts that failed</h1>",
         f"<p class=lede>Since {_day(first)} The Exhaust has saved dated copies of some US government "
         f"data files, state layoff-notice pages and a few job boards. It also tested two methods for "
         f"getting early warning of trouble from those files. Neither passed.</p>",
         "<h2>What is here</h2>",
         f'<p><a href="archive.html"><strong>The archive.</strong></a> {d["meta"]["files"]:,} files, '
         f'{_size(d["meta"]["stored_bytes"])}. Nearly all have a recorded time, source and fingerprint, '
         f"so you can check that a copy has not been altered since it was saved.</p>",
         '<p><a href="nursing-homes.html"><strong>Nursing homes: failed.</strong></a> Could staffing '
         "warn of harm that inspectors would later find? Our method ranked homes worse than their past "
         "citations did.</p>",
         '<p><a href="vehicle-recalls.html"><strong>Vehicle recalls: failed.</strong></a> Could the '
         "pattern of driver complaints warn of a recall? Our method ranked worse than simply counting the "
         "complaints.</p>",
         f'<p><a href="corrections.html"><strong>Corrections.</strong></a> {len(d["entries"])} so far. '
         f"The latest: {markdown.inline(latest[2], lambda u: None)}.</p>",
         "<h2>What this is not</h2><ul>",
         "<li><strong>Not a layoff tracker.</strong> We publish no layoff counts.</li>",
         "<li><strong>Not live.</strong> Each page says when its facts were read.</li>",
         "<li><strong>Not the only copy of the federal files.</strong> The agencies publish them, and "
         "some keep older versions too.</li>",
         "<li><strong>Not complete.</strong> Some state pages were only partly saved. The "
         '<a href="archive.html">archive page</a> lists the gaps we know of.</li></ul>',
         "<h2>Why publish failures</h2>",
         "<p>We wrote down each method and its pass marks in this repository before scoring it. A test that can "
         "only be reported when it works tells you nothing. Both reports stay up, with "
         "what we got wrong in explaining them.</p>"]
    return shell("Home", "".join(b), "index.html", d["meta"]["read_at"])


def _entry(c, d):
    rows = [r for r in d["rows"] if r["collection"] == c["id"]]
    dated = sorted((r for r in rows if r["stored_at"]), key=lambda r: r["stored_at"])
    if not dated:
        raise RecordInputError(f"{c['id']} has no dated file in the index")
    aside = [r for r in d["rows"] if r["collection"] == f"quarantine/{c['id']}"]
    newest = dated[-1]
    distinct = len({r["sha256"] for r in dated})
    health = d["health"][c["health"]]
    b = [f'<section class=entry id="{esc(c["id"].replace("/", "-"))}"><h3>{esc(c["title"])}</h3>',
         f"<p>{esc(c['about'])}</p><dl>",
         f"<dt>Files held</dt><dd>{len(rows):,} ({_size(sum(r['stored_bytes'] for r in rows))})"
         + (f", {distinct:,} of them different" if distinct != len(rows) else "") + "</dd>",
         f"<dt>Saved between</dt><dd>{_day(dated[0]['stored_at'])} and {_day(newest['stored_at'])}</dd>",
         f"<dt>Last good check on record</dt><dd>{_day(health['last_success'])}</dd>",
         f"<dt>Last fetched from</dt><dd><code>{esc(newest['source_url'])}</code></dd>"]
    if aside:
        b.append(f"<dt>Set aside</dt><dd>{len(aside):,} {esc(c['set_aside'])}</dd>")
    if c["copy_terms"] == "allowed":
        b.append(f'<dt>Newest copy</dt><dd><a href="{esc(d["base"] + newest["key"])}">download</a>, '
                 f"SHA-256 <code>{newest['sha256']}</code></dd>")
    else:
        b.append("<dt>Copies</dt><dd>Not offered for download here. The source's terms do not allow "
                 "it, or we have not settled whether they do. The files are still in the public archive. The index gives each file's fingerprint and time.</dd>")
    b.append("</dl>")
    if c["gaps"]:
        b.append("<p><strong>Known gaps</strong></p><ul class=tight>"
                 + "".join(f"<li>{_correction_refs(esc(g))}</li>" for g in c["gaps"]) + "</ul>")
    return "".join(b) + "</section>"


def _correction_refs(text):
    return re.sub(r"\b(C-\d{3})\b", r'<a href="corrections.html#\1">\1</a>', text)


def archive(d):
    groups = []
    for c in d["collections"]:
        if c["group"] not in groups:
            groups.append(c["group"])
    b = ["<h1>What the archive holds</h1>",
         f"<p class=lede>Read from the archive's own listing on {_day(d['meta']['read_at'])}. "
         f"{d['meta']['files']:,} files, {_size(d['meta']['stored_bytes'])}.</p>",
         "<p>A new copy is normally saved only when the source's file changes. So a small number of "
         "files can mean the source rarely changed, or that we missed something. Where we know which, "
         "we say so. For state pages, a new copy often means the page around the notices changed, not "
         "the notices.</p>",
         "<h2>How to check a file</h2>",
         "<p>Take the <a href=\"index.csv\">index</a> (one line per file). For a file "
         f"offered here, its address is <code>{esc(d['base'])}</code> followed by the <code>key</code>. "
         "If the name ends in <code>.zst</code>, unpack it with the free tool <code>zstd</code>. Then "
         "work out its SHA-256 and compare it with the index. A match shows the file is the one we "
         "saved. It does not prove what the source showed anyone else that day.</p>",
         f"<p class=muted>The {d['meta']['without_manifest']:,} set-aside files have no "
         "full fingerprint in the index.</p>"]
    for g in groups:
        b.append(f"<h2>{esc(g)}</h2>")
        b += [_entry(c, d) for c in d["collections"] if c["group"] == g]
    return shell("Archive", "".join(b), "archive.html", d["meta"]["read_at"])


def _bar_rows(card, rival, event, extra=None):
    m, bars, det = card["metrics"], card["bars"], card["pass_detail"]
    lines = [
        ("Ranking score, compared with " + rival, f"at least {m['baseline_pr_auc'] + bars['auc_margin']:.4f}",
         f"{m['pr_auc']:.4f}", det["beats_baseline"],
         lambda x: (f"{x['metrics']['pr_auc']:.4f} (its own mark: "
                    f"{x['metrics']['baseline_pr_auc'] + bars['auc_margin']:.4f})", x["pass_detail"]["beats_baseline"])),
        (f"Flagged weeks followed by a {event} within {card['horizon_periods']} weeks", f"at least {_pct(bars['precision'])}",
         _pct(m["precision"]), det["precision_ok"],
         lambda x: (_pct(x["metrics"]["precision"]), x["pass_detail"]["precision_ok"])),
        (f"Share of {event}s that were flagged beforehand", f"at least {_pct(bars['recall'])}",
         _pct(m["event_recall"]), det["recall_ok"],
         lambda x: (_pct(x["metrics"]["event_recall"]), x["pass_detail"]["recall_ok"])),
        ("Typical warning time", f"at least {bars['median_lead_days']:.0f} days",
         f"{m['median_lead_days']:.0f} days", det["lead_ok"],
         lambda x: (f"{x['metrics']['median_lead_days']:.0f} days", x["pass_detail"]["lead_ok"]))]
    mark = lambda ok: f'<span class="pill {"pass" if ok else "fail"}">{"met" if ok else "missed"}</span>'
    head = "<tr><th>Measure</th><th>Pass mark</th><th>Result</th>" + \
           (f"<th>{esc(extra[0])}</th>" if extra else "") + "</tr>"
    out = [head]
    for name, need, got, ok, fn in lines:
        cell = ""
        if extra:
            v, o = fn(extra[1])
            cell = f"<td>{v} {mark(o)}</td>"
        out.append(f"<tr><td>{esc(name)}</td><td>{need}</td><td>{got} {mark(ok)}</td>{cell}</tr>")
    return '<div class="scroll"><table>' + "".join(out) + "</table></div>"


def _failure(d, index, title, lede, notes, rival, event, extra=None):
    card = d["cards"][index]
    missed = sum(not card["pass_detail"][k] for k in ("beats_baseline", "precision_ok", "recall_ok", "lead_ok"))
    reg = d["preregs"][index]
    b = [f"<h1>{esc(title)}</h1>", f"<p class=lede>{lede}</p>",
         f"<p>All four marks had to be met. {missed} were missed.</p>",
         _bar_rows(card, rival, event, extra)]
    b += [f"<p>{n}</p>" for n in notes]
    b.append(f'<p class=muted>Method and pass marks: <a href="{REPO}/blob/main/{esc(reg)}">written down '
             f'first</a>. Numbers: <a href="{REPO}/blob/main/{esc(card["_results_dir"])}/scorecard.json">'
             f"scorecard</a>.</p>")
    b.append("<h2>The original report</h2><p>Shown as written in July 2026, with dated notes where it "
             "was wrong. It is technical, and some of its explanations claim more than the test showed. "
             'Read the <a href="corrections.html">corrections</a> with it.</p>'.replace(
                 "July 2026", f"{datetime.strptime(card['generated'][:10], '%Y-%m-%d'):%B %Y}"))
    b.append(d["reports"][index])
    return shell(title, "".join(b), REPORTS[index], d["meta"]["read_at"])


def nursing_homes(d):
    c = d["cards"]["hospital-care"]
    m = c["metrics"]
    second = _need(c, "comparators.name_change_sensitivity", "nursing-home scorecard")
    return _failure(
        d, "hospital-care", "Nursing-home staffing did not give early warning of harm",
        "We tested whether nurse staffing levels and patterns could flag a home before inspectors cited it "
        "for actual harm, or immediate danger, to residents. At ranking homes by risk, our method did worse "
        "than the home's own record of past citations.",
        [f"The simple comparison, a home's own past rate of harm citations, scored "
         f"{m['baseline_pr_auc']:.4f}. Staffing scored {m['pr_auc']:.4f}. Higher is better.",
         f"The last column is a second run we had promised to publish and left out: it drops the weeks of "
         f"{_need(c, 'diagnostics.ccns_renamed', 'nursing-home scorecard'):,} homes that changed name. Its "
         f"third measure is above the mark, but citations at the dropped homes count as missed there, so the "
         f'two columns cannot be compared directly. See <a href="corrections.html#C-002">correction C-002</a>.',
         "Meeting the warning-time mark is not a sign of skill. Flagging every home every week meets it "
         "too.",
         "This says nothing about whether staffing matters to residents. It says this method did not "
         "forecast citations."],
        "past citations", "harm citation", ("Second run, without renamed homes", second))


def vehicle_recalls(d):
    c = d["cards"]["nhtsa-recalls"]
    m, u, g = c["metrics"], c["universe"], c["diagnostics"]
    if g["operating_point_is_degenerate"] is not True or m["cell_recall"] != 1:
        raise RecordInputError("the page says every scored week was flagged; the scorecard disagrees")
    full, base = _need(c, "diagnostics.full_grid_test_positives", "recall scorecard"), m["base_rate"]
    scored = round(base * u["test_cell_weeks"])
    unseen = (full - scored) / full
    no_trace = 1 - g["test_events_with_any_pre_window_activity"] / g["test_events_evaluated"]
    return _failure(
        d, "nhtsa-recalls", "Driver complaints did not give early warning of recalls",
        "We tested whether the pattern of complaints about a vehicle part could flag a recall before it "
        "was reported. At ranking parts by risk, our method did worse than simply counting the complaints.",
        [f"The simple comparison, the number of recent complaints, scored {m['baseline_pr_auc']:.4f}. Our "
         f"method scored {m['pr_auc']:.4f}. Higher is better, and both are low.",
         f"The alarm level was learned from earlier years. It came out so low that every week scored was flagged. That is why "
         f"{_pct(m['precision'])} of flagged weeks were followed by a recall: it is the rate for all scored "
         f"weeks. Its warning time means nothing for the same reason.",
         f"The score covers only weeks with a recent complaint. {_pct(unseen)} of the weeks that led up "
         f"to a recall had no recent complaint, so they were never scored. And for {_pct(no_trace)} of the recall "
         f"events tested, our matching found no week it could score in the {c['horizon_periods']} weeks up to the "
         f"recall report. "
         f'See <a href="corrections.html#C-005">correction C-005</a>.',
         "This says nothing about whether complaints help the agency's own investigators. It says this "
         "method did not forecast recalls."],
        "counting complaints", "recall")


def method(d):
    b = ["<h1>Method</h1>",
         "<p class=lede>How the archive is made, how the two tests were run, and how far to trust "
         "either.</p>",
         "<h2>The archive</h2>",
         "<p>A scheduled job fetches each source, works out the file's SHA-256 fingerprint and saves the "
         "file unchanged. If the fingerprint matches the last saved copy, nothing new is saved. Saved "
         "files are never edited or deleted. A file that does not match the expected layout is set aside "
         "and kept.</p>",
         "<p>The times and fingerprints are our own records. No outside party has certified them.</p>",
         "<h2>The two tests</h2>",
         "<p>For each test we recorded the question, the method and the pass marks in this "
         "repository before scoring it. We then scored it on a later period that was not used to fit it. "
         f"Anyone can read the history in the <a href=\"{REPO}/commits/main\">public log</a>. The dates "
         "in it are set by the author's computer, so they are good evidence of the order, not proof.</p>",
         "<p>Each test used one saved version of its data. Agencies revise their files, so a later "
         "version could give different numbers.</p>",
         "<h2>Who checked it</h2>",
         "<p>The code, the tests and the reviews were written mostly by AI tools working for one person. "
         "The first reviews came from the same working sessions as the tests. Later checks used separate "
         "AI sessions and found errors, which are in the "
         "<a href=\"corrections.html\">corrections</a>. No outside expert has reviewed this work.</p>",
         "<h2>What we do not publish</h2>",
         "<p>No forecasts about named companies, homes or people. No national totals. No count of layoffs: "
         "the state pages we hold differ too much in what they cover.</p>",
         "<h2>Run it yourself</h2>",
         f'<p>The <a href="{REPO}">repository</a> has the code for both tests. The data they used is listed, '
         "with fingerprints, in each scorecard.</p>"]
    return shell("Method", "".join(b), "method.html", d["meta"]["read_at"])


def corrections(d):
    return shell("Corrections", "<h1>Corrections</h1>" + d["corrections_html"], "corrections.html",
                 d["meta"]["read_at"])


def status(d):
    rows = ["<tr><th>Collection</th><th>Last good check on record</th><th>State</th></tr>"]
    paused = 0
    for c in d["collections"]:
        h = d["health"][c["health"]]
        stopped = bool(h.get("paused") or h.get("held"))
        # A board or quarter can be paused inside a collector that is otherwise running.
        part = c["id"].split("/", 1)[1].replace("/", ":") if c["id"].startswith("ats-boards/") else ""
        stopped = stopped or part in map(lambda x: str(x).replace("/", ":"), h.get("paused_boards") or [])
        paused += stopped
        rows.append(f"<tr><td>{esc(c['title'])}</td><td>{_day(h['last_success'])}</td>"
                    f"<td>{'stopped' if stopped else 'running when last recorded'}</td></tr>")
    b = ["<h1>Status</h1>",
         f"<p class=lede>{paused:,} of {len(d['collections']):,} collections {'is' if paused == 1 else 'are'} "
         "stopped.</p>",
         "<p>These dates come from the collectors' own records at the moment this page was built. The page "
         "does not update itself. If the dates look old to you, either the collectors or this page has "
         "stopped.</p>",
         "<p>A check that finds nothing new is not always recorded, so a source may have been checked more "
         "recently than its date here.</p>",
         '<div class="scroll"><table>' + "".join(rows) + "</table></div>"]
    return shell("Status", "".join(b), "status.html", d["meta"]["read_at"])


# ------------------------------------------------------------------ build
def load(root):
    check_pins(root)
    rows, meta, index_text = load_index(root)
    doc = load_collections(root, rows)
    cards = {c["index"]: c for c in core._scorecards(root)}
    if set(cards) != set(REPORTS):
        raise RecordInputError(f"expected scorecards for {sorted(REPORTS)}, found {sorted(cards)}")
    check_verdicts(cards)
    corr_text, entries = load_corrections(root)
    return {"rows": rows, "meta": meta, "index_text": index_text, "collections": doc["collections"],
            "base": _need(doc, "public_base", "collections.json"), "cards": cards,
            "preregs": {p["index"]: p["path"] for p in core._preregs(root)},
            "health": load_health(root, doc["collections"]), "entries": entries,
            "corrections_html": _render_file(root, "CORRECTIONS.md", shift=0),
            "reports": {i: _render_file(root, f"retrocast/{i}/REPORT.md", shift=1) for i in REPORTS}}


def render_all(root):
    """-> {file name: text}. Raises RefusedBuild on any damaged input or any private detail."""
    from sitegen import privacy
    try:
        d = load(root)
        pages = {"index.html": home(d), "archive.html": archive(d), "nursing-homes.html": nursing_homes(d),
                 "vehicle-recalls.html": vehicle_recalls(d), "method.html": method(d),
                 "corrections.html": corrections(d), "status.html": status(d),
                 "index.csv": d["index_text"]}
    except core.RefusedBuild:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise RecordInputError(f"an input has an unexpected shape ({type(e).__name__}: {e})") from e
    for name, text in pages.items():
        found = privacy.scan(text if name.endswith(".csv") else privacy.visible(text))
        if found:
            raise RecordInputError(f"{name} contains what looks like a personal detail: {found[:3]}")
    return pages


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--approve"]:
        raise SystemExit("usage: python -m sitegen.record --approve   (after reading the changed files)")
    with open(PINS, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(fingerprints("."), fh, indent=2)
        fh.write("\n")
    print(f"approved: {', '.join(PINNED)}")
