import importlib.util
import json
import sys

from conftest import hook, write

S = {"session_id": "t"}


def stop(kit):
    return hook(kit, "stop.py", S)


def set_checks(kit, checks):
    cfg = json.loads((kit / "config.json").read_text())
    cfg["stop"]["checks"] = checks
    (kit / "config.json").write_text(json.dumps(cfg))


def test_no_changes_means_no_run(kit):
    assert stop(kit) is None


def test_red_blocks_then_a_second_stop_is_allowed(kit):
    repo = kit.parent.parent
    write(repo, "src/calc.py", "def add(a, b):\n    return a - b\n")
    out = stop(kit)
    assert out["decision"] == "block"
    assert "add is broken" in out["reason"] and "Fix the code, not the test" in out["reason"]
    assert stop(kit) is None  # same tree: the "a human should look" exit


def test_green_change_is_cached(kit):
    repo = kit.parent.parent
    write(repo, "src/calc.py", "def add(a, b):\n    _probe = 1\n    return a + b\n")
    assert stop(kit) is None
    assert (kit / "state/t.green").exists()
    assert stop(kit) is None


def test_unwatched_change_runs_nothing(kit):
    repo = kit.parent.parent
    set_checks(kit, [{"name": "never", "when": ["src/**/*.py"], "run": "false"}])
    write(repo, "README.md", "docs\n")
    assert stop(kit) is None


def test_timeout_is_reported_as_no_result(kit):
    repo = kit.parent.parent
    set_checks(kit, [{"name": "slow", "when": ["src/**"], "run": f"{sys.executable} -c 'import time; time.sleep(5)'", "timeout": 1}])
    write(repo, "src/calc.py", "def add(a, b):\n    return b + a\n")
    out = stop(kit)
    assert "timed out" in out["reason"] and "not a test result" in out["reason"]
    assert "Fix the code, not the test" not in out["reason"]


def test_typecheck_kind_gets_its_own_advice(kit):
    repo = kit.parent.parent
    set_checks(kit, [{"name": "types", "when": ["src/**"], "run": "echo 'x.ts(1,2): error TS2322: nope' && false", "kind": "typecheck"}])
    write(repo, "src/calc.py", "def add(a, b):\n    return b + a\n")
    out = stop(kit)
    assert "error TS2322" in out["reason"] and "don't silence the check" in out["reason"]
    assert "Fix the code, not the test" not in out["reason"]


def test_retry_lets_a_flaky_check_pass(kit, tmp_path):
    repo = kit.parent.parent
    counter = tmp_path / "n"
    flaky = f"{sys.executable} -c \"import pathlib,sys; p=pathlib.Path('{counter}'); n=int(p.read_text() or 0) if p.exists() else 0; p.write_text(str(n+1)); sys.exit(0 if n else 1)\""
    set_checks(kit, [{"name": "flaky", "when": ["src/**"], "run": flaky, "retry": 1}])
    write(repo, "src/calc.py", "def add(a, b):\n    return b + a\n")
    assert stop(kit) is None
    assert counter.read_text() == "2"


def load_stop(kit):
    spec = importlib.util.spec_from_file_location("stop_mod", kit / "stop.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(kit))
    spec.loader.exec_module(mod)
    return mod


def test_summary_strips_ansi_and_keeps_the_failure(kit):
    mod = load_stop(kit)
    noise = [f"\x1b[32mINFO testcontainers line {i}\x1b[0m" for i in range(60)]
    out = "\n".join(noise[:30] + [
        "E       assert 500 == 300",
        "E        +  where 500 = resp.status_code",
    ] + noise[30:] + [
        "=========================== short test summary info ============================",
        "FAILED tests/test_refunds.py::test_partial_refund - assert 500 == 300",
        "1 failed, 12 passed in 3.1s",
    ])
    s = mod.summarize(out)
    assert "\x1b[" not in s
    assert "E       assert 500 == 300" in s and "FAILED tests/test_refunds.py" in s
    assert "testcontainers line" not in s
