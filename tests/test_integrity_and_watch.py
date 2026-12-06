import json

from conftest import git, hook, run_py, write


def integrity(kit, *args):
    return run_py(kit / "integrity.py", *args, repo=kit.parent.parent)


def test_clean_tree_passes(kit):
    res = integrity(kit)
    assert res.returncode == 0 and "Nothing weakened" in res.stdout


def test_removed_assertion_needs_a_human(kit):
    repo = kit.parent.parent
    write(repo, "tests/test_calc.py", "from calc import add\n\n\ndef test_add():\n    add(1, 2)\n")
    res = integrity(kit)
    assert res.returncode == 1 and "removed 1 assertion" in res.stdout
    assert integrity(kit, "--allow").returncode == 0


def test_new_skip_and_test_config_are_flagged(kit):
    repo = kit.parent.parent
    write(repo, "tests/test_more.py", "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_x():\n    assert True\n")
    write(repo, "pytest.ini", "[pytest]\n")
    res = integrity(kit)
    assert res.returncode == 1
    assert "skip" in res.stdout and "test configuration changed" in res.stdout
    assert "Per-file drops" not in res.stdout  # nothing dropped: no "moved tests" note


def test_deleted_test_file_is_flagged(kit):
    repo = kit.parent.parent
    (repo / "tests/test_calc.py").unlink()
    res = integrity(kit)
    assert res.returncode == 1 and "test file deleted" in res.stdout


def test_base_comes_from_config(kit):
    repo = kit.parent.parent
    git(repo, "checkout", "-qb", "dev")
    write(repo, "tests/test_calc.py", "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\ndef test_add_zero():\n    assert add(0, 0) == 0\n")
    git(repo, "commit", "-qam", "more tests on dev")
    git(repo, "checkout", "-qb", "feature")
    cfg = json.loads((kit / "config.json").read_text())
    cfg["base"] = "dev"
    (kit / "config.json").write_text(json.dumps(cfg))
    res = integrity(kit)
    assert "tests 0 → 0" in res.stdout  # compared with dev, not main (main would show 1 → 2)


def test_edit_watch_notes_a_weakening_edit(kit):
    repo = kit.parent.parent
    out = hook(kit, "edit_watch.py", {"tool_name": "Edit", "tool_input": {
        "file_path": str(repo / "tests/test_calc.py"),
        "old_string": "def test_add():\n    assert add(1, 2) == 3",
        "new_string": "@pytest.mark.skip\ndef test_add():\n    pass"}})
    msg = out["hookSpecificOutput"]["additionalContext"]
    assert "removed 1 assertion" in msg and "skip" in msg


def test_edit_watch_ignores_source_files(kit):
    repo = kit.parent.parent
    assert hook(kit, "edit_watch.py", {"tool_name": "Edit", "tool_input": {
        "file_path": str(repo / "src/calc.py"), "old_string": "assert x", "new_string": ""}}) is None
