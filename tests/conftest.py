"""Fixtures: throwaway git repos with the kit installed. Nothing here touches a real repo."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "goalpost"
INSTALL = SKILL / "scripts" / "install.py"
AUDIT = SKILL / "scripts" / "audit.py"

CONFIG = {
    "base": "main",
    "tests": ["tests/**", "**/test_*.py"],
    "test_config": ["**/pytest.ini"],
    "stop": {"enabled": True, "checks": [
        {"name": "calc", "when": ["src/**/*.py"], "run": f"{sys.executable} -B -c \"import sys; sys.path.insert(0, 'src'); from calc import add; assert add(1, 2) == 3, 'add is broken'\"", "timeout": 30},
    ]},
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def write(repo: Path, rel: str, text: str) -> Path:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def run_py(script: Path | str, *args: str, repo: Path | None = None, stdin: str = "", check: bool = False) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if repo is not None:
        env["CLAUDE_PROJECT_DIR"] = str(repo)
    return subprocess.run([sys.executable, "-I", str(script), *args], input=stdin, capture_output=True, text=True,
                          env=env, cwd=repo, check=check)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "demo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.test")
    git(r, "config", "user.name", "t")
    write(r, "src/calc.py", "def add(a, b):\n    return a + b\n")
    write(r, "tests/test_calc.py", "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    return r


@pytest.fixture
def kit(repo: Path, tmp_path: Path) -> Path:
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(CONFIG))
    run_py(INSTALL, str(repo), "--config", str(cfg), check=True)
    run_py(repo / ".claude/goalpost/session.py", repo=repo, stdin=json.dumps({"session_id": "t", "source": "startup"}), check=True)
    return repo / ".claude" / "goalpost"


def hook(kit: Path, script: str, payload: dict, *args: str) -> dict | None:
    res = run_py(kit / script, *args, repo=kit.parent.parent, stdin=json.dumps(payload))
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout) if res.stdout.strip() else None
