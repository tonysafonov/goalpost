import json

from conftest import CONFIG, INSTALL, run_py, write


def settings(repo):
    return json.loads((repo / ".claude/settings.json").read_text())


def commands(repo):
    return [h["command"] for entries in settings(repo)["hooks"].values() for e in entries for h in e["hooks"]]


def test_dry_run_writes_nothing_and_shows_the_merged_hooks(repo, tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps(CONFIG))
    res = run_py(INSTALL, str(repo), "--config", str(cfg), "--ci", "--dry-run", check=True)
    assert "hooks after the merge" in res.stdout and "(goalpost)" in res.stdout
    assert not (repo / ".claude").exists() and not (repo / ".github").exists()


def test_install_keeps_foreign_hooks_and_is_idempotent(repo, tmp_path):
    write(repo, ".claude/settings.json", json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard.sh"}]}]}}))
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps(CONFIG))
    for _ in range(2):
        run_py(INSTALL, str(repo), "--config", str(cfg), check=True)
    cmds = commands(repo)
    assert "guard.sh" in cmds
    assert sum("goalpost/stop.py" in c for c in cmds) == 1
    assert sum("goalpost/lock.py" in c for c in cmds) == 1
    assert (repo / ".claude/goalpost/config.json").exists()


def test_update_without_config_keeps_the_config(kit, repo):
    (kit / "config.json").write_text(json.dumps({**CONFIG, "base": "dev"}))
    run_py(INSTALL, str(repo), check=True)
    assert json.loads((kit / "config.json").read_text())["base"] == "dev"


def test_ci_name_and_uninstall(repo, tmp_path):
    write(repo, ".claude/settings.json", json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}))
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps(CONFIG))
    run_py(INSTALL, str(repo), "--config", str(cfg), "--ci", "--ci-name", "repo-test-integrity.yml", check=True)
    assert (repo / ".github/workflows/repo-test-integrity.yml").exists()
    run_py(INSTALL, str(repo), "--uninstall", check=True)
    assert commands(repo) == ["mine.sh"]
    assert not (repo / ".claude/goalpost").exists()


def test_stop_timeout_accounts_for_retries(repo, tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({**CONFIG, "stop": {"checks": [{"name": "a", "when": ["**"], "run": "true", "timeout": 100, "retry": 1}]}}))
    run_py(INSTALL, str(repo), "--config", str(cfg), check=True)
    stop = [h for e in settings(repo)["hooks"]["Stop"] for h in e["hooks"]][0]
    assert stop["timeout"] == 230
