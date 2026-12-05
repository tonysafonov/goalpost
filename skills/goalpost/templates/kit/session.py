#!/usr/bin/env python3
"""SessionStart hook: remember the commit the session started from.

The Stop hook diffs against it, so a change the agent already committed is still checked.
Silent: prints nothing, never blocks.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STATE, git, read_hook_input, repo_root  # noqa: E402


def main() -> None:
    data = read_hook_input()
    sid = data.get("session_id") or "default"
    STATE.mkdir(parents=True, exist_ok=True)
    marker = STATE / f"{sid}.base"
    if data.get("source") in ("resume", "compact") and marker.exists():
        return  # same session continues: keep the original base
    head = git(["rev-parse", "HEAD"], repo_root()).strip()
    if head:
        marker.write_text(head)
    # Old session markers are cheap, but don't let them pile up forever.
    markers = sorted(STATE.glob("*.base"), key=lambda p: p.stat().st_mtime)
    for old in markers[:-50]:
        old.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
