"""Deposit tools. Offline. Run:  python -m deposit.test_deposit"""
import csv
import hashlib
import io
import json
import pathlib
import re
import tempfile

from deposit import build_package as B
from deposit import fetch as F

ROWS = [{"collection": "a", "key": "raw/a/1", "sha256": "0" * 64, "manifest": "yes", "stored_bytes": "1"},
        {"collection": "b", "key": "raw/b/1", "sha256": "1" * 64, "manifest": "yes", "stored_bytes": "1"},
        {"collection": "quarantine/a", "key": "q", "sha256": "", "manifest": "no", "stored_bytes": "1"}]


def _raises(exc, fn):
    try:
        fn()
    except exc:
        return True
    return False


def test_only_cleared_collections_are_chosen():
    rules = {"a": {"include": True}, "b": {"include": False}}
    assert [r["key"] for r in B.choose(ROWS, rules)] == ["raw/a/1"]
    assert _raises(B.PackageError, lambda: B.choose(ROWS, {"a": {"include": True}}))      # unlisted
    assert [r["key"] for r in B.choose(ROWS, {"a": {"include": "yes"}, "b": {"include": False}})] == []


def test_personal_and_unpermitted_files_are_out():
    rules = B.rules()
    for c in ("nhtsa-complaints", "warn/WA", "warn/WI", "warn/PA", "warn/CA", "nhtsa-recalls"):
        assert rules[c]["include"] is False, c


def test_terms_and_rules_agree():
    text = (B.REPO / "deposit" / "TERMS.md").read_text(encoding="utf-8")
    inside, outside = text.split("## Left out")
    words = {"cms-pbj": "CMS nursing-home", "cms-deficiencies": "CMS nursing-home", "cpsc-recalls": "CPSC",
             "fdic-failures": "FDIC", "warn/NJ": "New Jersey"}
    included = {c for c, r in B.rules().items() if r["include"]}
    assert included == set(words)
    for c in included:
        assert words[c] in inside and words[c] not in outside, c


def test_site_offers_downloads_only_for_files_the_deposit_includes():
    cols = json.loads((B.REPO / "catalogue" / "collections.json").read_text(encoding="utf-8"))["collections"]
    rules = B.rules()
    assert {c["id"] for c in cols if c["copy_terms"] == "allowed"} == {c for c in rules if rules[c]["include"]}


def test_every_collection_has_exactly_one_rule():
    cols = json.loads((B.REPO / "catalogue" / "collections.json").read_text(encoding="utf-8"))["collections"]
    assert sorted(c["id"] for c in cols) == sorted(B.rules())


def test_known_gaps_names_every_set_aside_file():
    cols = json.loads((B.REPO / "catalogue" / "collections.json").read_text(encoding="utf-8"))["collections"]
    rows = list(csv.DictReader(io.StringIO((B.REPO / "catalogue" / "index.csv").read_text(encoding="utf-8"))))
    aside = B.set_aside(rows)
    text = B.known_gaps(cols, B.rules(), aside)
    assert sum(aside.values()) == sum(r["manifest"] != "yes" for r in rows) > 0
    assert text.count("- Set aside: ") == len(aside)
    bare = [{k: v for k, v in c.items() if k != "set_aside"} for c in cols]
    _raises(B.PackageError, lambda: B.known_gaps(bare, B.rules(), aside))


def test_a_wrong_file_is_refused_and_not_kept():
    good = b"hello"
    sha = hashlib.sha256(good).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        dest = pathlib.Path(d) / "x" / "f.csv"
        assert _raises(F.WrongFile, lambda: F.fetch([("k.csv", sha, dest)], get=lambda k: b"evil", pause=0))
        assert not dest.exists() and not list(pathlib.Path(d).rglob("*.part"))
        got = F.fetch([("k.csv", sha, dest)], get=lambda k: good, pause=0, log=lambda s: None)
        assert got["downloaded"] == 1 and dest.read_bytes() == good
        dest.write_bytes(b"changed later")
        assert _raises(F.WrongFile, lambda: F.fetch([("k.csv", sha, dest)], get=lambda k: good, pause=0))


def test_a_deposit_copy_is_used_before_the_network():
    good = b"hello"
    sha = hashlib.sha256(good).hexdigest()

    def no_network(key):
        raise AssertionError("went to the network")
    with tempfile.TemporaryDirectory() as d:
        src = pathlib.Path(d) / "data" / "raw" / "f.csv"
        src.parent.mkdir(parents=True)
        src.write_bytes(good)
        F.fetch([("raw/f.csv", sha, pathlib.Path(d) / "out.csv")], data=pathlib.Path(d) / "data",
                get=no_network, pause=0, log=lambda s: None)


def test_targets_point_at_pinned_files():
    for what in ("nursing-homes", "warn-changes"):
        jobs = F.targets(what, "somewhere")
        assert jobs and len({str(j[2]) for j in jobs}) == len(jobs)
        assert all(re.fullmatch(r"[0-9a-f]{64}", s) and k.startswith("raw/") for k, s, _ in jobs)


def test_readme_names_only_things_that_exist():
    text = (B.REPO / "deposit" / "README.md").read_text(encoding="utf-8")
    made = {"INDEX.csv", "KNOWN-GAPS.md", "FILES.csv", "COMMIT.txt", "data/"} | set(B.TOP.values())
    for name in re.findall(r"^\| `([^`]+)` \| ", text.split("## Columns")[0], re.M):
        assert name in made or (B.REPO / name.removeprefix("code/")).exists(), name


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok:", name)
    print("ALL DEPOSIT TESTS PASS")
