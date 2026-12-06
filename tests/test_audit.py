import json

from conftest import AUDIT, git, run_py, write

PYPROJECT = """[project]
name = "app"
dependencies = ["fastapi"]

[dependency-groups]
dev = ["pytest", "pytest-xdist", "pytest-testmon", "freezegun"]

[tool.pytest.ini_options]
addopts = ["--strict-markers", "-n", "2"]
testpaths = ["src/app/tests", "../core/tests"]
markers = [
  "contract: through the interface",
  "business_logic: services directly",
  "regression: a real bug",
  "slow: slow",
]

# [tool.coverage.run]
# omit = ["tests/*"]
"""


def audit(repo, *args):
    res = run_py(AUDIT, str(repo), "--json", *args, check=True)
    return json.loads(res.stdout)


def py_repo(repo):
    write(repo, "app/pyproject.toml", PYPROJECT)
    write(repo, "app/src/app/__init__.py", "")
    write(repo, "app/src/app/services.py", "def pay():\n    return 1\n")
    write(repo, "core/testing/contracts.py",
          "import pytest\n\n\nclass BaseHealthTests:\n    @pytest.mark.contract\n    def test_health(self, client):\n        assert client\n\n\n"
          "class BaseAuthTests:\n    def test_login(self, client):\n        assert client\n")
    write(repo, "app/src/app/tests/__init__.py", "")
    write(repo, "app/src/app/tests/test_health.py",
          "from core.testing.contracts import BaseHealthTests\n\n\nclass TestHealth(BaseHealthTests):\n    pass\n")
    write(repo, "app/src/app/tests/test_pay.py",
          "import pytest\nfrom app.services import pay\nfrom app import services\n\n\n"
          "@pytest.mark.business_logic\ndef test_pay(monkeypatch):\n    monkeypatch.setattr(services, 'pay', lambda: 2)\n    assert pay() == 1\n\n\n"
          "def test_unmarked():\n    assert True\n\n\n"
          "@pytest.mark.contract\nclass TestApi:\n    def test_a(self):\n        assert 1\n")
    write(repo, "app/src/app/tests/test_dead.py",
          "import pytest\n\npytestmark = pytest.mark.skip(reason='needs redis')\n\n\ndef test_x():\n    assert 1\n")
    write(repo, "app/Makefile",
          "test-file:\n\tcd app && uv run pytest $(file) -q\n\ntest-quick:\n\tcd app && uv run pytest --testmon -n0\n")
    git(repo, "add", "-A")


def test_python_facts(repo):
    py_repo(repo)
    r = audit(repo, "--scope", "app")
    (p,) = [p for p in r["python"] if p["root"] == "app"]
    assert p["kind_markers"] == ["business_logic", "contract", "regression"]
    assert p["kind_counts"] == {"business_logic": 1, "contract": 1}
    assert p["unmarked_tests"] == 2  # test_unmarked + test_x in the skipped module (no kind marker)
    assert p["inherited_suites"] == 1
    assert p["module_skipped_files"] == ["app/src/app/tests/test_dead.py"]
    assert p["patch_internal"] == 1 and "services.pay" in p["patch_internal_top"]
    assert p["flags"]["xdist_in_addopts"] and not p["flags"]["coverage_config"]
    assert p["testpaths_outside_root"] == ["../core/tests"]


def test_base_suite_matrix(repo):
    py_repo(repo)
    bases = audit(repo)["base_suites"]
    assert bases["BaseHealthTests"]["subclassed_in"] == ["app/src/app/tests/test_health.py"]
    assert bases["BaseAuthTests"]["subclassed_in"] == []


def test_markdown_warnings(repo):
    py_repo(repo)
    md = run_py(AUDIT, str(repo), check=True).stdout
    assert "testmon blind spot" in md
    assert "`test-file`" in md.split("xdist in addopts")[1].splitlines()[0]  # test-file lacks -n0
    assert "never subclassed" in md


def test_ts_project(repo):
    write(repo, "web/package.json", json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^4"}, "dependencies": {"drizzle-orm": "1"}}))
    write(repo, "web/tests/a.test.ts", "import { it, expect } from 'vitest'\nit('x', () => { expect(1).toBe(1) })\nit.only('y', () => {})\n")
    git(repo, "add", "-A")
    (p,) = audit(repo)["node"]
    assert p["tests"] == 2 and p["only"] == 1 and p["orm"] == ["drizzle-orm"]


def test_repo_without_tests(tmp_path):
    r = tmp_path / "empty"
    r.mkdir()
    git(r, "init", "-q")
    write(r, "index.js", "console.log(1)\n")
    md = run_py(AUDIT, str(r), check=True).stdout
    assert "No test tooling found" in md
