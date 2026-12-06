#!/usr/bin/env python3
"""Test-integrity check: did this change weaken the test suite?

    python3 .claude/goalpost/integrity.py                  # merge-base with config "base" (else origin/main, main) vs working tree
    python3 .claude/goalpost/integrity.py --base dev       # a different base
    python3 .claude/goalpost/integrity.py --base A --head B
    python3 .claude/goalpost/integrity.py --allow          # report only, exit 0 (a human approved the change)

Flags, per test file (config "tests"): deleted test files, fewer test functions, fewer assertions,
new skip/xfail/todo markers, any `.only`, new process exits / report hooks; and any change to a
test-config file (config "test_config"). Exit 1 when something is flagged, so CI asks a human.
Counts are regex-based: a refactor that moves asserts into a helper shows up as "fewer asserts",
which is the point: a person should look.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import config, describe_delta, git, is_test_source, matches, repo_root, stats  # noqa: E402

ZERO = {"tests": 0, "asserts": 0, "skips": 0, "only": 0, "escapes": 0}


def default_base(root: Path, preferred: str = "") -> str:
    refs = [f"origin/{preferred}", preferred] if preferred else []
    for ref in refs + ["origin/main", "main", "origin/master", "master"]:
        mb = git(["merge-base", "HEAD", ref], root).strip()
        if mb:
            return mb
    return "HEAD"


def content(root: Path, ref: str | None, rel: str) -> str | None:
    if ref is None:
        p = root / rel
        return p.read_text(errors="replace") if p.is_file() else None
    return git(["show", f"{ref}:{rel}"], root) or None  # missing path and empty file both count as no tests


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base")
    ap.add_argument("--head", help="ref to compare; default: the working tree")
    ap.add_argument("--allow", action="store_true", help="print the report but exit 0")
    a = ap.parse_args()
    root = repo_root()
    cfg = config()
    tests, test_cfg = cfg.get("tests", []), cfg.get("test_config", [])
    base = a.base or default_base(root, cfg.get("base", ""))

    diff_args = ["diff", "--name-status", "-M", base] + ([a.head] if a.head else [])
    changed = []
    for line in git(diff_args, root).splitlines():
        parts = line.split("\t")
        status, paths = parts[0], parts[1:]
        changed.append((status[0], paths[0], paths[-1]))
    if not a.head:
        for line in git(["ls-files", "--others", "--exclude-standard"], root).splitlines():
            changed.append(("A", line, line))

    findings, totals_before, totals_after, dropped = [], dict(ZERO), dict(ZERO), False
    for status, old, new in changed:
        if matches(new, test_cfg) or matches(old, test_cfg):
            findings.append(f"- `{new}`: test configuration changed ({status})")
            continue
        if not (is_test_source(old, tests) or is_test_source(new, tests)):
            continue
        before_text = content(root, base, old) if status != "A" else None
        after_text = None if status == "D" else content(root, a.head, new)
        before = stats(before_text, old) if before_text else dict(ZERO)
        after = stats(after_text, new) if after_text else dict(ZERO)
        for k in ZERO:
            totals_before[k] += before[k]
            totals_after[k] += after[k]
        if status == "D":
            findings.append(f"- `{old}`: test file deleted ({before['tests']} tests, {before['asserts']} assertions)")
            continue
        notes = describe_delta(before, after)
        dropped |= any(n.startswith("removed") for n in notes)
        if after["only"]:
            notes.append(f"contains {after['only']} `.only`")
        if notes:
            findings.append(f"- `{new}`: " + "; ".join(dict.fromkeys(notes)))

    head_label = a.head or "working tree"
    print(f"## Test integrity: `{base[:12]}` → {head_label}\n")
    print(f"Changed test files: tests {totals_before['tests']} → {totals_after['tests']}, "
          f"assertions {totals_before['asserts']} → {totals_after['asserts']}, "
          f"skips {totals_before['skips']} → {totals_after['skips']}\n")
    if not findings:
        print("Nothing weakened.")
        return
    print("Needs a human look:\n" + "\n".join(findings))
    if dropped and totals_after["tests"] >= totals_before["tests"] and totals_after["asserts"] >= totals_before["asserts"]:
        print(f"\nNet across changed files: tests +{totals_after['tests'] - totals_before['tests']}, "
              f"assertions +{totals_after['asserts'] - totals_before['asserts']}. Per-file drops may be tests "
              "moved elsewhere; check that each moved test still exists.")
    print("\nIf these changes are intended (behaviour changed, redundant test removed), approve them "
          "explicitly: in CI add the `tests-changed-ok` label; locally re-run with --allow.")
    sys.exit(0 if a.allow else 1)


if __name__ == "__main__":
    main()
