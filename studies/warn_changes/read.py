"""One reader for every stored copy of a state's layoff-notice list (RULES.md, section 5).

It is separate from artifacts/extract.py, which keeps only the first date in a cell. The low-level
xlsx and table parsing is shared. Every function here works on the bytes of ONE copy.
"""
import html
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser

from artifacts.extract import read_html_tables, read_xlsx_sheets


class Unreadable(ValueError):
    """The copy does not open, or its expected headings or notice blocks are missing."""


# ------------------------------------------------------------------ plain forms
_DASH = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")
_QUOTE = {ord("\u2018"): "'", ord("\u2019"): "'", ord("\u201c"): '"', ord("\u201d"): '"'}
_HIDDEN = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")
BLANK = {"", "-", "--", "n/a", "na", "tbd", "unknown", "none", "not provided", "not available",
         "to be determined", "undetermined"}
MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
_MON = "(" + "|".join(f"{m[:3]}(?:{m[3:]})?" if len(m) > 3 else m for m in MONTHS) + r"|sept)\.?"
_DATE = re.compile(rf"(?P<iso>\b\d{{4}}-\d{{1,2}}-\d{{1,2}}\b)"
                   rf"|(?P<us>\b\d{{1,2}}[/-]\d{{1,2}}[/-](?:\d{{4}}|\d{{2}})\b)"
                   rf"|(?P<word>\b{_MON}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b)", re.I)


def plain(s) -> str:
    """Unicode normalised, hidden characters gone, whitespace collapsed, case ignored."""
    s = unicodedata.normalize("NFKC", str(s or "")).translate(_DASH).translate(_QUOTE)
    return " ".join(_HIDDEN.sub("", s).split()).casefold()


def words(s) -> str:
    """plain(), with punctuation ignored as well. Used for detail fields and for reporting."""
    return " ".join(re.sub(r"[^\w#]+", " ", plain(s)).split())


def is_blank(s) -> bool:
    return plain(s) in BLANK


def _ymd(y, m, d):
    y = int(y)
    try:
        return date(y + 2000 if y < 100 else y, int(m), int(d)).isoformat()
    except ValueError:
        return None


def _one_date(m):
    if m["iso"]:
        return _ymd(*m["iso"].split("-"))
    if m["us"]:
        mo, d, y = re.split(r"[/-]", m["us"])
        return _ymd(y, mo, d)
    mon, d, y = re.match(r"([a-z]+)\.?\s+(\d+)\D*\s+(\d{4})", m["word"].lower()).groups()
    return _ymd(y, next(i for n, i in MONTHS.items() if n.startswith(mon[:3])), d)


def dates(s, serial=False):
    """A date cell as a value: every date in it, in order. Text that holds digits we could not read as a
    date is kept beside them, so a change there is never silently lost."""
    if is_blank(s):
        return None
    t = plain(s)
    if serial and re.fullmatch(r"\d{5}(\.0+)?", t):
        return ((date(1899, 12, 30) + timedelta(days=int(t[:5]))).isoformat(),)
    found, rest = [], []
    last = 0
    for m in _DATE.finditer(t):
        d = _one_date(m)
        if d:
            found.append(d)
            rest.append(t[last:m.start()])
            last = m.end()
    rest = words(" ".join(rest + [t[last:]]))
    if not found:
        return (words(t),)
    return tuple(found) + ((("text", rest),) if re.search(r"\d", rest) else ())


def count(s):
    """A head count as a value: the whole numbers in the cell, or its words when it has none."""
    if is_blank(s):
        return None
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", plain(s))
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if not nums:
        return (words(t),)
    return tuple(int(float(n)) if float(n).is_integer() else float(n) for n in nums)


def kind(s):
    return None if is_blank(s) else (words(s),)


# ------------------------------------------------------------------ marks a state adds
RESCIND = r"(?:rescind(?:ed|ing)?|rescission|cancel+ed|cancellation|withdrawn|withdrawal)"
UPDATE = r"(?:updated?|amend(?:ed|ment)|revis(?:ed|ion)|correct(?:ed|ion)|supplement(?:al)?)"
_MARK = f"(?:{RESCIND}|{UPDATE})"
_MARKS = [re.compile(p, re.I) for p in (
    rf"[*(\[]+\s*(?:notice\s+)?({_MARK}\b[^*)\]]*)[*)\]]+",              # *RESCINDED*  (UPDATED 3/1/26)
    rf"^\s*({_MARK}\s*#?\s*\d*)\s*[-:]\s*",                              # UPDATE 1 - Name
    rf"\s*[-:]\s*({_MARK}\s*#?\s*\d*)\s*$",                              # Name - UPDATED
)]
_CAPS_TAIL = re.compile(r"\s(RESCINDED|CANCELL?ED|WITHDRAWN|UPDATED?|AMENDED|REVISED)\s*(\d*)\s*$")


def take_marks(s):
    """-> (text without the state's marks, marks). A mark is ('rescinded'|'updated', number or '')."""
    s = str(s or "").translate(_DASH)
    marks = set()

    def note(m):
        t = m.group(1)
        n = re.match(rf"{_MARK}\s*#?\s*(\d+)\b(?!\s*[/-])", t, re.I)
        marks.add(("rescinded" if re.match(RESCIND, t, re.I) else "updated", n.group(1) if n else ""))
        return " "
    for rx in _MARKS:
        s = rx.sub(note, s)
    s = _CAPS_TAIL.sub(note, s)
    s = re.sub(r"[*\u2020\u2021]+", " ", s)
    return " ".join(s.split()), frozenset(marks)


_LEGAL = re.compile(r"\b(incorporated|inc|llc|l l c|llp|l l p|lp|l p|ltd|limited|corporation|corp|company|co|"
                    r"plc|pllc|na|n a|usa|us)\b")


def employer_key(name) -> str:
    """The same name once case, punctuation and legal endings are taken off (section 6.3)."""
    w = words(name)
    return " ".join(_LEGAL.sub(" ", w).split()) or w


# ------------------------------------------------------------------ one notice
@dataclass(frozen=True)
class Row:
    state: str
    company: str                      # as shown, marks taken off
    identity: tuple                   # ((field, value), ...)
    details: tuple                    # ((field, value), ...)
    cells: tuple                      # ((field, raw text), ...) for every field read
    marks: frozenset = frozenset()
    update_no: str = ""               # Wisconsin "UPDATE n" rows
    section: str = ""                 # sheet, year, or year and month heading
    when: str = ""                    # sortable notice date or month, '' if none

    @property
    def same(self):
        return (self.identity, self.details, self.marks, self.update_no)

    @property
    def key(self):
        return (self.identity, self.update_no)

    @property
    def text(self):
        return " | ".join(" ".join(v.split()) for _, v in self.cells)

    def cell(self, name):
        return dict(self.cells).get(name, "")

    @property
    def is_update(self):
        return any(m == "updated" for m, _ in self.marks)

    @property
    def is_rescinded(self):
        return any(m == "rescinded" for m, _ in self.marks)


def _row(state, company, ident, detail, cells, section="", when="", update_no="", extra=frozenset()):
    """`ident` and `detail` hold (field, raw, reader). The company is always the first identity field."""
    lines = [x for x in str(company).split("\n") if x.strip()]
    notes = [x for x in lines[1:] if x.lstrip().startswith("*") and not take_marks(x)[1]]
    name, marks = take_marks("\n".join(x for x in lines if x not in notes))
    marks |= extra
    out = [("company", plain(name))]
    for f, raw, rd in ident:
        if rd is plain:
            raw, m = take_marks(raw)
            marks |= m
        out.append((f, rd(raw)))
    for f, raw, rd in detail:
        marks |= take_marks(raw)[1]
    return Row(state, name, tuple(out), tuple((f, rd(raw)) for f, raw, rd in detail), tuple(cells),
               marks, update_no, section, when)


def _day(v):
    return v[0] if v and isinstance(v[0], str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v[0]) else ""


def _columns(header, wanted):
    """Find each wanted column by its heading. `wanted` maps a field to a regular expression."""
    heads = [words(h) for h in header]
    out = {}
    for f, rx in wanted.items():
        hit = [i for i, h in enumerate(heads) if re.fullmatch(rx, h)]
        if len(hit) != 1:
            raise Unreadable(f"column {f!r}: {len(hit)} headings match in {heads}")
        out[f] = hit[0]
    return out


def _get(r, i):
    return r[i] if i < len(r) else ""


def _header_at(rows, rx, within=6):
    for i, r in enumerate(rows[:within]):
        if any(re.fullmatch(rx, words(c)) for c in r):
            return i
    raise Unreadable("no heading row")


# ------------------------------------------------------------------ states
def _serial(s):
    return dates(s, serial=True)


def read_ca(raw):
    sheets = [rows for name, rows in read_xlsx_sheets(raw) if plain(name) == "detailed warn report"]
    if len(sheets) != 1:
        raise Unreadable("no single sheet named Detailed WARN Report")
    rows = sheets[0]
    h = _header_at(rows, "company")
    c = _columns(rows[h], {"county": "county parish|county", "notice date": "notice date",
                           "processed date": "processed date|received date", "effective date": "effective date",
                           "company": "company", "type": "layoff closure", "employees": "no of employees",
                           "address": "address", "industry": "related industry"})
    out = []
    for r in rows[h + 1:]:
        g = {f: _get(r, i) for f, i in c.items()}
        if not g["company"].strip() or is_blank(g["notice date"]):
            continue                                   # totals and footers
        nd = _serial(g["notice date"])
        out.append(_row("CA", g["company"], [("address", g["address"], plain), ("notice date", g["notice date"], _serial)],
                        [("effective date", g["effective date"], _serial), ("type", g["type"], kind),
                         ("employees", g["employees"], count)], g.items(), when=_day(nd), section=_day(nd)[:4]))
    return out


def read_nj(raw):
    out, seen = [], 0
    for name, rows in read_xlsx_sheets(raw):
        m = re.match(r"(\d{4}) warn notices", plain(name))
        if not m:
            continue
        seen += 1
        h = _header_at(rows, "company")
        c = _columns(rows[h], {"company": "company", "city": "city", "month posted": "month posted",
                               "effective date": "effective date", "workforce affected": "workforce affected"})
        for r in rows[h + 1:]:
            g = {f: _get(r, i) for f, i in c.items()}
            mon = MONTHS.get(plain(g["month posted"]))
            if not g["company"].strip() or not any(g[f].strip() for f in c if f != "company"):
                continue                               # blank rows and footnotes
            cells = [("year sheet", m[1])] + list(g.items())
            out.append(_row("NJ", g["company"], [("year sheet", m[1], str), ("city", g["city"], plain),
                                                 ("month posted", g["month posted"], words)],
                            [("effective date", g["effective date"], _serial),
                             ("workforce affected", g["workforce affected"], count)], cells,
                            section=m[1], when=f"{m[1]}-{mon:02d}" if mon else ""))
    if not seen:
        raise Unreadable("no year sheets")
    return out


def read_md(raw):
    want = {"notice date": "notice date", "naics": "naics code", "company": "company", "location": "location",
            "local area": "local area", "employees": "total employees", "effective date": "effective date",
            "type": "type"}
    found = []
    for t in read_html_tables(raw):
        try:
            found.append((_columns(t[0], want), t[1:]))
        except (Unreadable, IndexError):
            continue
    if not found:
        raise Unreadable("no notice table")
    out = []
    for c, rows in found:
        for r in rows:
            g = {f: _get(r, i) for f, i in c.items()}
            if not any(v.strip() for v in g.values()) or words(g["company"]) == "company":
                continue
            nd = dates(g["notice date"])
            out.append(_row("MD", g["company"], [("location", g["location"], plain), ("notice date", g["notice date"], dates)],
                            [("effective date", g["effective date"], dates), ("employees", g["employees"], count),
                             ("type", g["type"], kind)], g.items(), when=_day(nd), section=_day(nd)[:4]))
    return out


def read_wi(raw):
    want = {"company": "company", "city": "city", "affected": r"affected workers( change)?",
            "received": "notice received", "type": "original notice type update type|notice type",
            "layoff date": "layoff begin date", "naics": r"naics( description)?", "county": "county",
            "area": "workforce development area"}
    found = []
    for t in read_html_tables(raw):
        try:
            found.append((_columns(t[0], want), t[1:]))
        except (Unreadable, IndexError):
            continue                                   # the short "Reason for Update" tables
    if not found:
        raise Unreadable("no notice table")

    def affected(s):                                   # "196 (0)": the bracket is the change, not a count
        return count(re.sub(r"\(\s*[+-]?[\d,]*\s*\)", "", s))
    out = []
    for c, rows in found:
        for r in rows:
            g = {f: _get(r, i) for f, i in c.items()}
            if not any(v.strip() for v in g.values()):
                continue
            m = re.match(r"\s*update\s*#?\s*(\d+)\s*[-:\u2013\u2014]", g["company"], re.I)
            codes = set(re.split(r"[^A-Z]+", g["type"].upper()))
            rec = dates(g["received"])
            out.append(_row("WI", g["company"], [("city", g["city"], plain), ("received", g["received"], dates)],
                            [("layoff date", g["layoff date"], dates), ("affected", g["affected"], affected),
                             ("type", g["type"], kind)], g.items(), when=_day(rec), section=_day(rec)[:4],
                            update_no=m[1] if m else "",
                            extra=frozenset({("rescinded", "")}) if "RN" in codes else frozenset()))
    return out


class _Accordion(HTMLParser):
    """Pennsylvania: accordion items inside year and month headings. Only visible text is read."""

    def __init__(self):
        super().__init__()
        self.depth, self.stack, self.items = 0, [], []
        self.title = self.head = None
        self.year = ""

    def handle_starttag(self, tag, attrs):
        cls = (dict(attrs).get("class") or "").split()
        if tag == "div":
            self.depth += 1
            if "cmp-accordion__item" in cls:
                item = {"depth": self.depth, "title": "", "text": [], "kids": 0, "year": self.year,
                        "path": [" ".join(x["title"].split()) for x in self.stack]}
                if self.stack:
                    self.stack[-1]["kids"] += 1
                self.stack.append(item)
                self.items.append(item)
        elif tag == "span" and "cmp-accordion__title" in cls and self.stack:
            self.title = self.stack[-1]
        elif re.fullmatch("h[1-6]", tag):
            self.head = []
        elif tag in ("br", "p", "li") and self.stack:
            self.stack[-1]["text"].append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "div":
            if self.stack and self.stack[-1]["depth"] == self.depth:
                self.stack.pop()
            self.depth -= 1
        elif tag == "span":
            self.title = None
        elif re.fullmatch("h[1-6]", tag) and self.head is not None:
            m = re.fullmatch(r"(20\d\d)(\s+warn notices)?", plain("".join(self.head)))
            if m:
                self.year = m[1]
            self.head = None

    def handle_data(self, d):
        if self.head is not None:
            self.head.append(d)
        if self.title is not None:
            self.title["title"] += d
        elif self.stack:
            self.stack[-1]["text"].append(re.sub(r"\s+", " ", d))


_PA_LABEL = re.compile(r"^(count(?:y|ies)|#\s*affected|affected|effective dates?|closure or layoff)\s*:\s*(.*)$", re.I)
_PA_FIELD = {"c": "county", "#": "affected", "a": "affected", "e": "effective date"}


def _pa_blocks(lines):
    """One entry can list several sites. Each new '# AFFECTED' label, with the lines before it, is one."""
    block, field_, blocks = {"address": []}, None, []
    for ln in lines:
        m = _PA_LABEL.match(ln)
        if m:
            label = m[1].lower()
            f = "type" if label.startswith("closure") else _PA_FIELD[label[0]]
            if f in block:                             # the same label again: a new site began
                blocks.append(block)
                block = {"address": []}
            block[f] = m[2]
            field_ = f
        elif field_ == "type":                         # text after the last label: the next site's address
            blocks.append(block)
            block, field_ = {"address": [ln]}, None
        elif field_:
            block[field_] += " " + ln
        else:
            block["address"].append(ln)
    blocks.append(block)
    if len(blocks) > 1 and "affected" not in blocks[-1]:   # a closing note, not a site
        tail = blocks.pop()
        blocks[-1]["note"] = " ".join(tail["address"])
    return blocks


def read_pa(raw):
    p = _Accordion()
    p.feed(raw.decode("utf-8", errors="replace"))
    out = []
    for it in p.items:
        if it["kids"]:
            continue
        lines = [" ".join(_HIDDEN.sub("", x).split()) for x in "".join(it["text"]).split("\n")]
        lines = [x for x in lines if x]
        if not lines:
            continue
        month = next((MONTHS[plain(x)] for x in reversed(it["path"]) if plain(x) in MONTHS), 0)
        year = next((x for x in it["path"] if re.fullmatch(r"20\d\d", x)), it["year"])
        section = f"{year}-{month:02d}" if year and month else ""
        for b in _pa_blocks(lines):
            marks = set()
            address = []
            for ln in b["address"]:
                clean, m = take_marks(ln)
                marks |= m
                if clean and not (m and not re.search(r"\d", clean)):
                    address.append(clean)
            cells = [("heading", section), ("company", " ".join(it["title"].split())), ("address", " ".join(b["address"])),
                     ("county", b.get("county", "")), ("affected", b.get("affected", "")),
                     ("effective date", b.get("effective date", "")), ("type", b.get("type", "")), ("note", b.get("note", ""))]
            out.append(_row("PA", it["title"], [("address", " ".join(address), plain), ("heading", section, str)],
                            [("effective date", b.get("effective date", ""), dates), ("affected", b.get("affected", ""), count),
                             ("type", b.get("type", ""), kind)], cells, section=section, when=section,
                            extra=frozenset(marks)))
    if not out:
        raise Unreadable("no notice blocks")
    return out


MADE_UP = ("heading", "year sheet")               # read from the page around a row, not from the row
READERS = {"CA": read_ca, "NJ": read_nj, "MD": read_md, "WI": read_wi, "PA": read_pa}
DATE_FIELD = {"CA": "notice date", "MD": "notice date", "WI": "received"}    # counted by rule 6.1


def read(state, raw):
    try:
        return READERS[state](raw)
    except Unreadable:
        raise
    except Exception as e:                             # a broken file is a dropped copy, never a crash
        raise Unreadable(f"{type(e).__name__}: {e}") from e


# ------------------------------------------------------------------ the raw text, by a different route
def raw_text(state, raw) -> str:
    """Everything a person could see in the copy, by regular expression rather than by the reader."""
    if state in ("CA", "NJ"):
        zf = zipfile.ZipFile(io.BytesIO(raw))
        part = lambda n: zf.read(n).decode("utf-8", "replace")
        text = lambda x: html.unescape("".join(re.findall(r"<t(?:\s[^>]*)?>([^<]*)</t>", x)))
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            shared = [text(x) for x in re.findall(r"<si\b[^>]*>(.*?)</si>", part("xl/sharedStrings.xml"), re.S)]
        out = []
        for n in sorted(x for x in zf.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", x)):
            for attrs, body in re.findall(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", part(n), re.S):
                v = re.search(r"<v[^>]*>([^<]*)</v>", body)
                if 't="s"' in attrs and v:
                    out.append(shared[int(v[1])])
                else:
                    out.append(html.unescape(v[1]) if v else text(body))
        return " ".join(out)
    t = raw.decode("utf-8", "replace")
    t = re.sub(r"<!--.*?-->", " ", t, flags=re.S)
    t = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", " ", t)      # quoted attributes may hold '>'
    return html.unescape(t)


def squeeze(s) -> str:
    """For looking a value up in raw_text: letters, digits and signs only, no spacing."""
    return re.sub(r"[\s*]+", "", plain(s))


def row_in_text(state, row_cells, squeezed) -> bool:
    """Does this whole row stand in the copy's text, its cells side by side and in order? In
    Pennsylvania a label such as EFFECTIVE DATE: sits between cells, so a short gap is allowed there,
    and the employer is the entry's title, which may be followed by other sites."""
    cells = [squeeze(v) for f, v in row_cells if f not in MADE_UP and squeeze(v)]
    if not cells:
        return False
    if state != "PA":
        return "".join(cells) in squeezed
    rest = [squeeze(v) for f, v in row_cells if f not in MADE_UP + ("company", "note") and squeeze(v)]
    return cells[0] in squeezed and bool(rest) and bool(
        re.search(r"[^\d]{0,24}".join(re.escape(c) for c in rest) + (r"(?!\d)" if rest[-1][-1].isdigit() else ""), squeezed))


def second_count(state, raw) -> int:
    """How many notices the copy holds, counted from its source text by a different method."""
    t = raw.decode("utf-8", "replace")
    t = re.sub(r"<!--.*?-->", " ", t, flags=re.S)
    if state == "PA":
        # One per entry title that is not a year or month, plus one for each further site it lists.
        t = re.sub(r'data-cmp-data-layer="[^"]*"', " ", t)
        n = 0
        for part in t.split('class="cmp-accordion__title"')[1:]:
            title, _, body = part.partition("</button>")
            title = plain(html.unescape(re.sub(r"<[^>]*>", "", title.partition(">")[2])))
            body = html.unescape(re.sub(r"<[^>]*>", " ", re.split(r'<div[^>]*class="cmp-accordion__item"', body)[0]))
            if title in MONTHS or re.fullmatch(r"20\d\d", title) or not _HIDDEN.sub("", body).strip():
                continue
            n += max(1, len(re.findall(r"(?<![\w(*])#?\s*AFFECTED\s*:", body)))
        return n
    rows = re.split(r"<tr\b", t, flags=re.I)[1:]
    n = 0
    for r in rows:
        cells = [" ".join(html.unescape(re.sub(r"<[^>]*>", " ", c)).split())
                 for c in re.split(r"<td\b[^>]*>", r, flags=re.I)[1:]]
        if state == "MD":
            n += len(cells) >= 8 and bool(re.match(r"\d{1,2}/\d{1,2}/\d{2,4}", cells[0]))
        else:
            n += len(cells) >= 9 and not cells[0].lower().startswith("company")
    return n


def entry_test(state, copies):
    """Section 3: each copy on its own. -> list of (passed, facts)."""
    out = []
    for raw in copies:
        try:
            rows = read(state, raw)
        except Unreadable as e:
            out.append((False, {"error": str(e)}))
            continue
        two = sum(sum(not is_blank(v) for f, v in r.cells if f not in ("company", "heading")) >= 2 for r in rows)
        facts = {"notices": len(rows), "second_count": second_count(state, raw),
                 "no_employer": sum(not plain(r.company) for r in rows), "two_or_more_fields": two}
        ok = (rows and facts["notices"] == facts["second_count"] and not facts["no_employer"]
              and two * 100 >= 95 * len(rows))
        out.append((bool(ok), facts))
    return out
