#!/usr/bin/env python3
"""Test lock: once the tests for a task are written and seen red, the agent may not change them.

    python3 .claude/goalpost/lock.py --tests [--reason TEXT]   # lock every test file (config "tests")
    python3 .claude/goalpost/lock.py PATH_OR_GLOB ...          # lock specific files
    python3 .claude/goalpost/lock.py --status
    python3 .claude/goalpost/lock.py --clear                    # human only (the hook blocks the agent)

As a PreToolUse hook (`--hook`) it denies Edit/Write to locked paths, and Bash commands that write
to them or touch the lock itself. It is a guardrail against "make the test pass by changing the
test", not a sandbox: a determined script can still write files. CI's integrity check is the backstop.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import KIT, LOCK_FILE, config, deny, matches, read_hook_input, rel_to_root, repo_root  # noqa: E402

KIT_REL = ".claude/goalpost"
PROTECTED_WHILE_LOCKED = [f"{KIT_REL}/**", ".claude/settings.json", ".claude/settings.local.json"]
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Bash commands that can change a file they mention. Redirections are checked by target instead.
WRITE_CMD = re.compile(
    r"\b(?:tee|rm|mv|cp|truncate|dd|ln|chmod|unlink|patch)\b|\b(?:sed|perl)\b[^|;&]*\s-i|"
    r"\bgit\s+(?:checkout|restore|stash|reset|rm|mv|apply|am|cherry-pick|revert)\b|"
    r"\b(?:python3?|node|bun|deno|ruby)\b|--clear"
)
# Running tests may name a locked file; that is reading, not writing (inline code via -c/-e is not exempt).
TEST_RUN = re.compile(r"\b(?:pytest|vitest|jest|playwright|tsx\s+--test|node\s+--test|make\s+[\w-]*test[\w-]*|(?:npm|pnpm|bun|yarn)\s+(?:run\s+)?test)\b")
INLINE_CODE = re.compile(r"\s-[ce]\s")
REDIRECT = re.compile(r">>?\s*(['\"]?)([^\s'\";|&]+)\1")
SEGMENTS = re.compile(r"\s*(?:&&|\|\||;|\||\n|`|\$\()\s*")
CLEAR = re.compile(r"lock\.py\b[^;&|]*--clear")


def load() -> dict | None:
    try:
        return json.loads(LOCK_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def hook() -> None:
    lock = load()
    if not lock:
        return
    data = read_hook_input()
    root = repo_root()
    patterns = lock.get("paths", [])
    guarded = patterns + PROTECTED_WHILE_LOCKED
    why = (
        f"Tests are locked for this task ({lock.get('reason') or 'no reason given'}; since {lock.get('created', '?')}). "
        "Make them pass by changing the implementation. If you believe a locked test is wrong, stop and explain why "
        f"with evidence; the user unlocks with `! python3 {KIT_REL}/lock.py --clear`."
    )
    tool, inp = data.get("tool_name", ""), data.get("tool_input", {}) or {}
    if tool in WRITE_TOOLS:
        rel = rel_to_root(inp.get("file_path") or inp.get("notebook_path") or "", root)
        if rel and matches(rel, guarded):
            deny(f"`{rel}` is locked. {why}")
        return
    if tool == "Bash":
        cmd = inp.get("command", "")
        for _, target in REDIRECT.findall(cmd):
            rel = rel_to_root(str((root / target) if not target.startswith("/") else Path(target)), root)
            if rel and matches(rel, guarded):
                deny(f"This command writes to locked `{rel}`. {why}")
        # Judge each command of a chain on its own: `make test-file x; sed -i … test_x.py` must not
        # borrow the test-run exemption for the sed.
        for seg in SEGMENTS.split(cmd):
            if CLEAR.search(seg):
                deny("Only the user can clear the test lock. Stop and ask them to run "
                     f"`! python3 {KIT_REL}/lock.py --clear` if they agree the tests should change.")
            if not WRITE_CMD.search(seg) or (TEST_RUN.search(seg) and not INLINE_CODE.search(seg)):
                continue
            for token in [t for t in re.findall(r"[\w./@{}*-]+", seg) if "/" in t or "." in t]:
                rel = rel_to_root(str(root / token) if not token.startswith("/") else token, root)
                if rel and (matches(rel, guarded) or rel.startswith(KIT_REL)):
                    deny(f"This command may change locked `{rel}`. {why}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--tests", action="store_true", help="lock every file matching config 'tests'")
    ap.add_argument("--reason", default="")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--hook", action="store_true")
    a = ap.parse_args()
    if a.hook:
        return hook()
    if a.clear:
        LOCK_FILE.unlink(missing_ok=True)
        return print("Test lock cleared.")
    if a.status or not (a.paths or a.tests):
        lock = load()
        return print(json.dumps(lock, indent=2) if lock else "No test lock.")
    paths = list(config().get("tests", [])) if a.tests else []
    root = repo_root()
    for p in a.paths:
        rel = rel_to_root(str(root / p) if not p.startswith("/") else p, root)
        paths.append(rel or p)
    LOCK_FILE.write_text(json.dumps({
        "paths": paths, "reason": a.reason,
        "created": datetime.datetime.now().isoformat(timespec="minutes"),
    }, indent=2) + "\n")
    print(f"Locked {len(paths)} path pattern(s) in {LOCK_FILE.relative_to(KIT.parent.parent)}:\n  " + "\n  ".join(paths))


if __name__ == "__main__":
    main()
