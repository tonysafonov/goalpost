#!/usr/bin/env python3
"""Stop hook: "done" means the checks for what changed are green.

For every check in config.json -> stop.checks whose `when` globs match a file changed in this
session (vs the commit the session started from, plus uncommitted and untracked files), run its
command. Red -> block the stop and hand the failure back to Claude. Green -> remember the state so
an unchanged tree isn't re-run on the next stop.

The way out is built in: once a failure has been handed back, stopping again without further
changes is allowed. That is the "I can't fix this / the test looks wrong, a human should look" exit.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STATE, config, git, matches, read_hook_input, repo_root  # noqa: E402

TAIL_LINES = 40
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# Where runners put the part a human reads first.
SUMMARY_START = re.compile(r"^=+ short test summary info =+$|^\s*(?:FAIL|×|✗)\s|^\s*Failed Tests? \d+|^⎯+ Failed Tests")
ERROR_LINE = re.compile(r"^E\s{2,}|^\s*(?:AssertionError|Error|TypeError|error TS\d+)|\(\d+,\d+\): error ")


def changed_files(root: Path, base: str) -> list:
    names = set(git(["diff", "--name-only", base], root).splitlines()) if base else set()
    for line in git(["status", "--porcelain=v1", "-uall"], root).splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        if path:
            names.add(path)
    return sorted(n for n in names if n)


def fingerprint(root: Path, base: str, files: list, checks: list) -> str:
    h = hashlib.sha256(json.dumps([c.get("run") for c in checks]).encode())
    if base:
        h.update(git(["diff", base, "--", *files], root).encode() if files else b"")
    for f in files:
        p = root / f
        if p.is_file():
            h.update(f.encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def summarize(text: str) -> str:
    """The failure, not the log: first error lines + the runner's summary block, else the tail."""
    lines = [ANSI.sub("", l).rstrip() for l in text.splitlines()]
    lines = [l for l in lines if l.strip()]
    errors = [l for l in lines if ERROR_LINE.search(l)][:12]
    start = next((i for i, l in enumerate(lines) if SUMMARY_START.search(l)), None)
    summary = lines[start:][:25] if start is not None else []
    picked = errors + ([""] if errors and summary else []) + summary
    if len(picked) >= 3:
        tail = [l for l in lines[-3:] if l not in picked]
        return "\n".join(picked + tail)
    return "\n".join(lines[-TAIL_LINES:])


def run_check(root: Path, check: dict) -> tuple:
    """(status, output, seconds) with status "ok", "fail" or "timeout". `retry`: re-run a failure N times."""
    timeout = int(check.get("timeout", 300))
    start = time.time()
    for attempt in range(int(check.get("retry", 0)) + 1):
        try:
            res = subprocess.run(check["run"], shell=True, cwd=root, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "timeout", f"timed out after {timeout}s", time.time() - start
        if res.returncode == 0:
            return "ok", "", time.time() - start
    return "fail", summarize(res.stdout + "\n" + res.stderr), time.time() - start


def main() -> None:
    data = read_hook_input()
    cfg = config().get("stop", {})
    if not cfg.get("enabled", True):
        return
    root = repo_root()
    sid = data.get("session_id") or "default"
    STATE.mkdir(parents=True, exist_ok=True)
    base_file = STATE / f"{sid}.base"
    base = base_file.read_text().strip() if base_file.exists() else git(["rev-parse", "HEAD"], root).strip()

    files = changed_files(root, base)
    checks = [c for c in cfg.get("checks", []) if any(matches(f, c.get("when", ["**"])) for f in files)]
    if not checks:
        return
    watched = [f for f in files if any(matches(f, c.get("when", ["**"])) for c in checks)]
    fp = fingerprint(root, base, watched, checks)
    green, red = STATE / f"{sid}.green", STATE / f"{sid}.red"
    if green.exists() and green.read_text() == fp:
        return
    if red.exists() and red.read_text() == fp:
        return  # failure already reported and nothing changed since: let Claude stop and report

    # One check run at a time across sessions: parallel suites freeze laptops and share DBs.
    with open(STATE / "run.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        failures, kinds = [], set()
        for check in checks:
            status, out, secs = run_check(root, check)
            if status == "ok":
                continue
            name = check.get("name", check["run"])
            if status == "timeout":
                kinds.add("timeout")
                failures.append(f"### `{name}` timed out after {secs:.0f}s with no result: `{check['run']}`")
            else:
                kinds.add(check.get("kind", "tests"))
                failures.append(f"### `{name}` failed ({secs:.0f}s): `{check['run']}`\n{out}")
            if check.get("stop_on_fail", True):
                break

    if not failures:
        green.write_text(fp)
        red.unlink(missing_ok=True)
        return
    red.write_text(fp)
    advice = []
    if "tests" in kinds:
        advice.append("Fix the code, not the test. Do not edit, skip, xfail or delete a test to get green. "
                      "If the failing test has nothing to do with your change (a flaky or already-broken test), say so "
                      "with the evidence instead of working around it.")
    if kinds - {"tests", "timeout"}:
        advice.append("Fix the code so the check passes; don't silence the check.")
    if "timeout" in kinds:
        advice.append("A timeout is not a test result: the machine may be busy, or this was a cold full run "
                      "(e.g. no affected-tests baseline yet). Say so rather than guessing at a fix.")
    reason = (
        "Stop check failed for the files you changed.\n\n" + "\n\n".join(failures) + "\n\n"
        + " ".join(advice) + " If you believe a check is wrong, or you cannot fix this, stop and say so plainly "
        "with the evidence: stopping again without further changes is allowed."
    )
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
