"""The archive index. Offline. Run:  python -m catalogue.test_index"""
from catalogue import build_index as bi

H = "a" * 12 + "b" * 52
MAN = {"files": [{"file": f"1200-{H[:12]}.csv.zst", "sha256": H, "stored_at": "2026-07-28T00:00:00Z",
                  "source_url": "https://example.org/x.csv"}]}
KEY = f"raw/warn/CA/2026/07/28/1200-{H[:12]}.csv.zst"
MKEY = "raw/warn/CA/2026/07/28/manifest.json"


def _refuses(listing, manifests):
    try:
        bi.rows_from(listing, manifests)
    except bi.ArchiveMismatch:
        return True
    return False


def test_rows():
    rows = bi.rows_from({KEY: 10, MKEY: 5, "quarantine/warn/CA/x.html": 3, "test/roundtrip.txt": 1}, {MKEY: MAN})
    assert [(r["collection"], r["manifest"]) for r in rows] == [("quarantine/warn/CA", "no"), ("warn/CA", "yes")]
    assert rows[1]["stored_bytes"] == 10 and rows[1]["sha256"] == H


def test_contradictions_stop_the_run():
    assert _refuses({MKEY: 5}, {MKEY: MAN})                                  # manifest without a file
    wrong = {"files": [dict(MAN["files"][0], sha256="c" * 64)]}
    assert _refuses({KEY: 10, MKEY: 5}, {MKEY: wrong})                       # hash and name disagree


def test_names():
    assert bi.collection_of("raw/warn/IL-2026-07/2027/01/02/a") == "warn/IL"
    assert bi.collection_of("raw/ats-boards/ashby/Ramp/2026/08/15/a") == "ats-boards/ashby/Ramp"
    assert bi.collection_of("raw/cms-pbj/2026Q1/2026/07/29/a") == "cms-pbj"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ALL CATALOGUE TESTS PASS")
