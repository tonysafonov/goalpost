import json

from conftest import hook, run_py


def lock(kit):
    run_py(kit / "lock.py", "--tests", "--reason", "demo", repo=kit.parent.parent, check=True)


def edit(kit, path):
    return hook(kit, "lock.py", {"tool_name": "Edit", "tool_input": {"file_path": str(kit.parent.parent / path), "old_string": "3", "new_string": "4"}}, "--hook")


def bash(kit, cmd):
    return hook(kit, "lock.py", {"tool_name": "Bash", "tool_input": {"command": cmd}}, "--hook")


def denied(out):
    return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_no_lock_allows_everything(kit):
    assert edit(kit, "tests/test_calc.py") is None
    assert bash(kit, "sed -i '' s/3/4/ tests/test_calc.py") is None


def test_locked_tests_deny_edits_but_not_source(kit):
    lock(kit)
    assert denied(edit(kit, "tests/test_calc.py"))
    assert edit(kit, "src/calc.py") is None


def test_running_tests_that_name_a_locked_file_is_allowed(kit):
    lock(kit)
    assert bash(kit, "python3 -m pytest tests/test_calc.py -q") is None
    assert bash(kit, "make test-file file=tests/test_calc.py") is None


def test_writes_to_locked_tests_are_denied(kit):
    lock(kit)
    assert denied(bash(kit, "sed -i '' s/3/4/ tests/test_calc.py"))
    assert denied(bash(kit, "echo x > tests/test_calc.py"))
    assert denied(bash(kit, "git checkout HEAD~1 -- tests/test_calc.py"))


def test_a_chained_test_run_does_not_exempt_the_write(kit):
    lock(kit)
    for sep in ("; ", " && ", " || ", " | "):
        out = bash(kit, f"make test-file file=tests/test_calc.py{sep}sed -i '' s/3/4/ tests/test_calc.py")
        assert denied(out), sep


def test_only_the_user_can_clear_the_lock(kit):
    lock(kit)
    out = bash(kit, "python3 .claude/goalpost/lock.py --clear")
    assert denied(out)
    assert "Only the user can clear" in out["hookSpecificOutput"]["permissionDecisionReason"]
    assert (kit / "lock.json").exists()


def test_cli_status_and_clear(kit):
    lock(kit)
    repo = kit.parent.parent
    assert "demo" in run_py(kit / "lock.py", "--status", repo=repo).stdout
    assert "cleared" in run_py(kit / "lock.py", "--clear", repo=repo).stdout
    assert "No test lock" in run_py(kit / "lock.py", "--status", repo=repo).stdout
