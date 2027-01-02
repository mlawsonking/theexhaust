"""Layoff-notice study. Offline, on made-up pages only.  python -m studies.warn_changes.test_study"""
import io
import json
import pathlib
import subprocess
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone

from studies.warn_changes import count as C
from studies.warn_changes import read as rd
from studies.warn_changes import run as R

T0 = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)


# ------------------------------------------------------------------ made-up copies
def md(rows, junk=""):
    head = "".join(f"<th>{h}</th>" for h in ("Notice Date", "NAICS<br>Code", "Company", "Location", "Local Area",
                                             "Total<br>Employees", "Effective<br>Date", "Type"))
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<html><p>{junk}</p><table><tr>{head}</tr>{body}</table><p>Footer, 9 words.</p></html>".encode()


def m(name, n=40, eff="12/01/2026", kind="Layoff", notice="08/15/2026", place="1 Main St"):
    return [notice, "1234", name, place, "Statewide", str(n), eff, kind]


FILL = [m(f"Filler {i} Works", 10 + i, notice=f"08/{i + 1:02d}/2026", place=f"{i} Side Rd") for i in range(12)]


def xlsx(sheets):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        z.writestr("xl/workbook.xml", f"<workbook {ns}><sheets>" + "".join(
            f'<sheet name="{n}" sheetId="{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
        for i, rows in enumerate(sheets.values(), 1):
            x = "".join("<row>" + "".join(
                f'<c r="{chr(65 + k)}{j}" t="inlineStr"><is><t>{v}</t></is></c>' for k, v in enumerate(r)) + "</row>"
                for j, r in enumerate(rows, 1))
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet {ns}><sheetData>{x}</sheetData></worksheet>")
    return b.getvalue()


def wi(rows, extra=""):
    head = "".join(f"<th>{h}</th>" for h in ("Company", "City", "Affected Workers (Change)", "Notice Received",
                                             "Original Notice Type / Update Type", "Layoff Begin Date",
                                             "NAICS Description", "County", "Workforce Development Area"))
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>{extra}".encode()


def w(name, n="50 (0)", got="8/20/2026", code="CL", day="11/1/2026"):
    return [name, "Madison", n, got, code, day, "Mills", "Dane", "South Central"]


def pa(entries):
    """entries: {(year, month): [(title, [lines])]}"""
    def item(title, inner, tag="h3"):
        return (f'<div class="cmp-accordion__item" data-cmp-data-layer="{{&#34;t&#34;:&#34;&lt;p># AFFECTED: 9&#34;}}">'
                f'<{tag}><button><span class="cmp-accordion__title">{title}</span></button></{tag}><div>{inner}</div></div>')
    out = ""
    for year in sorted({y for y, _ in entries}, reverse=True):
        months = "".join(item(mon, "".join(item(t, "<p>" + "<br />".join(ls) + "</p>") for t, ls in es), "h2")
                         for (y, mon), es in entries.items() if y == year)
        out += f"<div><h2>{year}</h2>{months}</div>"
    return f"<html><body><script>var x='# AFFECTED: 3';</script>{out}</body></html>".encode()


def p(title, n="30", eff="11/1/26", first="5 Oak St, Erie, PA 16501", kind="Layoff"):
    return (title, [first, "COUNTY: Erie", f"# AFFECTED: {n}", f"EFFECTIVE DATE: {eff}", f"CLOSURE OR LAYOFF: {kind}"])


def study(pages, state="MD", days=None, last=60, windows=()):
    """Pages a week apart unless `days` says otherwise; checks run daily to day `last`."""
    days = days or [7 * i for i in range(len(pages))]
    copies = []
    for i, (d, raw) in enumerate(zip(days, pages)):
        try:
            rows = rd.read(state, raw)
        except rd.Unreadable:
            rows = None
        copies.append(C.Copy(f"copy{i}", f"hash{i}", T0 + timedelta(days=d), rows))
    return C.Study(state, copies, [T0 + timedelta(days=x, hours=1) for x in range(last + 1)], windows)


def about(s, name):
    """Facts for the one notice whose employer starts with `name`."""
    hit = [f for n, f in s.out.items() if s.tracks[n].seen[0][1].company.startswith(name)]
    assert len(hit) == 1, (name, len(hit))
    return hit[0]


def heads(s):
    return Counter(f["headline"] for f in s.out.values() if f["headline"])


# ------------------------------------------------------------------ reading
def test_values_ignore_style_and_keep_every_date():
    assert rd.dates("09/01/2026") == rd.dates("9/1/26") == rd.dates("2026-09-01") == rd.dates("Sept. 1, 2026")
    assert rd.dates("September 1st, 2026") == ("2026-09-01",)
    assert rd.dates("46112", serial=True) == rd.dates("46112.0", serial=True) == ("2026-03-31",)
    assert rd.dates("46112") == ("46112",)
    assert rd.dates("9/1/26 - 10/1/26") == rd.dates("9/1/26, 10/1/26") == ("2026-09-01", "2026-10-01")
    assert rd.dates("9/1/26, 10/1/26") != rd.dates("9/1/26, 10/2/26")
    assert rd.dates("9/1/26 (5 jobs)") != rd.dates("9/1/26 (6 jobs)")
    assert rd.dates("13/45/2026") == ("13 45 2026",)
    assert rd.count("1,234") == rd.count("1234.0") == (1234,) and rd.count("77 (+77)") == (77, 77)
    for s in ("", " - ", "TBD", "Unknown", "N/A"):
        assert rd.dates(s) is None and rd.count(s) is None and rd.kind(s) is None
    assert rd.kind("Layoff -  Permanent") == rd.kind("layoff permanent")


def test_marks_are_taken_off_names_and_kept():
    for s, want in {"*RESCINDED* Acme Inc": ("Acme Inc", {("rescinded", "")}),
                    "Acme (UPDATED 3/1/26)": ("Acme", {("updated", "")}),
                    "UPDATE 2 - Acme": ("Acme", {("updated", "2")}), "Acme - Amended": ("Acme", {("updated", "")}),
                    "Acme RESCINDED": ("Acme", {("rescinded", "")}), "Acme*": ("Acme", set()),
                    "Correctional Health - West": ("Correctional Health - West", set()),
                    "Updated Kitchens LLC": ("Updated Kitchens LLC", set())}.items():
        assert rd.take_marks(s) == (want[0], frozenset(want[1])), s
    assert rd.employer_key("ACME, Inc.") == rd.employer_key("Acme L.L.C.") == "acme"


def test_each_state_is_read():
    ca = xlsx({"Index": [["x"]], "Detailed WARN Report ": [["WARN Report"], [
        "County/Parish", "Notice Date", "Processed Date", "Effective Date", "Company", "Layoff/ Closure",
        "No. Of Employees", "Address", "Related Industry"],
        ["Kern", "46112", "46113", "46200", "Acme", "Layoff Permanent", "12", "1 A St", "Retail"],
        ["", "", "", "", "Total", "", "12", "", ""]]})
    [r] = rd.read("CA", ca)
    assert r.when == "2026-03-31" and dict(r.details)["employees"] == (12,)
    nj = xlsx({f"{y} WARN Notices": [["Company", "City", "Month Posted", "Effective Date", "Workforce Affected"],
                                     ["Acme", "Newark", "May", "46112", "7"], ["* a footnote"], ["", "", "", "", ""]]
               for y in (2025, 2026)})
    assert sorted(r.when for r in rd.read("NJ", nj)) == ["2025-05", "2026-05"]
    [r] = rd.read("MD", md([m("<mark>*RESCINDED*</mark> Acme", "4(Remote)")]))
    assert r.company == "Acme" and r.is_rescinded and dict(r.details)["employees"] == (4,)
    short = "<table><tr><th>Company</th><th>Reason for Update</th></tr><tr><td>Acme</td><td>AW</td></tr></table>"
    a, b = rd.read("WI", wi([w("Acme<br>* A note."), w("UPDATE 1 - Acme", "60 (+10)", "9/1/2026", "RN")], short))
    assert a.company == "Acme" and dict(a.details)["affected"] == (50,) and not a.is_rescinded
    assert b.update_no == "1" and b.is_rescinded and dict(b.details)["affected"] == (60,)
    two = ["1 A St", "COUNTY: Erie", "# AFFECTED: 5", "EFFECTIVE DATE: 1/1/26", "CLOSURE OR LAYOFF: Closing",
           "2 B St", "COUNTY: York", "# AFFECTED: 6", "EFFECTIVE DATE: 1/2/26", "CLOSURE OR LAYOFF: Closing"]
    rows = rd.read("PA", pa({(2026, "June"): [p("Acme"), ("Two Sites", two)], (2025, "June"): [
        ("Older", ["**UPDATED**"] + p("")[1])]}))
    assert [(r.company, r.when) for r in rows] == [("Acme", "2026-06"), ("Two Sites", "2026-06"),
                                                   ("Two Sites", "2026-06"), ("Older", "2025-06")]
    assert rows[1].identity != rows[2].identity and rows[3].is_update
    assert dict(rows[3].identity)["address"] == dict(rows[0].identity)["address"]


def test_broken_pages_are_unreadable_not_empty():
    for st in rd.READERS:
        for raw in (b"", b"<html>Request blocked</html>", b"PK\x03\x04junk"):
            try:
                rd.read(st, raw)
            except rd.Unreadable:
                continue
            raise AssertionError((st, raw))


def test_entry_test_catches_a_reader_that_loses_rows():
    pages = {"MD": md(FILL), "WI": wi([w("Acme"), w("Bolt")]), "PA": pa({(2026, "June"): [p("Acme"), p("Bolt")]})}
    for st, raw in pages.items():
        assert rd.entry_test(st, [raw])[0][0], (st, rd.entry_test(st, [raw]))
    keep = rd.READERS["MD"]
    rd.READERS["MD"] = lambda raw: keep(raw)[1:]
    try:
        assert not rd.entry_test("MD", [pages["MD"]])[0][0]
    finally:
        rd.READERS["MD"] = keep
    assert not rd.entry_test("MD", [md(FILL + [m("")])])[0][0]               # a notice with no employer


# ------------------------------------------------------------------ what counts
def test_amended_and_the_things_that_are_not():
    for field_, kw in {"employees": {"n": 41}, "date": {"eff": "12/02/2026"}, "type": {"kind": "Closure"},
                       "notice date": {"notice": "08/16/2026"}, "second date": {"eff": "12/01/2026 12/15/2026"}}.items():
        s = study([md(FILL + [m("Acme")]), md(FILL + [m("Acme", **kw)])])
        assert about(s, "Acme")["headline"] == "amended" and heads(s) == {"amended": 1}, field_
    for field_, row in {"case": m("ACME"), "space": m("Acme  "), "date style": m("Acme", eff="12/1/26"),
                        "punctuation": m("Acme", kind="Layoff.")}.items():
        s = study([md(FILL + [m("Acme")]), md(FILL + [row])])
        assert not heads(s) and not s.cases, field_
    s = study([md(FILL + [m("Acme")]), md(FILL + [m("Acme Holdings")])])
    assert not heads(s) and "text correction" in about(s, "Acme")["events"]
    s = study([md(FILL + [m("Acme", eff="TBD")]), md(FILL + [m("Acme")])])
    assert not heads(s) and "completion" in about(s, "Acme")["events"]
    s = study([md(FILL + [m("Acme")]), md(FILL + [m("Acme", eff="")])])
    assert not heads(s) and "blanked" in about(s, "Acme")["events"]


def test_a_change_must_last_three_days():
    a, b = md(FILL + [m("Acme")]), md(FILL + [m("Acme", 41)])
    assert about(study([a, b], days=[0, 10], last=12), "Acme")["events"] == {"too recent"}
    assert about(study([a, b], days=[0, 10], last=13), "Acme")["headline"] == "amended"
    s = study([a, b, md(FILL + [m("Acme")], "new footer")])
    assert not heads(s) and "reversal" in about(s, "Acme")["events"]
    s = study([a, b, md(FILL + [m("Acme", 42)])], days=[0, 10, 20], last=21)
    assert not heads(s), "the last value stood for a day"


def test_rescinded():
    gone = md(FILL + [m("<mark>*RESCINDED*</mark> Acme", 41)])
    s = study([md(FILL + [m("Acme")]), gone])
    assert about(s, "Acme")["headline"] == "rescinded", "it outranks the amended head count"
    assert not heads(study([gone, gone])), "already marked when first seen"
    assert not heads(study([md(FILL + [m("Acme")]), gone], days=[0, 10], last=11))


def test_removed_and_every_reason_it_is_not():
    with_, without = md(FILL + [m("Acme")]), md(FILL)
    assert about(study([with_, without]), "Acme")["headline"] == "removed"
    assert about(study([with_, without], last=20), "Acme")["events"] == {"unresolved"}
    s = study([with_, without, with_, without])
    assert "vanish and return" in about(s, "Acme")["events"] and not heads(s)
    s = study([with_, without, md(FILL + [m("Acme", 55)])])
    assert about(s, "Acme")["headline"] == "amended" and "vanish and return" in about(s, "Acme")["events"]
    s = study([with_, without, md(FILL + [m("Acme", place="9 Other Rd", n=9, notice="08/20/2026")])])
    assert not heads(s), "a later row for the same employer may replace it"
    old = md([m("Oldest", notice="07/01/2026")] + FILL)
    assert about(study([old, without]), "Oldest")["events"] == {"roll-off"}
    year = md([m("Acme", notice="12/30/2025")] + FILL + [m("Ancient", notice="01/02/2024")])
    assert about(study([year, md(FILL + [m("Ancient", notice="01/02/2024")])]), "Acme")["events"] == {"roll-off"}
    s = study([md(FILL + [m(f"Extra {i}", 70 + i) for i in range(5)]), without])
    assert not heads(s) and sum("bulk drop" in f["events"] for f in s.out.values()) == 5
    s = study([md(FILL + [m("Acme"), m("Acme")]), with_])
    assert not heads(s) and sum("dropped duplicate" in f["events"] for f in s.out.values()) == 1


def test_unclear_groups_are_never_counted():
    a = md(FILL + [m("Acme", 10), m("Acme", 20)])
    s = study([a, md(FILL + [m("Acme", 11), m("Acme", 21)]), md(FILL + [m("Acme", 11)])])
    assert not heads(s) and sum("unclear" in f["events"] for f in s.out.values()) == 2


def test_partial_and_stale_copies_are_dropped_but_still_count_as_sightings():
    a, b, c = md(FILL + [m("Acme")]), md(FILL), md(FILL[:-1] + [m("Filler 11 Works", 99, notice="08/12/2026", place="11 Side Rd")])
    s = study([a, md(FILL[:3]), a])
    assert [x.why for x in s.all] == ["", "partial", ""] and not heads(s)
    s = study([a, md(FILL[:3]), md(FILL[:2]), a])
    assert [x.why for x in s.all] == ["", "partial", "partial", ""]
    s = study([a, b, a, c])                       # the old page served again, then the list moves on
    assert [x.why for x in s.all] == ["", "", "stale", ""]
    assert about(s, "Acme")["headline"] is None and "vanish and return" in about(s, "Acme")["events"]
    s = study([a, b, a])                          # it stays: a real return
    assert [x.why for x in s.all] == ["", "", ""] and "vanish and return" in about(s, "Acme")["events"]
    s = study([a, b"<html>blocked</html>", a])
    assert s.all[1].why == "unreadable" and not s.cases


def test_list_wide_edits_and_our_own_changes_are_not_counted():
    moved = [r[:6] + ["12/09/2026"] + r[7:] for r in FILL]
    s = study([md(FILL), md(moved)])
    assert not heads(s) and s.listwide[0]["changed"] == 12 and "list-wide" in about(s, "Filler 3 ")["events"]
    s = study([md(FILL), md(moved), md([moved[0][:5] + ["500"] + moved[0][6:]] + moved[1:])])
    assert heads(s) == {"amended": 1}, "a real change after the list-wide one still counts"
    window = [(T0 + timedelta(days=3), T0 + timedelta(days=4))]
    for after in (md(FILL + [m("Acme", 41)]), md(FILL)):
        s = study([md(FILL + [m("Acme")]), after], windows=window)
        assert not heads(s) and "fetch change" in about(s, "Acme")["events"]


def test_wisconsin_update_rows_belong_to_their_notice():
    base = [w(f"Mill {i}", got=f"8/{i + 1}/2026") for i in range(8)] + [w("Acme")]
    up = w("UPDATE 1 - Acme", "60 (+10)", "9/5/2026", "AW")
    s = study([wi(base), wi(base + [up])], "WI")
    t = s.totals()
    assert heads(s) == {"amended": 1} and t["all"]["notices"] == 9 and t["update_rows"] == 1
    assert heads(study([wi(base), wi(base + [w("UPDATE 1 - Acme", "0", "9/5/2026", "RN")])], "WI")) == {"rescinded": 1}
    assert not heads(study([wi(base + [up]), wi(base + [up])], "WI")), "already updated when first seen"
    assert not heads(study([wi(base[:-1]), wi(base + [up])], "WI")), "both arrived together"
    assert not heads(study([wi(base), wi(base + [up]), wi(base)], "WI")), "the update was taken back"
    two = base + [w("Acme", got="8/25/2026")]
    assert not heads(study([wi(two), wi(two + [up])], "WI")), "it could belong to either notice"


def test_new_jersey_and_pennsylvania_sections():
    def nj(rows, years=(2025, 2026)):
        return xlsx({f"{y} WARN Notices": [["Company", "City", "Month Posted", "Effective Date", "Workforce Affected"]]
                     + [[f"Plant {i}", "Newark", "May", "46112", str(i + 5)] for i in range(6)] + rows.get(y, [])
                     for y in years})
    acme = ["Acme", "Trenton", "June", "46200", "9"]
    assert about(study([nj({2026: [acme]}), nj({})], "NJ"), "Acme")["headline"] == "removed"
    s = study([nj({2025: [acme]}), nj({}, (2026,))], "NJ")
    assert not heads(s), "a whole year sheet went"
    full = {(2026, "June"): [p("Acme")] + [p(f"Plant {i}", first=f"{i} Elm") for i in range(4)],
            (2026, "May"): [p(f"Shop {i}", first=f"{i} Ash") for i in range(8)]}
    gone = {**full, (2026, "June"): full[(2026, "June")][1:]}
    assert about(study([pa(full), pa(gone)], "PA"), "Acme")["headline"] == "removed"
    less = {k: v for k, v in full.items() if k[1] == "June"}
    assert not heads(study([pa(full), pa(less)], "PA"))
    new = {**full, (2026, "June"): full[(2026, "June")] + [p("Acme - UPDATED", "44")]}
    assert heads(study([pa(full), pa(new)], "PA")) == {"amended": 1}


# ------------------------------------------------------------------ checking, and the stop rule
def test_evidence_is_looked_up_in_the_bytes():
    a, b, none = md(FILL + [m("Acme")]), md(FILL + [m("Acme", 41)]), md(FILL)
    [c] = study([a, b]).cases
    assert c["counted"] and C.evidence(c, a, b) and not C.evidence(c, b, b) and not C.evidence(c, a, a)
    [c] = study([a, none]).cases
    assert c["event"] == "missing" and C.evidence(c, a, none) and not C.evidence(c, b, none)
    assert not C.evidence(c, a, md(FILL, "Acme is mentioned here")), "the page still names the employer"
    site2 = m("Acme", place="7 High St", notice="08/18/2026")
    both, other = md(FILL + [m("Acme"), site2]), md(FILL + [site2])
    [c] = study([both, other]).cases
    assert c["counted"] and c["others_paired"] and C.evidence(c, both, other)
    for st, raw in {"MD": a, "WI": wi([w("Acme"), w("UPDATE 1 - Bolt & Sons")]),
                    "PA": pa({(2026, "June"): [p("Acme"), p("Bolt", n="77")]}),
                    "NJ": xlsx({"2026 WARN Notices": [NJ_HEAD, ["Acme &amp; Co", "Newark", "May", "46112", "7"]]})}.items():
        rows = rd.raw_rows(st, raw)
        for x in rd.read(st, raw):
            assert rd.row_in(st, x.cells, rows), (st, x.text)
            wrong = tuple((f, v + "1" if f in ("employees", "affected", "workforce affected") else v) for f, v in x.cells)
            assert not rd.row_in(st, wrong, rows), (st, wrong)
    acme, bolt = rd.read("PA", pa({(2026, "June"): [p("Acme"), p("Bolt", n="77")]}))
    mixed = (("company", "Acme"),) + tuple(x for x in bolt.cells if x[0] != "company")
    assert not rd.row_in("PA", mixed, rd.raw_rows("PA", pa({(2026, "June"): [p("Acme"), p("Bolt", n="77")]})))
    assert "3" not in rd.raw_text("PA", pa({(2026, "June"): [("Acme", ["x"])]}))


# ------------------------------------------------------------------ found by an independent check, 2027-01-01
CA_HEAD = ["County/Parish", "Notice Date", "Processed Date", "Effective Date", "Company", "Layoff/ Closure",
           "No. Of Employees", "Address", "Related Industry"]
NJ_HEAD = ["Company", "City", "Month Posted", "Effective Date", "Workforce Affected"]


def ca(rows, head=CA_HEAD):
    full = [["Kern", str(46100 + i), "46113", "46200", f"Plant {i}", "Layoff Permanent", str(i + 5), f"{i} Elm St", "Retail"]
            for i in range(8)] + rows
    return xlsx({"Detailed WARN Report ": [["WARN Report"], head] + full})


ACME = ["Kern", "46112", "46113", "46200", "Acme", "Layoff Permanent", "12", "1 A St", "Retail"]


def test_a_row_that_lost_its_cells_is_not_a_removal():
    bare = [ACME[0], "TBD"] + ACME[2:]
    for st, a, b in (("CA", ca([ACME]), ca([bare])),
                     ("NJ", xlsx({"2026 WARN Notices": [NJ_HEAD, ["Acme", "Newark", "May", "46112", "7"]] + [
                         [f"P{i}", "Newark", "May", "46112", "5"] for i in range(8)]}),
                      xlsx({"2026 WARN Notices": [NJ_HEAD, ["Acme", "", "", "", ""]] + [
                          [f"P{i}", "Newark", "May", "46112", "5"] for i in range(8)]})),
                     ("PA", pa({(2026, "June"): [p("Acme")] + [p(f"Plant {i}", first=f"{i} Elm") for i in range(8)]}),
                      pa({(2026, "June"): [("Acme", [])] + [p(f"Plant {i}", first=f"{i} Elm") for i in range(8)]}))):
        assert "removed" not in heads(study([a, b], st)), st


def test_words_in_a_name_are_not_a_rescission():
    for name in ("Acme (Withdrawal from California)", "Acme (Cancellation of Amazon contract)", "Withdrawn Brewing Co"):
        assert not rd.take_marks(name)[1], name
        assert "rescinded" not in heads(study([md(FILL + [m("Acme")]), md(FILL + [m(name)])])), name


def test_every_way_a_state_might_write_rescinded():
    for row in (m("Acme<br>* Rescinded 9/9/26"), m("Acme - Rescinded 9/9/26"), m("Acme (Rescinded 9/9/26)"),
                m("Acme", kind="Rescinded"), m("Acme", n="Rescinded"), m("Acme", kind="Rescinded on 9/9/2026")):
        assert heads(study([md(FILL + [m("Acme")]), md(FILL + [row])])) == {"rescinded": 1}, row
    full = [p(f"Plant {i}", first=f"{i} Elm") for i in range(5)]
    t, ls = p("Acme")
    s = study([pa({(2026, "June"): full + [(t, ls)]}), pa({(2026, "June"): full + [(t, ls + ["*RESCINDED*"])]})], "PA")
    assert heads(s) == {"rescinded": 1}


def test_an_update_row_must_match_the_place_and_add_something():
    base = [w(f"Mill {i}", got=f"8/{i + 1}/2026") for i in range(8)]
    far = w("UPDATE 1 - Acme", "60", "9/5/2026", "AW")
    far[1] = "Wausau"
    assert not heads(study([wi(base + [w("Acme")]), wi(base + [w("Acme"), far])], "WI"))
    gone = base + [w("Acme", code="RN")]
    s = study([wi(gone), wi(gone + [w("UPDATE 1 - Acme", "50", "9/5/2026", "RN")])], "WI")
    assert not heads(s), "it was already rescinded when first seen"
    assert rd.employer_key("US Foods, Inc.") != rd.employer_key("Foods Co")


def test_date_style_order_and_repeats_are_not_changes():
    same = ["12/1/26-12/15/26", "12/1-12/15/26", "12/15/2026, 12/1/2026", "12/1/26, 12/15/26, 12/1/26"]
    assert len({rd.dates(x) for x in same}) == 1, [rd.dates(x) for x in same]
    assert rd.dates("12/20-1/5/27") == ("2026-12-20", "2027-01-05")


def test_unclear_losses_count_toward_a_bulk_drop():
    pair_ = [m("Acme", 10 + i) for i in range(4)]
    s = study([md(FILL + pair_ + [m(f"Extra {i}", 70 + i) for i in range(4)]), md(FILL + [m("Acme", 99)])])
    assert s.bulk and not heads(s)


def test_a_rescission_gained_across_our_own_change_is_not_counted():
    a, gone = md(FILL + [m("Acme")]), md(FILL + [m("*RESCINDED* Acme")])
    s = study([a, md(FILL), gone], windows=[(T0 + timedelta(days=3), T0 + timedelta(days=4))])
    assert not heads(s) and "fetch change" in about(s, "Acme")["events"]


def test_columns_that_come_and_go():
    a = ca([ACME])
    more = ACME[:6] + ["13"] + ACME[7:]
    head = CA_HEAD[:4] + ["New Column"] + CA_HEAD[4:]
    wide = xlsx({"Detailed WARN Report ": [["WARN Report"], head] + [r[:4] + ["x"] + r[4:] for r in [
        ["Kern", str(46100 + i), "46113", "46200", f"Plant {i}", "Layoff Permanent", str(i + 5), f"{i} Elm St", "Retail"]
        for i in range(8)] + [more]]})
    s = study([a, wide], "CA")
    assert heads(s) == {"amended": 1} and all(C.evidence(c, a, wide) for c in s.cases)
    cut = lambda rows: [r[:5] + r[6:] for r in rows]
    narrow = xlsx({"Detailed WARN Report ": [["WARN Report"]] + cut([CA_HEAD] + [
        ["Kern", str(46100 + i), "46113", "46200", f"Plant {i}", "Layoff Permanent", str(i + 5), f"{i} Elm St", "Retail"]
        for i in range(8)] + [ACME])})
    s = study([a, narrow, a], "CA")
    assert not s.cases and s.totals()["copies_missing_a_column"] == 1


def test_odd_histories_do_not_crash():
    for pages in ([], [b""], [b"", b""], [md(FILL)], [md(FILL)] * 4):
        s = study(pages)
        assert not heads(s) and s.totals()["copies"] == len(pages)
    assert C.Study("MD", [], [], ()).totals()["used"] == 0


def test_a_vanish_and_return_is_shown_to_the_reviewer():
    a = md(FILL + [m("Acme")])
    [c] = study([a, md(FILL), a]).cases
    assert c["event"] == "missing" and not c["counted"]


# ------------------------------------------------------------------ second round of the same check
def test_second_round_too_high():
    plain_ = md(FILL + [m("Acme, Inc.")])
    for name in ("Acme, Inc. *Withdrawal from California*", "Acme, Inc.<br>*Cancellation of the Amazon contract*"):
        assert "rescinded" not in heads(study([plain_, md(FILL + [m(name)])])), name
    for old, new in (("Acme, Inc. (Fresno)", "Acme (Fresno)"), ("Acme Inc. dba Bolt", "Acme LLC dba Bolt")):
        assert not heads(study([md(FILL + [m(old)]), md(FILL + [m(new, 77)])])), old
    assert rd.dates("9/1/26 - 9/15/26") == rd.dates("9/1/26 - 9/15") and rd.dates("12/20/26-1/5")[1] == "2027-01-05"
    full = [p("Acme")] + [p(f"Plant {i}", first=f"{i} Elm") for i in range(8)]
    for label, want in (("UPDATED", "amended"), ("RESCINDED", "rescinded")):
        extra = (f"Acme - {label}", p("", n="44")[1][1:])            # no address
        pages = [pa({(2026, "June"): full}), pa({(2026, "June"): full + [extra]})]
        assert heads(study(pages, "PA")) == {want: 1}
        assert "removed" not in heads(study(pages + [pages[0]], "PA"))
    lone = ("Nova - UPDATED", p("", n="44")[1])
    s = study([pa({(2026, "June"): x}) for x in (full, full + [lone], full)], "PA")
    assert not heads(s), "a labelled entry nobody can place"


def test_second_round_too_low():
    a = md(FILL + [m("Acme")])
    for name in ("Acme - Rescinded September 9, 2026", "Acme (Rescinded September 9, 2026)", "Acme RESCINDED 9/9/26",
                 "Acme<br>* Rescinded September 9, 2026", "Acme<br>* This notice has been rescinded"):
        assert heads(study([a, md(FILL + [m(name)])])) == {"rescinded": 1}, name
    s = study([a, md(FILL + [m("Acme<br>* Call the county office.")])])
    assert not heads(s) and len(s.cases) == 1 and "note changed" in about(s, "Acme")["events"]
    rows = [ACME, ACME[:6] + ["99"] + ACME[7:]]                      # same identity, different head count
    whole = ca(rows)
    body = [["Kern", str(46100 + i), "46113", "46200", f"Plant {i}", "Layoff Permanent", str(i + 5), f"{i} Elm St",
             "Retail"] for i in range(8)] + rows
    narrow = xlsx({"Detailed WARN Report ": [["WARN Report"]] + [r[:5] + r[6:] for r in [CA_HEAD] + body]})
    s = study([whole, narrow, ca([ACME, ACME[:6] + ["98"] + ACME[7:]])], "CA")
    assert heads(s) == {"amended": 1}, "a missing type column must not muddle the two notices"
    raw = pa({(2026, "June"): [p("Acme"), p("Bolt")]}).replace(b"<p>", b"<!-- # AFFECTED: 5 --><p>")
    assert rd.entry_test("PA", [raw])[0][0]


def test_third_round():
    newer = m("*RESCINDED* Acme", 77, eff="01/15/2027", notice="09/02/2026")
    assert not heads(study([md(FILL + [m("Acme")]), md(FILL + [m("Acme"), newer])])), "a different, later notice"
    base = [w(f"Mill {i}", got=f"8/{i + 1}/2026") for i in range(8)] + [w("Acme")]
    for day in ("1/5/2027", "11/1/2026"):                            # the second shares the layoff date
        assert not heads(study([wi(base), wi(base + [w("Acme", "9", "9/5/2026", "RN", day)])], "WI")), day
    for date_, n in (("09/02/2026", {}), ("08/15/2026", {"rescinded": 1})):
        row = m("*RESCINDED* Acme", 77, notice=date_)
        assert heads(study([md(FILL + [m("Acme")]), md(FILL + [m("Acme"), row])])) == n, date_
    fill = [[f"P{i}", "Newark", "May", "46112", "5"] for i in range(8)]
    nj = lambda *rows: xlsx({"2026 WARN Notices": [NJ_HEAD] + fill + list(rows)})
    acme = ["Acme", "Trenton", "May", "46200", "9"]
    for label in ("Updated", "Rescinded"):
        other = [f"Acme ({label})", "Camden", "June", "46200", "4"]
        assert not heads(study([nj(acme), nj(acme, other)], "NJ")), label
    assert heads(study([nj(acme), nj(acme, ["Acme (Updated)", "Trenton", "June", "46230", "4"])], "NJ")) == {"amended": 1}
    two = [ACME[:6] + [n] + ACME[7:] for n in ("10", "20")]
    plants = [["Kern", str(46100 + i), "46113", "46200", f"Plant {i}", "Layoff Permanent", str(i + 5), f"{i} Elm St",
               "Retail"] for i in range(8)]
    bare = xlsx({"Detailed WARN Report ": [["WARN Report"]] + [r[:6] + r[7:] for r in [CA_HEAD] + plants + two]})
    s = study([ca(two), bare, ca(two[::-1])], "CA")
    assert not heads(s) and sum("unclear" in f["events"] for f in s.out.values()) == 2
    full = [p("Acme")] + [p(f"Plant {i}", first=f"{i} Elm") for i in range(8)]
    prose = ("Acme - RESCINDED", ["The company has withdrawn this notice."])
    assert heads(study([pa({(2026, "June"): full}), pa({(2026, "June"): full + [prose]})], "PA")) == {"rescinded": 1}
    assert heads(study([md(FILL + [m("Acme")]), md(FILL + [m("Acme<br>Rescinded 9/9/26")])])) == {"rescinded": 1}


def test_case_ids_follow_the_written_recipe():
    import hashlib
    [c] = study([md(FILL + [m("Acme")]), md(FILL)]).cases
    want = f"MD|hash0|hash1|{c['older_text']}|".encode()
    assert c["id"] == hashlib.sha256(want).hexdigest()


def _world(real, noise):
    cases = [{"id": f"{i:03d}", "notice": f"MD-{i}", "counted": i < real, "evidence": True} for i in range(real + noise)]
    notices = [{"notice": f"MD-{i}", "state": "MD", "headline": "amended", "from_start": i % 2 == 0} for i in range(real)]
    return cases, notices, {c["id"]: "real edit" if c["counted"] else "noise" for c in cases}


def test_the_stop_rule():
    cases, notices, labels = _world(30, 40)
    sample = R.draw(labels)
    assert len(sample) == 50 and sum(labels[i] == "real edit" for i in sample) == 30
    good = {i: labels[i] for i in sample}
    v = R.verdict(cases, notices, labels, good)
    assert (v["verified"], v["agreed"], v["needed"], v["stopped"]) == (30, 50, 48, False)
    noise = [i for i in sample if labels[i] == "noise"]
    assert not R.verdict(cases, notices, labels, {**good, **{i: "unclear" for i in noise[:2]}})["stopped"]
    assert R.verdict(cases, notices, labels, {**good, **{i: "unclear" for i in noise[:3]}})["stopped"]
    one = next(i for i in sample if labels[i] == "real edit")
    v = R.verdict(cases, notices, labels, {**good, one: "noise"})
    assert v["verified"] == 29 and v["stopped"], "a case the audit rejects leaves the total"
    cases[0]["evidence"] = False
    assert R.verdict(cases, notices, labels, good)["verified"] == 29
    cases, notices, labels = _world(20, 5)
    v = R.verdict(cases, notices, labels, {i: labels[i] for i in R.draw(labels)})
    assert v["audited"] == 25 and v["needed"] == 24 and v["stopped"]
    assert len(R.draw(_world(45, 10)[2])) == 50 and len(R.draw(_world(5, 70)[2])) == 50
    assert R.verdict([], [], {}, {})["stopped"]


def test_the_reviewer_is_not_shown_the_codes_answer():
    s = study([md(FILL + [m("Acme")]), md(FILL)])
    for c in s.cases:
        c.update(excerpt_older=[], excerpt_newer=[])
    [b] = R.blind(s.cases)
    assert set(b) == {"id", "state", "older_text", "newer_text", "excerpt_older", "excerpt_newer"}


def test_totals_name_nobody():
    s = study([md(FILL + [m("Acme")]), md(FILL + [m("Acme", 41)])])
    text = json.dumps(s.totals())
    assert "Acme" not in text and "Filler" not in text and "Side Rd" not in text
    assert s.totals()["in_first_copy"]["amended"] == 1 and s.totals()["appeared_later"] == {}


def test_it_will_not_count_before_the_rules_are_public():
    def show(*a, rules=True, same=True, dirty=b""):
        if a[0] == "show":
            if not rules:
                raise subprocess.CalledProcessError(128, a)
            return (R.REPO / a[1].split(":", 1)[1]).read_bytes() + (b"" if same else b"x")
        return dirty if a[0] == "status" else b"abc\n"
    with tempfile.TemporaryDirectory() as d:
        assert R.guard(d, show) == "abc"
        for bad in ({"rules": False}, {"same": False}, {"dirty": b" M studies/x"}):
            try:
                R.guard(d, lambda *a: show(*a, **bad))
            except SystemExit:
                continue
            raise AssertionError(bad)
    try:
        R.guard(pathlib.Path(R.REPO) / "results", show)
    except SystemExit:
        return
    raise AssertionError("results inside the repository")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok:", name)
    print("ALL WARN-CHANGES TESTS PASS")
