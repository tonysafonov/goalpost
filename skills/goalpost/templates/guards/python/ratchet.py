"""Ratchet baselines for guard tests: adopt a rule today in a repo that already breaks it.

A guard computes its offenders (strings like "path/to/file.py::name") and calls
`enforce_baseline("guard-name", offenders)`. Offenders listed in `baselines/<guard-name>.txt`
are grandfathered. The test fails when:
  - a new offender appears (fix it, or justify it in review and add it to the file), or
  - a listed offender is gone (delete the line: the baseline only shrinks).

Regenerate a baseline on purpose with `UPDATE_BASELINES=1` (then review the diff).
Pattern from PostHog's repo_invariants and dify's import-linter config.
"""

from __future__ import annotations

import os
from pathlib import Path

BASELINES = Path(__file__).resolve().parent / "baselines"


def enforce_baseline(name: str, offenders: set[str] | list[str], explain: str = "") -> None:
    offenders = set(offenders)
    path = BASELINES / f"{name}.txt"
    if os.environ.get("UPDATE_BASELINES"):
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(f"{o}\n" for o in sorted(offenders)))
        return
    known = {line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")} if path.exists() else set()
    new, fixed = sorted(offenders - known), sorted(known - offenders)
    problems = []
    if new:
        problems.append(f"New offenders of `{name}`" + (f" ({explain})" if explain else "") + ":\n  " + "\n  ".join(new))
    if fixed:
        problems.append(f"Fixed offenders still listed in {path.name}; delete these lines (the baseline only shrinks):\n  " + "\n  ".join(fixed))
    assert not problems, "\n\n".join(problems)
