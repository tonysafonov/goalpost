"""Shared helpers for the goalpost kit (hooks + integrity check). Stdlib only, Python 3.8+.

The kit lives in `.claude/goalpost/` of the repo it guards. `config.json` next to this file
says which files are tests, which are test config, and which checks the Stop hook runs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
STATE = KIT / "state"
LOCK_FILE = KIT / "lock.json"


def repo_root() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    out = git(["rev-parse", "--show-toplevel"], KIT)
    return Path(out.strip()) if out.strip() else KIT.parent.parent


def config() -> dict:
    try:
        return json.loads((KIT / "config.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def git(args: list, cwd: Path, check: bool = False) -> str:
    try:
        res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if check and res.returncode:
        raise RuntimeError(res.stderr.strip())
    return res.stdout


def read_hook_input() -> dict:
    try:
        return json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return {}


# ---------------------------------------------------------------- globs

_glob_cache: dict = {}


def glob_rx(pattern: str):
    """`**/` = any directories (incl. none), `*` = within one segment, `{a,b}` = alternatives."""
    if pattern not in _glob_cache:
        i, out = 0, ""
        while i < len(pattern):
            c = pattern[i]
            if pattern.startswith("**/", i):
                out += "(?:.*/)?"
                i += 3
                continue
            if pattern.startswith("**", i):
                out += ".*"
                i += 2
                continue
            if c == "*":
                out += "[^/]*"
            elif c == "?":
                out += "[^/]"
            elif c == "{":
                j = pattern.index("}", i)
                out += "(?:" + "|".join(re.escape(x) for x in pattern[i + 1 : j].split(",")) + ")"
                i = j
            else:
                out += re.escape(c)
            i += 1
        _glob_cache[pattern] = re.compile(out + r"\Z")
    return _glob_cache[pattern]


SOURCE_EXT = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")


def is_test_source(rel: str, patterns) -> bool:
    """A test file we can count in: matches the test globs and is source text (not .pyc, fixtures, snapshots)."""
    return rel.endswith(SOURCE_EXT) and matches(rel, patterns)


def matches(rel: str, patterns) -> bool:
    rel = rel.replace(os.sep, "/")
    if rel.startswith("./"):
        rel = rel[2:]
    return any(glob_rx(p).match(rel) for p in patterns)


def rel_to_root(path: str, root: Path) -> str | None:
    try:
        return str(Path(path).resolve().relative_to(root)).replace(os.sep, "/")
    except (ValueError, OSError):
        return None


# ---------------------------------------------------------------- test-file statistics

PY_TEST = re.compile(r"^\s*(?:async\s+)?def\s+test\w*\s*\(", re.M)
TS_TEST = re.compile(r"^\s*(?:it|test)(?:\.(?:each\(.*?\)|concurrent|sequential|fails|only|skip|todo))?\s*\(", re.M)
PY_ASSERT = re.compile(r"^\s*assert\b|\bpytest\.(?:raises|warns)\(|\.assert_\w+\(|\bsnapshot\(", re.M)
TS_ASSERT = re.compile(r"\bexpect(?:\.\w+)?\(|\bassert[\w.]*\(")
PY_SKIP = re.compile(r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.(?:skip|xfail)\(")
TS_SKIP = re.compile(r"\b(?:it|test|describe)\.(?:skip|todo)\(|\bx(?:it|describe|test)\(")
TS_ONLY = re.compile(r"\b(?:it|test|describe)\.only\(|\bf(?:it|describe)\(")
ESCAPE = re.compile(r"\bsys\.exit\(|\bos\._exit\(|pytest_runtest_makereport|process\.exit\(")


def stats(text: str, rel: str) -> dict:
    """Counts that should not silently drop (tests, asserts) or rise (skips, .only, escapes)."""
    py = rel.endswith(".py")
    return {
        "tests": len((PY_TEST if py else TS_TEST).findall(text)),
        "asserts": len((PY_ASSERT if py else TS_ASSERT).findall(text)),
        "skips": len((PY_SKIP if py else TS_SKIP).findall(text)),
        "only": 0 if py else len(TS_ONLY.findall(text)),
        "escapes": len(ESCAPE.findall(text)),
    }


def describe_delta(before: dict, after: dict) -> list:
    """Human-readable list of suspicious changes between two stats dicts."""
    notes = []
    for key, word in (("tests", "test function(s)"), ("asserts", "assertion(s)")):
        if after[key] < before[key]:
            notes.append(f"removed {before[key] - after[key]} {word}")
    for key, word in (("skips", "skip/xfail/todo marker(s)"), ("only", "`.only` focus marker(s)"), ("escapes", "process exit / report hook call(s)")):
        if after[key] > before[key]:
            notes.append(f"added {after[key] - before[key]} {word}")
    return notes


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    sys.exit(0)
