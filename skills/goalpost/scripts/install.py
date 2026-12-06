#!/usr/bin/env python3
"""Install (or update, or remove) the goalpost kit in a repository.

    python3 -I install.py REPO --config CONFIG.json [--ci] [--dry-run]
    python3 -I install.py REPO --uninstall [--dry-run]

What it writes:
  REPO/.claude/goalpost/      kit scripts + config.json + .gitignore (state/, lock.json)
  REPO/.claude/settings.json    SessionStart, Stop, PreToolUse (lock), PostToolUse (edit watch) hooks,
                                merged next to existing hooks; ours are recognised by the kit path
  REPO/.github/workflows/<--ci-name>          with --ci (default test-integrity.yml; not overwritten if present, unless --force)

CONFIG.json shape (see references/harden.md):
  {"tests": [globs], "test_config": [globs],
   "base": "dev",                                  # optional: the branch PRs target (local integrity runs)
   "stop": {"enabled": true, "checks": [{"name", "when": [globs], "run": "cmd", "timeout": 300,
                                         "kind": "tests" | "typecheck" | ..., "retry": 0}]}}
Re-running is idempotent. Without --config an existing config.json is kept.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_SRC = HERE.parent / "templates" / "kit"
CI_SRC = HERE.parent / "templates" / "ci" / "test-integrity.yml"
KIT_REL = ".claude/goalpost"
KIT_FILES = ["common.py", "session.py", "stop.py", "lock.py", "edit_watch.py", "integrity.py"]
PY = 'python3 -I "$CLAUDE_PROJECT_DIR/.claude/goalpost/{}"'


def our_hooks(stop_timeout: int) -> dict:
    return {
        "SessionStart": {"matcher": "startup|resume|clear|compact", "command": PY.format("session.py"), "timeout": 10},
        "Stop": {"matcher": None, "command": PY.format("stop.py"), "timeout": stop_timeout},
        "PreToolUse": {"matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash", "command": PY.format("lock.py") + " --hook", "timeout": 10},
        "PostToolUse": {"matcher": "Edit|Write|MultiEdit", "command": PY.format("edit_watch.py"), "timeout": 30},
    }


def strip_ours(settings: dict) -> dict:
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        kept = []
        for entry in hooks[event]:
            entry_hooks = [h for h in entry.get("hooks", []) if KIT_REL not in h.get("command", "")]
            if entry_hooks:
                kept.append({**entry, "hooks": entry_hooks})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def merge_ours(settings: dict, stop_timeout: int) -> dict:
    settings = strip_ours(settings)
    hooks = settings.setdefault("hooks", {})
    for event, h in our_hooks(stop_timeout).items():
        entry = {"hooks": [{"type": "command", "command": h["command"], "timeout": h["timeout"]}]}
        if h["matcher"]:
            entry = {"matcher": h["matcher"], **entry}
        hooks.setdefault(event, []).append(entry)
    return settings


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--config", help="path to a config JSON (or inline JSON)")
    ap.add_argument("--ci", action="store_true", help="add the GitHub Actions integrity workflow")
    ap.add_argument("--ci-name", default="test-integrity.yml", help="workflow file name (follow the repo's naming)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing CI workflow")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    repo = Path(a.repo).resolve()
    if not (repo / ".git").exists():
        sys.exit(f"{repo} is not a git repository root")
    kit = repo / KIT_REL
    settings_path = repo / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    actions = []

    if a.uninstall:
        new = strip_ours(json.loads(json.dumps(settings)))
        actions.append(f"remove goalpost hooks from {settings_path.relative_to(repo)}")
        if kit.exists():
            actions.append(f"delete {KIT_REL}/")
        print("\n".join(f"- {x}" for x in actions))
        if not a.dry_run:
            settings_path.write_text(json.dumps(new, indent=2) + "\n")
            shutil.rmtree(kit, ignore_errors=True)
        return

    if a.config:
        src = Path(a.config)
        cfg = json.loads(src.read_text() if src.exists() else a.config)
    elif (kit / "config.json").exists():
        cfg = json.loads((kit / "config.json").read_text())
    else:
        sys.exit("--config is required for a first install")
    for key in ("tests", "test_config", "stop"):
        if key not in cfg:
            sys.exit(f"config is missing '{key}'")
    stop_timeout = min(600, 30 + sum(int(c.get("timeout", 300)) * (1 + int(c.get("retry", 0))) for c in cfg["stop"].get("checks", [])))

    actions.append(f"write {KIT_REL}/{{{','.join(KIT_FILES)}}}, config.json, .gitignore")
    new_settings = merge_ours(json.loads(json.dumps(settings)), stop_timeout)
    actions.append(f"merge hooks into .claude/settings.json (SessionStart, Stop timeout {stop_timeout}s, PreToolUse lock, PostToolUse edit watch)")
    ci_dst = repo / ".github" / "workflows" / a.ci_name
    if a.ci:
        actions.append(("overwrite " if ci_dst.exists() and a.force else "keep existing " if ci_dst.exists() else "write ") + str(ci_dst.relative_to(repo)))
    print("\n".join(f"- {x}" for x in actions))
    print("\nhooks after the merge (existing ones are kept, in order):")
    for event, entries in new_settings.get("hooks", {}).items():
        for e in entries:
            for h in e.get("hooks", []):
                mark = "goalpost" if KIT_REL in h.get("command", "") else "existing"
                print(f"  {event:<13} {e.get('matcher') or '—':<40} {h.get('command', '')[:70]}  ({mark})")
    print("\nconfig.json:\n" + json.dumps(cfg, indent=2))
    if a.dry_run:
        return

    kit.mkdir(parents=True, exist_ok=True)
    for f in KIT_FILES:
        shutil.copy2(KIT_SRC / f, kit / f)
    (kit / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    (kit / ".gitignore").write_text("state/\nlock.json\n__pycache__/\n")
    settings_path.parent.mkdir(exist_ok=True)
    settings_path.write_text(json.dumps(new_settings, indent=2) + "\n")
    if a.ci and (not ci_dst.exists() or a.force):
        ci_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CI_SRC, ci_dst)


if __name__ == "__main__":
    main()
