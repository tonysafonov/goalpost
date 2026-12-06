"""The guard templates work when copied into a repo: they pass on clean tests and catch offenders."""

import shutil
import subprocess
import sys
from pathlib import Path

from conftest import SKILL, write

TEMPLATES = SKILL / "templates" / "guards" / "python"


def setup_guards(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    guards = repo / "tests" / "guards"
    guards.mkdir(parents=True)
    (repo / "tests" / "__init__.py").write_text("")
    (guards / "__init__.py").write_text("")
    for f in ("ratchet.py", "test_guard_harness.py"):
        shutil.copy(TEMPLATES / f, guards / f)
    write(repo, "tests/test_ok.py", "import pytest\n\n\n@pytest.mark.skip(reason='issue 1')\ndef test_a():\n    assert 1\n")
    return repo


def pytest_run(repo: Path):
    return subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/guards"],
                          cwd=repo, capture_output=True, text=True)


def test_clean_suite_passes(tmp_path):
    res = pytest_run(setup_guards(tmp_path))
    assert res.returncode == 0, res.stdout + res.stderr


def test_offenders_fail_and_baseline_grandfathers_them(tmp_path):
    repo = setup_guards(tmp_path)
    write(repo, "tests/test_bad.py", "import sys\nimport pytest\n\n\n@pytest.mark.skip\ndef test_skip():\n    assert 1\n\n\ndef test_exit():\n    sys.exit(0)\n")
    res = pytest_run(repo)
    assert res.returncode == 1
    assert "tests/test_bad.py::test_exit" in res.stdout and "tests/test_bad.py::test_skip" in res.stdout
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/guards"], cwd=repo,
                   env={"UPDATE_BASELINES": "1", "PATH": ""}, capture_output=True)
    assert pytest_run(repo).returncode == 0
    (repo / "tests/test_bad.py").unlink()
    res = pytest_run(repo)  # fixed offenders must leave the baseline
    assert res.returncode == 1 and "the baseline only shrinks" in res.stdout
