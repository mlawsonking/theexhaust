"""Does a dedupe firing's state record say anything the committed one does not? (W-007d)

`_collector.yml` used to skip the state commit whenever `last_action` was "unchanged". That is right
for a timestamp-only firing and wrong for a recovery: a collector that was quarantined and then sees
its known-good bytes again also reports "unchanged", so main kept the stale failure and every watcher
(`opscore.fleetgreen`, the weekly report) went on reading a fault that was over.

The rule here is state equivalence: two records are equivalent when they differ only in fields that
move on every healthy run. Everything else counts, including fields added later, so a mistake in
this file costs an extra commit and never a lost one.

    python -m opscore.statediff ops/state/health/<c>.json    # prints "skip" or "commit"
"""
from __future__ import annotations

import json
import subprocess
import sys

# Move on every firing, healthy or not. `git_ref` is the checkout the run used, and main moves
# several times a day because of these very commits.
VOLATILE = frozenset({"generated", "last_success", "last_run", "git_ref"})
# A store followed by a dedupe is the same healthy record. Any other action is compared as it is.
HEALTHY_ACTIONS = frozenset({"stored", "unchanged"})


def significant(node):
    if isinstance(node, dict):
        return {k: ("healthy" if k == "last_action" and isinstance(v, str) and v in HEALTHY_ACTIONS
                    else significant(v))
                for k, v in node.items() if k not in VOLATILE}
    if isinstance(node, list):
        return [significant(v) for v in node]
    return node


def needs_commit(committed: str | None, current: str | None) -> bool:
    """Both are file contents. Missing or unreadable on either side -> commit."""
    try:
        return significant(json.loads(committed)) != significant(json.loads(current))
    except (TypeError, ValueError):
        return True


def committed_text(path: str) -> str | None:
    r = subprocess.run(["git", "show", f"HEAD:./{path}"], capture_output=True)
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else None


def main(argv) -> int:
    path = argv[0].replace("\\", "/")
    try:
        with open(path, encoding="utf-8") as f:
            current = f.read()
    except OSError:
        current = None
    print("commit" if needs_commit(committed_text(path), current) else "skip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
