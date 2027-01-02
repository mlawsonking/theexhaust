"""Follow each notice from copy to copy and say what happened to it (RULES.md, sections 4 to 7).

READING.md lists how each point the rules leave open is settled here. Nothing in this file fetches
anything or knows which copies are real.
"""
import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from studies.warn_changes import read as rd

LASTING = timedelta(days=3)
WATCH = timedelta(days=14)
COUNTED = ("removed", "rescinded", "amended")


@dataclass
class Copy:
    key: str
    sha256: str
    at: datetime
    rows: list = None                 # None: would not open
    why: str = ""                     # why it was dropped, '' if usable

    @property
    def sighting(self):               # dropped under 4.3 or 4.4: still shows that a notice existed
        return self.why in ("partial", "stale")


def content(rows):
    return Counter(r.same for r in rows)


def choose(copies):
    """Section 4. Marks each copy as usable or says why not. `copies` are in time order."""
    opened = []
    for c in copies:
        if c.why:
            continue
        if c.rows is None:
            c.why = "unreadable"
        else:
            opened.append(c)
    kept = []
    for i, c in enumerate(opened):
        if not kept:
            kept.append(c)
            continue
        half = len(kept[-1].rows)
        after = next((d for d in opened[i + 1:] if 2 * len(d.rows) >= half), None)
        if 2 * len(c.rows) < half and after is not None and 2 * len(c.rows) < len(after.rows):
            c.why = "partial"
            continue
        kept.append(c)
    final = []                        # [(copy, content)]
    all_ = [content(c.rows) for c in kept]
    for i, c in enumerate(kept):
        twin = next((j for j in range(len(final) - 1, -1, -1) if final[j][1] == all_[i]), None)
        if twin is not None and twin < len(final) - 1 and any(x != all_[i] for x in all_[i + 1:]):
            c.why = "stale"
        else:
            final.append((c, all_[i]))
    return [c for c, _ in final]


# ------------------------------------------------------------------ section 5: pairing
def _shared(rows):
    """Section 7: a column one copy lacks is left out. -> a function giving the details all rows have."""
    gone = {f for r in rows for f, v in r.details if v == rd.ABSENT}
    return lambda r: tuple((f, v) for f, v in r.details if f not in gone)


def _near(a, b, details):
    if a.update_no != b.update_no or details(a) != details(b) or a.marks != b.marks:
        return False
    if not any(v is not None for _, v in details(a)):
        return False                  # two rows with no details at all prove nothing
    return sum(x != y for x, y in zip(a.identity, b.identity)) == 1


def pair(old, new):
    """-> (pairs [(i, j, how)], unclear [(is, js)], left_old, left_new, twins). Indexes into the two lists.
    `twins` are left-over old rows whose identical double did pair: dropped duplicates."""
    pairs, unclear = [], []
    details = _shared(old + new)
    same = lambda r: (r.identity, details(r), r.marks, r.update_no)
    muddled = set()                   # rows that only the missing column could tell apart
    for side in (old, new):
        full = defaultdict(set)
        for r in side:
            full[same(r)].add(r.details)
        muddled |= {k for k, v in full.items() if len(v) > 1}
    for k in muddled:
        a, b = [i for i, r in enumerate(old) if same(r) == k], [j for j, r in enumerate(new) if same(r) == k]
        if a and b:
            unclear.append((a, b))
    held_o = {i for a, _ in unclear for i in a}
    held_n = {j for _, b in unclear for j in b}
    by = defaultdict(list)
    for j, r in enumerate(new):
        if j not in held_n:
            by[same(r)].append(j)
    left_old, matched = [], set()
    for i, r in enumerate(old):
        if i in held_o:
            continue
        if by[same(r)]:
            pairs.append((i, by[same(r)].pop(0), "identical"))
            matched.add(same(r))
        else:
            left_old.append(i)
    left_new = sorted(j for js in by.values() for j in js)
    groups = defaultdict(lambda: ([], []))
    for i in left_old:
        groups[old[i].key][0].append(i)
    for j in left_new:
        groups[new[j].key][1].append(j)
    for a, b in groups.values():
        if a and b:
            if len(a) == len(b) == 1:
                pairs.append((a[0], b[0], "identity"))
            else:
                unclear.append((a, b))
    used_o = {i for i, _, _ in pairs} | {i for a, _ in unclear for i in a}
    used_n = {j for _, j, _ in pairs} | {j for _, b in unclear for j in b}
    left_old = [i for i in left_old if i not in used_o]
    left_new = [j for j in left_new if j not in used_n]
    twins = {i for i in left_old if same(old[i]) in matched}
    a_to, b_to = defaultdict(list), defaultdict(list)
    for i in left_old:
        if i in twins:
            continue
        for j in left_new:
            if _near(old[i], new[j], details):
                a_to[i].append(j)
                b_to[j].append(i)
    for i, js in a_to.items():
        if len(js) == 1 and len(b_to[js[0]]) == 1:
            pairs.append((i, js[0], "near"))
    used_o = {i for i, _, h in pairs if h == "near"}
    used_n = {j for _, j, h in pairs if h == "near"}
    return (pairs, unclear, [i for i in left_old if i not in used_o],
            [j for j in left_new if j not in used_n], twins)


# ------------------------------------------------------------------ following notices
@dataclass
class Track:
    born: int
    seen: list = field(default_factory=list)      # [(usable copy index, Row)]
    flags: set = field(default_factory=set)
    away: list = field(default_factory=list)      # [(first copy without it, last row)] before a return
    lost: int = None                              # index of the first usable copy without it
    update_of: object = None

    @property
    def row(self):
        return self.seen[-1][1]

    @property
    def is_update(self):
        return bool(self.seen[0][1].update_no) or self.update_of is not None


def _values(row, state):
    v = dict(row.details)
    if state in rd.DATE_FIELD:
        v[rd.DATE_FIELD[state]] = dict(row.identity)[rd.DATE_FIELD[state]]
    return v


def _raw(row, f):
    return row.cell(f)


def case_id(state, older, newer, old_text, new_text):
    return hashlib.sha256(f"{state}|{older}|{newer}|{old_text}|{new_text}".encode("utf-8")).hexdigest()


class Study:
    def __init__(self, state, copies, checks, fetch_windows=()):
        """`checks`: times of successful checks. `fetch_windows`: (from, to) spans in which our own
        fetching code was changing; no change is counted across a step that overlaps one."""
        self.state, self.all = state, copies
        self.use = choose(copies)
        self.checks = sorted(set(checks) | {c.at for c in copies if not c.why or c.sighting})
        self.tracks, self.cases, self.listwide, self.bulk = [], [], [], set()
        self.out = {}                              # track index -> facts
        self.fetch_step = {i for i in range(1, len(self.use))
                           if any(self.use[i - 1].at < b and self.use[i].at > a for a, b in fetch_windows)}
        if self.use:
            self._follow()
            self._judge()

    # -- time
    def shown_until(self, i):
        """The last successful check that still saw usable copy i."""
        c = self.use[i]
        k = self.all.index(c)
        end = self.all[k + 1].at if k + 1 < len(self.all) else None
        return max([t for t in self.checks if t >= c.at and (end is None or t < end)] or [c.at])

    # -- pass 1: link rows
    def _follow(self):
        live = [Track(0, [(0, r)]) for r in self.use[0].rows]
        self.tracks = list(live)
        gone = []
        for i in range(1, len(self.use)):
            self._sightings(i, gone)
            live, gone = self._step(i, live, gone)
        self._sightings(len(self.use), gone)

    def _sightings(self, i, gone):
        """Copies dropped as partial or stale between usable copies i-1 and i."""
        a = self.all.index(self.use[i - 1])
        b = self.all.index(self.use[i]) if i < len(self.use) else len(self.all)
        for c in self.all[a + 1:b]:
            if not c.sighting or not gone:
                continue
            _, _, _, spare, _ = pair([r for r in self.use[i - 1].rows], c.rows)
            waiting = [t for t in gone if "duplicate" not in t.flags]
            pairs, unclear, *_ = pair([t.row for t in waiting], [c.rows[j] for j in spare])
            for k in [p[0] for p in pairs] + [k for a_, _ in unclear for k in a_]:
                waiting[k].flags.add("returned")

    def _step(self, i, live, gone):
        new = self.use[i].rows
        pairs, unclear, lost, fresh, twins = pair([t.row for t in live], new)
        nxt, changed, n_pairs, group_lost = [], Counter(), 0, 0
        for a, b, how in pairs:
            t, r = live[a], new[b]
            n_pairs += 1
            before, after = _values(t.row, self.state), _values(r, self.state)
            for f in before:
                changed[f] += before[f] != after[f] and rd.ABSENT not in (before[f], after[f])
            changed["rescinded mark"] += t.row.is_rescinded != r.is_rescinded
            t.seen.append((i, r))
            nxt.append(t)
        for a, b in unclear:
            for k in a:
                live[k].flags.add("unclear")
            for k, j in zip(a, b):
                live[k].seen.append((i, new[j]))
                nxt.append(live[k])
            for k in a[len(b):]:
                live[k].lost = i
                gone.append(live[k])
                group_lost += 1
            for j in b[len(a):]:
                t = Track(i, [(i, new[j])], {"unclear"})
                self.tracks.append(t)
                nxt.append(t)
        for f, n in changed.items():
            if n >= 5 and n * 4 > n_pairs:
                self.listwide.append({"step": i, "field": f, "changed": n, "of": n_pairs})
        # returns: a row with no partner is compared with every notice that vanished earlier
        waiting = [t for t in gone if "duplicate" not in t.flags]
        back, muddled, _, still, _ = pair([t.row for t in waiting], [new[j] for j in fresh])
        returned = set()
        for a, b, how in back:
            t = waiting[a]
            t.flags.add("returned")
            t.away.append((t.lost, t.row))
            t.lost = None
            t.seen.append((i, new[fresh[b]]))
            nxt.append(t)
            returned.add(id(t))
        taken = {b for _, b, _ in back}
        for a, b in muddled:
            for k in a:
                waiting[k].flags |= {"returned", "unclear"}
            still = sorted(set(still) | set(b))
        gone = [t for t in gone if id(t) not in returned]
        for b in range(len(fresh)):
            if b in taken:
                continue
            t = Track(i, [(i, new[fresh[b]])])
            if any(b in bs for _, bs in muddled):
                t.flags.add("unclear")
            self.tracks.append(t)
            nxt.append(t)
        for a in lost:
            t = live[a]
            t.lost = i
            if a in twins:
                t.flags.add("duplicate")
            gone.append(t)
        real = len([a for a in lost if a not in twins]) + group_lost
        if real >= 5 and real * 10 > len(live):
            self.bulk.add(i)
        return nxt, gone

    # -- pass 2: outcomes
    def _case(self, t, event, i, old, new, fields=(), older=None):
        older, newer = older or self.use[i - 1], self.use[i]
        o, n = old.text if old else "", new.text if new else ""
        c = {"id": case_id(self.state, older.sha256, newer.sha256, o, n), "state": self.state,
             "event": event, "older": older.key, "newer": newer.key,
             "older_sha256": older.sha256, "newer_sha256": newer.sha256,
             "older_text": o, "newer_text": n, "fields": [list(f) for f in fields],
             "older_cells": list(old.cells) if old else [], "newer_cells": list(new.cells) if new else [],
             "employer": (old or new).company, "counted": False, "track": self.tracks.index(t)}
        if event == "missing":        # section 8.1: does every remaining entry for this employer pair?
            who = rd.squeeze(old.company)
            known = Counter(r for u in self.tracks if u.born < i for k, r in u.seen if k == i)
            here = Counter(r for r in newer.rows if who in rd.squeeze(r.text))
            c["others_paired"] = all(known[r] >= n for r, n in here.items())
            c["named_by_rows"] = sum(n * rd.squeeze(r.text).count(who) for r, n in here.items())
        self.cases.append(c)
        return c

    def _broken(self, f, i):
        return i in self.fetch_step or any(w["step"] == i and w["field"] == f for w in self.listwide)

    def _judge(self):
        ties = defaultdict(list)
        for t in self.tracks:
            if t.born:
                self._tie(t, ties)
        for n, t in enumerate(self.tracks):
            self.out[n] = self._one(t, ties[id(t)])

    def _tie(self, u, ties):
        first = u.seen[0][1]
        if not (first.update_no or first.is_update or first.is_rescinded):
            return
        known = [t for t in self.tracks if t is not u and t.born < u.born and not t.is_update]
        who = rd.employer_key(first.company)
        where = lambda r: dict(r.identity)[rd.PLACE[self.state]]
        place = where(first)
        if self.state == "PA" and not any(ch.isdigit() for ch in place):
            place = ""                             # words where an address would be
        same = [t for t in known if rd.employer_key(t.row.company) == who]
        near = [t for t in same if where(t.row) == place] if not rd.is_blank(place) else same
        if not (first.update_no or first.is_update):
            # Only a rescission mark, no word saying it updates something: it may be a different notice
            # that arrived already rescinded. It must share the notice date or, where the state gives none,
            # the effective date.
            dated = (rd.DATE_FIELD.get(self.state, "effective date"),)
            values = lambda r: {f: v for f, v in r.identity + r.details if f in dated and v not in (None, rd.ABSENT)}
            mine = values(first)
            near = [t for t in near if not mine or any(values(t.row).get(f) == v for f, v in mine.items())]
        if len(near) == 1:
            u.update_of = near[0]
            ties[id(near[0])].append(u)
        else:
            u.flags |= {"untied", "unclear"}       # a labelled entry we cannot place is never counted

    def _field(self, t, f):
        """-> (outcome, step) for one counted field, and every step at which it changed."""
        seq = [(i, _values(r, self.state)[f], r) for i, r in t.seen]
        seq = [x for x in seq if x[1] != rd.ABSENT]
        if not seq:
            return set(), []
        steps = [(a, b) for a, b in zip(seq, seq[1:]) if a[1] != b[1]]
        parts, cur = [], [seq[0]]
        for a, b in zip(seq, seq[1:]):
            crossed = [k for k in range(a[0] + 1, b[0] + 1) if self._broken(f, k)]
            if crossed:
                parts.append(cur)
                cur = []
            cur.append(b)
        parts.append(cur)
        result = set()
        for p in parts:
            got = [x for x in p if x[1] is not None]
            if got and p[0][1] is None:
                result.add(("completion", got[0][0]))
            if got and p[-1][1] is None:
                result.add(("blanked", p[-1][0]))
                continue
            if len({x[1] for x in got}) < 2:
                continue
            if got[0][1] == got[-1][1]:
                result.add(("reversal", got[-1][0]))
                continue
            run = [x for x in got]
            k = len(run) - 1
            while run[k - 1][1] == run[-1][1]:
                k -= 1
            held = self.shown_until(run[-1][0]) - self.use[run[k][0]].at
            result.add(("amended" if held >= LASTING else "too recent", run[k][0]))
        return result, steps

    def _one(self, t, updates):
        facts = {"from_start": t.born == 0, "events": set(t.flags), "headline": None, "counted": {}}
        ev = facts["events"]
        if t.is_update or "untied" in t.flags and t.seen[0][1].update_no:
            facts["is_update_row"] = True
        counted = defaultdict(set)                 # outcome -> steps
        fields = list(_values(t.seen[0][1], self.state))
        by_step = defaultdict(list)
        for f in fields:
            result, steps = self._field(t, f)
            for what, i in result:
                ev.add(what)
                if what == "amended":
                    counted["amended"].add(i)
            for a, b in steps:
                by_step[b[0]].append((f, _raw(a[2], f), _raw(b[2], f)))
                if b[0] in self.fetch_step:
                    ev.add("fetch change")
                elif self._broken(f, b[0]):
                    ev.add("list-wide")
        # the state's own rescission mark
        marked = [(i, r.is_rescinded) for i, r in t.seen]
        if marked[-1][1] and not marked[0][1]:
            k = len(marked) - 1
            while marked[k - 1][1]:
                k -= 1
            i = marked[k][0]
            crossed = range(marked[k - 1][0] + 1, i + 1)
            if any(self._broken("rescinded mark", x) for x in crossed):
                ev.add("fetch change" if self.fetch_step & set(crossed) else "list-wide")
            elif self.shown_until(marked[-1][0]) - self.use[i].at >= LASTING:
                counted["rescinded"].add(i)
            else:
                ev.add("too recent")
        elif any(m for _, m in marked) and not marked[-1][1] and not marked[0][1]:
            ev.add("reversal")
        for (_, a), (i, b) in zip(t.seen, t.seen[1:]):
            if a.is_rescinded != b.is_rescinded:
                by_step[i].append(("rescinded mark", str(a.is_rescinded), str(b.is_rescinded)))
            elif a.marks != b.marks:
                ev.add("label only")
                by_step[i].append(("label", "", ""))
            elif any(rd.words(a.cell(f)) != rd.words(b.cell(f)) for f in ("company", "note")) and (
                    a.company.casefold() == b.company.casefold()):
                ev.add("note changed")             # shown to the reviewer, never counted
                by_step[i].append(("note", "", ""))
            date_f = rd.DATE_FIELD.get(self.state)
            wrong = [f for (f, x), (_, y) in zip(a.identity, b.identity) if x != y and f != date_f]
            if wrong:
                ev.add("text correction")
                by_step[i] += [(f, _raw(a, f), _raw(b, f)) for f in wrong]
        rows = dict(t.seen)
        order = [i for i, _ in t.seen]
        for i, fs in sorted(by_step.items()):
            prev = order[order.index(i) - 1]       # not i - 1 if it changed while it was away
            c = self._case(t, "changed", i, rows[prev], rows[i], fs, older=self.use[prev])
            c["outcome"] = sorted(k for k, v in counted.items() if i in v)
        # separate rows the state labels as an update
        for u in updates:
            i, r = u.seen[0]
            at, base = [(k, x) for k, x in t.seen if k < i][-1]
            what = "rescinded" if u.row.is_rescinded else "amended"
            ends_early = u.seen[-1][0] < t.seen[-1][0]
            c = self._case(t, "update row", i, base, r, older=self.use[at])
            if i in self.fetch_step:
                ev.add("fetch change")
            elif what == "rescinded" and base.is_rescinded:
                ev.add("already rescinded")
            elif ends_early:
                ev.add("reversal")
            elif self.shown_until(u.seen[-1][0]) - self.use[i].at >= LASTING:
                counted[what].add(i)
                c["outcome"] = [what]
            else:
                ev.add("too recent")
        for i, row in t.away:                      # missing for a while, then back
            self._case(t, "missing", i, row, None)["outcome"] = []
        if t.lost is not None:
            why = self._lost(t)
            c = self._case(t, "missing", t.lost, t.row, None)
            c["outcome"] = ["removed"] if why == "removed" else []
            if why == "removed":
                counted["removed"].add(t.lost)
            else:
                ev.add(why)
        if "returned" in t.flags:
            ev.add("vanish and return")
        if t.flags & {"unclear"} or facts.get("is_update_row"):
            counted.clear()
        facts["counted"] = {k: sorted(v) for k, v in counted.items()}
        facts["headline"] = next((k for k in COUNTED if counted.get(k)), None)
        me = self.tracks.index(t)
        for c in self.cases:
            if c["track"] == me:
                c["counted"] = facts["headline"] is not None and facts["headline"] in c.get("outcome", [])
        return facts

    def _lost(self, t):
        i = t.lost
        if "duplicate" in t.flags:
            return "dropped duplicate"
        if "unclear" in t.flags:
            return "unclear"
        if "returned" in t.flags:
            return "vanish and return"
        if i in self.fetch_step:
            return "fetch change"
        if i in self.bulk:
            return "bulk drop"
        here = self.use[i].rows
        row = t.row
        if not row.when:
            return "unclear"
        dated = [r.when for r in here if r.when]
        if not dated or row.when < min(dated) or row.section not in {r.section for r in here}:
            return "roll-off"
        end = self.shown_until(len(self.use) - 1)
        if end - self.use[i].at < WATCH:
            return "unresolved"
        who = rd.employer_key(row.company)
        if any(u is not t and u.born >= i and rd.employer_key(u.seen[0][1].company) == who for u in self.tracks):
            return "unclear"
        return "removed"

    # -- what may be reported: totals only
    def totals(self):
        usable = [c.at for c in self.use]
        spans = [(b - a) for a, b in zip(self.checks, self.checks[1:])]
        notices = [f for f in self.out.values() if not f.get("is_update_row")]

        def tally(fs):
            n = Counter()
            for f in fs:
                n["notices"] += 1
                n[f["headline"] or "no counted change"] += 1
                for e in f["events"] - {"returned", "duplicate"}:
                    n["event: " + e] += 1
            return dict(sorted(n.items()))
        return {"gaps_over_7_days": [[a.isoformat(), b.isoformat()] for a, b in zip(self.checks, self.checks[1:])
                                     if b - a > timedelta(days=7)],
                "copies_missing_a_column": sum(any(v == rd.ABSENT for _, v in c.rows[0].details) for c in self.use),
                "copies": len(self.all), "used": len(self.use),
                "dropped": dict(Counter(c.why for c in self.all if c.why)),
                "first": usable[0].isoformat() if usable else None, "last": usable[-1].isoformat() if usable else None,
                "last_check": max(self.checks).isoformat() if self.checks else None,
                "longest_gap_hours": round(max(spans).total_seconds() / 3600, 1) if spans else None,
                "list_wide_edits": self.listwide, "bulk_drops": len(self.bulk),
                "update_rows": sum(bool(f.get("is_update_row")) for f in self.out.values()),
                "in_first_copy": tally(f for f in notices if f["from_start"]),
                "appeared_later": tally(f for f in notices if not f["from_start"]),
                "all": tally(notices)}


# ------------------------------------------------------------------ section 8: evidence
def evidence(case, older_raw, newer_raw):
    """Section 8.1: are the values before and after really in the two copies? Works from the bytes, by
    regular expression, and never uses the reader."""
    st, who = case["state"], rd.squeeze(case["employer"])
    if not who or not rd.row_in(st, case["older_cells"], rd.raw_rows(st, older_raw)):
        return False
    after = rd.raw_rows(st, newer_raw)
    if case["event"] != "missing":
        return rd.row_in(st, case["newer_cells"], after)
    # A missing notice: its row is gone, and the page names the employer no more often than the rows
    # that pair with other notices explain. A row the reader skipped would show up here.
    named = rd.squeeze(rd.raw_text(st, newer_raw)).count(who)
    return not rd.row_in(st, case["older_cells"], after) and (
        named == 0 or (case["others_paired"] and named <= case["named_by_rows"]))
