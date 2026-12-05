#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit): notice when an edit weakens a test file.

Compares the edited text before and after: fewer test functions or assertions, or new
skip/xfail/.only/process-exit calls, add a note to Claude's context. Never blocks: deleting a
redundant test is sometimes right, it just has to be said out loud.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import config, describe_delta, git, is_test_source, read_hook_input, rel_to_root, repo_root, stats  # noqa: E402


def main() -> None:
    data = read_hook_input()
    inp = data.get("tool_input", {}) or {}
    root = repo_root()
    rel = rel_to_root(inp.get("file_path", ""), root)
    if not rel or not is_test_source(rel, config().get("tests", [])):
        return
    tool = data.get("tool_name")
    if tool == "Edit":
        before, after = inp.get("old_string", ""), inp.get("new_string", "")
    elif tool == "MultiEdit":
        edits = inp.get("edits", []) or []
        before = "\n".join(e.get("old_string", "") for e in edits)
        after = "\n".join(e.get("new_string", "") for e in edits)
    elif tool == "Write":
        before = git(["show", f"HEAD:{rel}"], root)
        after = inp.get("content", "")
    else:
        return
    notes = describe_delta(stats(before, rel), stats(after, rel))
    if not notes:
        return
    msg = (
        f"goalpost: this edit to `{rel}` {', '.join(notes)}. "
        "If a test was failing, fix the code instead and restore the test. If the change is intended "
        "(the expected behaviour really changed, or the test was redundant), say so explicitly in your summary."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))


if __name__ == "__main__":
    main()
