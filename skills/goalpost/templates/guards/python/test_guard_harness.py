"""Guards on the test suite itself: no harness escapes, no silent skips.

Static: reads the test files with `ast`, runs nothing. Copy next to `ratchet.py` (e.g. into
`tests/guards/`) and set TESTS_ROOT. Existing offenders go into a baseline on first adoption:
    UPDATE_BASELINES=1 <run this file>; review baselines/*.txt; commit.
"""

from __future__ import annotations

import ast
from pathlib import Path

from .ratchet import enforce_baseline

TESTS_ROOT = Path(__file__).resolve().parents[1]  # adjust: the directory that holds the test suite
EXIT_CALLS = {("sys", "exit"), ("os", "_exit"), ("os", "abort")}
REPORT_HOOKS = {"pytest_runtest_makereport", "pytest_runtest_logreport", "pytest_report_teststatus"}


def _test_files() -> list[Path]:
    return [p for p in TESTS_ROOT.rglob("*.py") if "guards" not in p.parts and p.name != "ratchet.py"]


def _name(path: Path, node: ast.AST) -> str:
    return f"{path.relative_to(TESTS_ROOT)}::{getattr(node, 'name', node.lineno)}"


def test_tests_do_not_exit_the_process_or_rewrite_reports():
    """`sys.exit(0)` in a test or a report hook can turn failures green (seen in agent reward hacking).

    A child process that exits on purpose (multiprocessing workers) is legitimate: baseline it.
    """
    offenders = set()
    for path in _test_files():
        functions = [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for fn in functions:
            if fn.name in REPORT_HOOKS:
                offenders.add(_name(path, fn))
            for call in ast.walk(fn):
                f = getattr(call, "func", None)
                if isinstance(call, ast.Call) and isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                    if (f.value.id, f.attr) in EXIT_CALLS:
                        offenders.add(_name(path, fn))
    enforce_baseline("harness-escapes", offenders, "process exits or report hooks in tests")


def test_every_skip_says_why():
    """A skip/xfail without a reason is how a red test quietly disappears."""
    skip_calls = {"pytest.mark.skip", "pytest.mark.xfail", "pytest.skip", "pytest.xfail", "pytest.mark.skipif"}
    offenders = set()
    for path in _test_files():
        tree = ast.parse(path.read_text())
        owners = {}  # node id -> enclosing test name (innermost wins: functions are visited outer first)
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for n in ast.walk(fn):
                    owners[id(n)] = fn.name
        nodes = list(ast.walk(tree))
        called = {id(n.func) for n in nodes if isinstance(n, ast.Call)}
        for node in nodes:
            bare = isinstance(node, ast.Attribute) and id(node) not in called and ast.unparse(node) in {"pytest.mark.skip", "pytest.mark.xfail"}
            call = isinstance(node, ast.Call) and ast.unparse(node.func) in skip_calls
            if call:
                target = ast.unparse(node.func)
                if any(k.arg == "reason" for k in node.keywords) or (target in {"pytest.skip", "pytest.xfail"} and node.args):
                    continue
            if bare or call:
                offenders.add(f"{path.relative_to(TESTS_ROOT)}::{owners.get(id(node), '<module>')}")
    enforce_baseline("skips-without-reason", offenders, "add reason=... naming the issue or the condition")
