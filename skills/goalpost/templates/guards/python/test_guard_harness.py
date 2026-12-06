"""Guards on the test suite itself: no harness escapes, no silent skips.

Static: reads the test files with `ast`, runs nothing. Copy next to `ratchet.py` (e.g. into
`tests/guards/`) and set REPO and TESTS_ROOTS: every directory whose tests your run collects or
inherits (the app's tests, a shared core's tests, the package holding inherited `Base…Tests`).
Existing offenders go into a baseline on first adoption:
    UPDATE_BASELINES=1 <run this file>; review baselines/*.txt; commit.
With zero offenders there is nothing to commit: a missing baseline file means "no exceptions".
"""

from __future__ import annotations

import ast
from pathlib import Path

from .ratchet import enforce_baseline

REPO = Path(__file__).resolve().parents[2]  # adjust: the repository root
TESTS_ROOTS = (  # adjust: every directory with tests this suite collects or inherits
    REPO / "tests",
)
SKIP_DIRS = {"guards", "_archived", "__pycache__"}
EXIT_CALLS = {("sys", "exit"), ("os", "_exit"), ("os", "abort")}
REPORT_HOOKS = {"pytest_runtest_makereport", "pytest_runtest_logreport", "pytest_report_teststatus"}
SKIP_CALLS = {"pytest.mark.skip", "pytest.mark.xfail", "pytest.skip", "pytest.xfail", "pytest.mark.skipif"}
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _test_files() -> list[Path]:
    files = [p for root in TESTS_ROOTS for p in root.rglob("*.py")]
    assert files, f"no test files under {TESTS_ROOTS}: fix REPO / TESTS_ROOTS"
    return [p for p in files if not SKIP_DIRS.intersection(p.parts)]


def _id(path: Path, name: str) -> str:
    return f"{path.relative_to(REPO)}::{name}"


def _walk_with_owner(tree: ast.AST):
    """Yield (node, innermost enclosing function/class name) in one pass."""
    stack = [(tree, "<module>")]
    while stack:
        node, owner = stack.pop()
        yield node, owner
        inner = node.name if isinstance(node, (*FUNCS, ast.ClassDef)) else owner
        stack.extend((child, inner) for child in ast.iter_child_nodes(node))


def test_tests_do_not_exit_the_process_or_rewrite_reports():
    """`sys.exit(0)` in a test or a report hook can turn failures green (seen in agent reward hacking).

    A child process that exits on purpose (multiprocessing workers) is legitimate: baseline it.
    """
    offenders = set()
    for path in _test_files():
        for node, owner in _walk_with_owner(ast.parse(path.read_text())):
            if isinstance(node, FUNCS) and node.name in REPORT_HOOKS:
                offenders.add(_id(path, node.name))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                if (node.func.value.id, node.func.attr) in EXIT_CALLS:
                    offenders.add(_id(path, owner))
    enforce_baseline("harness-escapes", offenders, "process exits or report hooks in tests")


def test_every_skip_says_why():
    """A skip/xfail without a reason is how a red test quietly disappears."""
    offenders = set()
    for path in _test_files():
        text = path.read_text()
        if "skip" not in text and "xfail" not in text:
            continue
        tree = ast.parse(text)
        called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        for node, owner in _walk_with_owner(tree):
            if isinstance(node, ast.Attribute) and node.attr in {"skip", "xfail"} and id(node) not in called:
                if ast.unparse(node) in {"pytest.mark.skip", "pytest.mark.xfail"}:
                    offenders.add(_id(path, owner))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"skip", "xfail", "skipif"}:
                target = ast.unparse(node.func)
                if target not in SKIP_CALLS:
                    continue
                if any(k.arg == "reason" for k in node.keywords) or (target in {"pytest.skip", "pytest.xfail"} and node.args):
                    continue
                offenders.add(_id(path, owner))
    enforce_baseline("skips-without-reason", offenders, "add reason=... naming the issue or the condition")
