"""The public record site. Run:  python -m sitegen.tests.test_record

Offline. Each damage test copies the real inputs to a temporary folder, breaks one thing and expects
the build to refuse AND to leave the earlier site untouched."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import tempfile

from sitegen import build, markdown, privacy, record

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _copy_inputs(dst):
    for rel in ("catalogue", "retrocast", os.path.join("ops", "state", "health")):
        shutil.copytree(os.path.join(ROOT, rel), os.path.join(dst, rel),
                        ignore=shutil.ignore_patterns("__pycache__", "*.py", "cases.csv", "lead_times.csv"))
    shutil.copy(os.path.join(ROOT, "CORRECTIONS.md"), dst)
    os.makedirs(os.path.join(dst, "sitegen"))
    shutil.copy(os.path.join(ROOT, *record.PINS.split("/")), os.path.join(dst, "sitegen"))
    return dst


def _approve(root):
    """What `python -m sitegen.record --approve` does, for a test that changes a pinned file on purpose."""
    with open(os.path.join(root, *record.PINS.split("/")), "w", encoding="utf-8") as f:
        json.dump(record.fingerprints(root), f)


def _edit(root, rel, fn):
    p = os.path.join(root, *rel.split("/"))
    text = open(p, encoding="utf-8").read()
    new = fn(text)
    assert new != text, f"the test did not change {rel}"
    open(p, "w", encoding="utf-8", newline="\n").write(new)


def _edit_json(root, rel, fn):
    def go(text):
        doc = json.loads(text)
        fn(doc)
        return json.dumps(doc)
    _edit(root, rel, go)


def _words(page):
    return re.sub(r"\s+", " ", privacy.visible(page.split("<main>")[1].split("</main>")[0]))


def test_default_build_has_the_record_pages_and_no_layoff_pages():
    with tempfile.TemporaryDirectory() as d:
        out, names = build.build(ROOT, out_dir=d)
        assert set(names) == set(record.PAGES)
        for gone in ("warn.html", "postings.html", "feed.xml", "feed.json", "warn", "postings", "receipts"):
            assert not os.path.exists(os.path.join(out, gone)), gone


def test_a_record_build_removes_pages_left_by_the_layoff_site_and_the_reverse():
    with tempfile.TemporaryDirectory() as d:
        build.build(ROOT, out_dir=d, layoff_pages=True)
        assert os.path.exists(os.path.join(d, "warn.html"))
        build.build(ROOT, out_dir=d)
        assert sorted(os.listdir(d)) == sorted(record.PAGES)
        build.build(ROOT, out_dir=d, placeholder_mode=True)
        assert os.listdir(d) == ["index.html"]


def test_each_damaged_input_stops_the_build_and_leaves_the_old_site_alone():
    health = "ops/state/health/"
    card = "retrocast/hospital-care/results/v1/scorecard.json"

    def approved(hurt):
        """The same damage after somebody wrongly approved it: the deeper checks must still refuse."""
        def go(root):
            hurt(root)
            _approve(root)
        return go
    damage = {
        "index edited": lambda r: _edit(r, "catalogue/index.csv", lambda t: t.replace("yes", "no", 1)),
        "index total wrong": lambda r: _edit_json(r, "catalogue/index-meta.json", lambda j: j.update(files=1)),
        "collections broken": lambda r: _edit(r, "catalogue/collections.json", lambda t: t[:-20]),
        "collection undescribed": lambda r: _edit_json(r, "catalogue/collections.json",
                                                       lambda j: j["collections"].pop()),
        "scorecard cut short": lambda r: _edit(r, "retrocast/hospital-care/results/v1/scorecard.json",
                                               lambda t: t[:500]),
        "scorecard flipped to pass": lambda r: _edit_json(
            r, "retrocast/nhtsa-recalls/results/v1/scorecard.json", lambda j: j.update({"pass": True})),
        "scorecard field gone": lambda r: _edit_json(
            r, "retrocast/nhtsa-recalls/results/v1/scorecard.json", lambda j: j["metrics"].pop("precision")),
        "corrections emptied": lambda r: _edit(r, "CORRECTIONS.md", lambda t: "# Corrections\n"),
        "correction dropped": lambda r: _edit(r, "CORRECTIONS.md", lambda t: t.replace("## C-003", "### C-003")),
        "health broken": lambda r: _edit(r, health + "warn.json", lambda t: t[:300]),
        "health state gone": lambda r: _edit_json(
            r, health + "warn.json", lambda j: j["collectors"]["warn"]["states"].pop("CA")),
        "report missing": lambda r: os.remove(os.path.join(r, "retrocast", "hospital-care", "REPORT.md")),
        "email in a report": approved(lambda r: _edit(r, "retrocast/hospital-care/REPORT.md",
                                                      lambda t: t + "\nWrite to someone@example.org\n")),
        # Each of these built without complaint until an audit found them on 2027-01-01.
        "report emptied": lambda r: _edit(r, "retrocast/nhtsa-recalls/REPORT.md", lambda t: "# x\n"),
        "report cut in half": lambda r: _edit(r, "retrocast/nhtsa-recalls/REPORT.md", lambda t: t[:len(t) // 2]),
        "newest correction deleted": lambda r: _edit(
            r, "CORRECTIONS.md", lambda t: re.sub(r"## C-008.*?(?=## C-007)", "", t, flags=re.S)),
        "correction body cut": lambda r: _edit(r, "CORRECTIONS.md", lambda t: t[:-400]),
        "gaps emptied": lambda r: _edit_json(r, "catalogue/collections.json",
                                             lambda j: [c.update(gaps=[]) for c in j["collections"]]),
        "archive address wrong": lambda r: _edit_json(r, "catalogue/collections.json",
                                                      lambda j: j.update(public_base="https://example.org/")),
        "collection listed twice": approved(lambda r: _edit_json(
            r, "catalogue/collections.json", lambda j: j["collections"].append(j["collections"][0]))),
        "score contradicts verdict": approved(lambda r: _edit_json(
            r, card, lambda j: j["metrics"].update(pr_auc=0.9))),
        "second run contradicts its verdict": approved(lambda r: _edit_json(
            r, card, lambda j: j["comparators"]["name_change_sensitivity"]["metrics"].update(event_recall=0.1))),
        "date with rubbish after it": lambda r: _edit_json(
            r, health + "fdic-failures.json",
            lambda j: j["collectors"]["fdic-failures"].update(last_success="2026-12-01 nonsense")),
        "date in the future": lambda r: _edit_json(
            r, health + "fdic-failures.json",
            lambda j: j["collectors"]["fdic-failures"].update(last_success="2099-01-01T00:00:00Z")),
    }
    for name, hurt in damage.items():
        with tempfile.TemporaryDirectory() as d:
            root, out = _copy_inputs(os.path.join(d, "repo")), os.path.join(d, "dist")
            build.build(root, out_dir=out)
            before = {n: open(os.path.join(out, n), "rb").read() for n in os.listdir(out)}
            hurt(root)
            try:
                build.build(root, out_dir=out)
            except build.RefusedBuild:
                pass
            else:
                raise AssertionError(f"{name}: the build did not refuse")
            after = {n: open(os.path.join(out, n), "rb").read() for n in os.listdir(out)}
            assert before == after, f"{name}: the refused build changed the old site"


def test_no_figure_is_typed_into_the_page_text():
    """Digits may appear only in layout code, file names and the fixed terms below."""
    allowed = re.compile(r"SHA-256|^sha256$|UTF-8|C-00\d|hospital-care|index-meta")
    tree = ast.parse(open(os.path.join(ROOT, "sitegen", "record.py"), encoding="utf-8").read())
    pages = {"home", "_entry", "archive", "_bar_rows", "_failure", "nursing_homes", "vehicle_recalls",
             "method", "corrections", "status", "shell"}
    bad, seen = [], set()
    for fn in (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in pages):
        seen.add(fn.name)
        specs = {id(c) for f in ast.walk(fn) if isinstance(f, ast.FormattedValue) and f.format_spec
                 for c in ast.walk(f.format_spec)}
        for c in ast.walk(fn):
            if isinstance(c, ast.Constant) and isinstance(c.value, str) and id(c) not in specs:
                text = allowed.sub("", re.sub(r"<[^>]*>|</?h\d|charset=utf-8", "", c.value))
                # "July 2026" is a placeholder swapped for the scorecard's own date before use.
                if re.search(r"\d", text.replace("July 2026", "")) and "initial-scale" not in text \
                        and "%Y" not in text:
                    bad.append((fn.name, text[:80]))
    assert seen == pages, pages - seen
    assert not bad, bad


def test_figures_follow_their_files():
    with tempfile.TemporaryDirectory() as d:
        root = _copy_inputs(os.path.join(d, "repo"))

        def change(j):
            j["metrics"]["pr_auc"] = 0.1234
            j["diagnostics"]["ccns_renamed"] = 777
        _edit_json(root, "retrocast/hospital-care/results/v1/scorecard.json", change)
        _edit_json(root, "ops/state/health/fdic-failures.json",
                   lambda j: j["collectors"]["fdic-failures"].update(last_success="2026-08-09T00:00:00Z"))
        _approve(root)
        pages = record.render_all(root)
        assert "0.1234" in pages["nursing-homes.html"] and "777 homes" in _words(pages["nursing-homes.html"])
        assert "9 August 2026" in pages["status.html"] and "9 August 2026" in pages["archive.html"]


def test_a_crash_while_writing_leaves_the_old_site_whole():
    with tempfile.TemporaryDirectory() as d:
        build.build(ROOT, out_dir=d)
        before = {n: open(os.path.join(d, n), "rb").read() for n in os.listdir(d)}
        try:
            build._write(d, {"index.html": "new", "status.html": None})
        except TypeError:
            pass
        else:
            raise AssertionError("expected the write to fail")
        assert before == {n: open(os.path.join(d, n), "rb").read() for n in os.listdir(d)}


def test_the_preview_job_cannot_write_to_the_repository_or_read_the_archive():
    text = open(os.path.join(ROOT, ".github", "workflows", "site.yml"), encoding="utf-8").read()
    assert "contents: read" in text and "contents: write" not in text and "git push" not in text
    for line in text.splitlines():
        if "secrets.R2_" in line:
            assert "inputs.mode == 'layoff-pages' &&" in line, line


def test_partial_pages_are_never_called_a_states_list():
    words = {c["id"]: " ".join([c["about"]] + c["gaps"])
             for c in json.load(open(os.path.join(ROOT, "catalogue", "collections.json"),
                                     encoding="utf-8"))["collections"]}
    for st in ("warn/FL", "warn/WA"):
        assert "First page only" in words[st] and "not the state's list" in words[st], st
    page = record.render_all(ROOT)["archive.html"]
    assert page.count("First page only") == 2


def test_files_whose_terms_are_not_cleared_get_no_download_link():
    d = record.load(ROOT)
    page = record.archive(d)
    blocked = [c["id"] for c in d["collections"] if c["copy_terms"] != "allowed"]
    assert {"warn/WI", "warn/WA", "nhtsa-complaints"} <= set(blocked)
    for href in re.findall(r'href="(https://archive[^"]+)"', page):
        assert not any(href.startswith(f"{d['base']}raw/{b}/") for b in blocked), href


def test_every_correction_is_shown_and_linkable():
    d = record.load(ROOT)
    page = record.corrections(d)
    for num, day, _ in d["entries"]:
        assert f'id="{num}"' in page and day in page
    for p in record.render_all(ROOT).values():
        for ref in re.findall(r'corrections\.html#(C-\d{3})', p):
            assert f'id="{ref}"' in page, ref


def test_internal_links_resolve_and_pages_need_no_script_or_outside_file():
    pages = record.render_all(ROOT)
    for name, text in pages.items():
        if name.endswith(".csv"):
            continue
        for banned in ("<script", "<img", "<iframe", "<link", "@import", "javascript:"):
            assert banned not in text, (name, banned)
        assert text.count("<h1") == 1, name
        for href in re.findall(r'href="([^"]+)"', text):
            if href.startswith("https://"):
                continue
            target, _, frag = href.partition("#")
            assert (target or name) in pages, (name, href)
            if frag:
                assert f'id="{frag}"' in pages[target or name], (name, href)


def test_links_to_this_repository_point_at_files_that_exist():
    for name, text in record.render_all(ROOT).items():
        for path in re.findall(re.escape(build.REPO_URL) + r'/(?:blob|tree)/main/([^"#]+)', text):
            assert os.path.exists(os.path.join(ROOT, *path.split("/"))), (name, path)


def test_reports_are_shown_whole():
    """Every word of each report must survive rendering: dropping a caveat would be a false record."""
    pages = record.render_all(ROOT)
    for index, page in record.REPORTS.items():
        src = open(os.path.join(ROOT, "retrocast", index, "REPORT.md"), encoding="utf-8").read()
        src = re.sub(r"\A# .*\n", "", src)
        src = re.sub(r"\]\([^)\s]+\)", " ", src)
        norm = lambda s: re.findall(r"[A-Za-z0-9.]+", s)
        have = iter(norm(_words(pages[page])))
        # An ordered list's numbers are drawn by the browser, so they are not in the page text.
        want = norm(re.sub(r"^(\s*)\d+\.\s", r"\1", re.sub(r"```\w+", "", src), flags=re.M))
        lost = [w for w in want if not any(w == h for h in have)]
        assert not lost, (index, lost[:10])


def test_markdown_never_passes_html_or_unsafe_links_through():
    out = markdown.render('<script>x</script> [a](javascript:alert) **b** `<i>` a_b_c 2 * 3 * 4',
                          record._linker("CORRECTIONS.md"))
    assert "<script" not in out and "javascript" not in out
    assert "<strong>b</strong>" in out and "<code>&lt;i&gt;</code>" in out and "2 * 3 * 4" in out
    nested = markdown.render("- a\n  1. one\n  2. two\n- b\n\n| x | y |\n|---|---|\n| `p\\|q` | r |")
    assert nested.count("<li>") == 4 and "<ol>" in nested and nested.count("<td>") == 2


def test_privacy_scan_finds_what_it_should():
    for bad in ("a.b@example.co.uk", "call (512) 555-0147", "512-555-0147", "1200 Main Street"):
        assert privacy.scan(bad), bad
    for ok in ("2026-07-28", "5,928,725 cell-weeks", "raw/warn/CA/2026/12/04/1355-1b6ec181260b.xlsx",
               "0.1793967659684343", "154 days"):
        assert not privacy.scan(ok), ok


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok:", name)
    print("ALL RECORD SITE TESTS PASS")
