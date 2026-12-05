#!/usr/bin/env python3
"""Collect goalpost facts about a repository. Read-only, stdlib only, Python 3.10+.

    python3 -I audit.py [REPO] [--json] [--fixtures]

Prints a Markdown fact sheet (or JSON). It never runs the tests: timing and judgement are the
skill's job. Every number here is a heuristic over source text and the Python AST, so the
report says "signals", not "verdicts".
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

PY_TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")
TS_TEST_FILE = re.compile(r"(\.(test|spec)\.(c|m)?[jt]sx?$)|(/__tests__/[^/]+\.(c|m)?[jt]sx?$)")
SKIP_PARTS = {"node_modules", ".venv", "venv", "site-packages", "__pycache__", "dist", "build", ".next", ".turbo"}

PY_PLUGINS = [
    "pytest-xdist", "pytest-testmon", "pytest-randomly", "pytest-asyncio", "anyio", "testcontainers",
    "inline-snapshot", "dirty-equals", "syrupy", "vcrpy", "pytest-recording", "respx", "hypothesis",
    "schemathesis", "mutmut", "cosmic-ray", "freezegun", "time-machine", "polyfactory", "factory-boy",
    "import-linter", "pytest-alembic", "blockbuster", "pytest-cov", "coverage", "pytest-timeout",
]
TS_PLUGINS = [
    "vitest", "jest", "@playwright/test", "playwright", "@testing-library/react", "msw", "nock",
    "@pollyjs/core", "testcontainers", "@testcontainers/postgresql", "@electric-sql/pglite", "fast-check",
    "@stryker-mutator/core", "dependency-cruiser", "@vitest/coverage-v8", "happy-dom", "jsdom", "tsx",
]
DB_HINTS = {
    "testcontainers": r"testcontainers|PostgresContainer|PostgreSqlContainer",
    "create_all (no migrations)": r"\bcreate_all\b",
    "alembic referenced": r"alembic\.command|command\.upgrade|alembic upgrade|pytest_alembic",
    "drizzle migrator referenced": r"drizzle-orm/[\w-]+/migrator|\bmigrate\(",
    "pglite": r"pglite|PGlite",
    "sqlite": r"sqlite",
    "duckdb": r"duckdb",
    "rollback per test": r"\.rollback\(|begin_nested|SAVEPOINT|savepoint",
    "template database": r"TEMPLATE\s",
    "docker compose": r"docker[- ]compose",
}


GUARD_HINT = r"ast\.(parse|walk)\(|\bapp\.routes\b|\.routes\b.*APIRoute|lint-imports|importlinter|inspect\.getsource|WorkerSettings\.functions|find_enqueue_mismatches|dependency_scopes|iter_api_routes"


def frontmatter_paths(fm: str) -> list[str]:
    """`paths:` from YAML frontmatter, as an inline list or a block list."""
    m = re.search(r"^paths:[ \t]*(.*)$", fm, re.M)
    if not m:
        return []
    if m.group(1).strip():
        inline = m.group(1).strip().strip("[]")
        items, depth, cur = [], 0, ""
        for ch in inline:
            depth += ch == "{"
            depth -= ch == "}"
            if ch == "," and depth == 0:
                items.append(cur)
                cur = ""
            else:
                cur += ch
        items.append(cur)
    else:
        items = []
        for line in fm[m.end():].splitlines()[1:] if fm[m.end():].startswith("\n") else fm[m.end():].splitlines():
            lm = re.match(r"^\s*-\s*(.+)$", line)
            if lm:
                items.append(lm.group(1))
            elif line.strip() and not line.startswith((" ", "\t")):
                break
    return [i.strip().strip("'\"") for i in items if i.strip()]


def sh(args: list[str], cwd: Path) -> str:
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def list_files(root: Path) -> list[str]:
    out = sh(["git", "ls-files", "-co", "--exclude-standard"], root)
    files = out.splitlines() if out else [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()]
    return [f for f in files if not SKIP_PARTS.intersection(f.split("/")) and "/.claude/worktrees/" not in f"/{f}"]


def read(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(errors="replace")
    except OSError:
        return ""


def ini_section(text: str, header: str) -> str | None:
    """Body of `[header]` in an INI/TOML file (up to the next top-level header)."""
    m = re.search(rf"^\[{re.escape(header)}\]\s*$(.*?)(?=^\[[^\]\n]+\]\s*$|\Z)", text, re.M | re.S)
    return m.group(1) if m else None


def nearest_root(rel: str, roots: list[str]) -> str:
    best = ""
    for r in roots:
        if (r == "" or rel.startswith(r + "/")) and len(r) >= len(best):
            best = r
    return best


# ---------------------------------------------------------------- Python


def own_packages(root: Path, proj: str, files: list[str]) -> set[str]:
    pkgs = set()
    for f in files:
        if not f.endswith("/__init__.py") or nearest_root(f, [proj]) != proj:
            continue
        rel = f[len(proj) + 1 :] if proj else f
        parts = rel.split("/")
        if parts[0] == "src" and len(parts) >= 3:
            pkgs.add(parts[1])
        elif len(parts) == 2:
            pkgs.add(parts[0])
    return {p for p in pkgs if p not in {"tests", "test"}}


def is_testing_module(mod: str) -> bool:
    return bool({"tests", "test", "testing", "conftest"} & set(mod.split(".")))


ASSERTISH = re.compile(r"assert|raises|expect|snapshot|verify|check|warns", re.I)


def has_assertion(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if ASSERTISH.search(name):
                return True
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if ASSERTISH.search(ast.unparse(item.context_expr)):
                    return True
    return False


def scan_py_test(text: str, pkgs: set[str]) -> dict:
    res = {"tests": 0, "no_assert": [], "inherited_suites": 0, "internal_imports": Counter(), "markers": Counter(),
           "skips": 0, "patch_internal": 0, "patch_other": 0, "escapes": 0, "snapshot": 0, "dirty_equals": 0}
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return res

    def visit_funcs(body, in_class=False):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                res["tests"] += 1
                if not has_assertion(node):
                    res["no_assert"].append(node.name)
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                own = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
                if node.bases and not own:
                    res["inherited_suites"] += 1
                visit_funcs(node.body, True)

    visit_funcs(tree.body)
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods = [node.module]
        elif isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        for m in mods:
            if m.split(".")[0] in pkgs and not is_testing_module(m):
                res["internal_imports"][".".join(m.split(".")[:2])] += 1
    res["markers"].update(re.findall(r"pytest\.mark\.(\w+)", text))
    res["skips"] = len(re.findall(r"pytest\.mark\.(skip|skipif|xfail)\b|pytest\.(skip|xfail)\(", text))
    for target in re.findall(r"""patch(?:\.object)?\(\s*['"]([\w.]+)""", text):
        if target.split(".")[0] in pkgs:
            res["patch_internal"] += 1
        else:
            res["patch_other"] += 1
    res["escapes"] = len(re.findall(r"\bsys\.exit\(|\bos\._exit\(|pytest_runtest_makereport", text))
    res["snapshot"] = len(re.findall(r"\bsnapshot\(", text))
    res["dirty_equals"] = len(re.findall(r"dirty_equals|\bIs(Int|Str|Now|UUID|List|Dict|Datetime|PartialDict)\b", text))
    return res


def python_projects(root: Path, files: list[str]) -> list[dict]:
    roots = sorted({str(Path(f).parent) if str(Path(f).parent) != "." else "" for f in files
                    if Path(f).name in {"pyproject.toml", "pytest.ini", "setup.cfg"}})
    test_files = [f for f in files if PY_TEST_FILE.search(f)]
    if not roots and test_files:
        roots = [""]
    projects = []
    for proj in roots:
        mine = [f for f in test_files if nearest_root(f, roots) == proj]
        cfg_text = {n: read(root, f"{proj}/{n}" if proj else n) for n in ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")}
        pytest_cfg, cfg_src = None, None
        for name, header in (("pytest.ini", "pytest"), ("pyproject.toml", "tool.pytest.ini_options"),
                             ("pyproject.toml", "tool.pytest"), ("setup.cfg", "tool:pytest"), ("tox.ini", "pytest")):
            sec = ini_section(cfg_text[name], header)
            if sec is not None:
                pytest_cfg, cfg_src = sec, f"{name} [{header}]"
                break
        if not mine and pytest_cfg is None:
            continue
        deps_text = cfg_text["pyproject.toml"] + "".join(read(root, f) for f in files
                                                         if nearest_root(f, roots) == proj and re.search(r"requirements[^/]*\.(txt|in)$", f))
        pkgs = own_packages(root, proj, files)
        agg = {"tests": 0, "no_assert": [], "inherited_suites": 0, "internal_imports": Counter(), "markers": Counter(),
               "skips": 0, "patch_internal": 0, "patch_other": 0, "escapes": 0, "snapshot": 0, "dirty_equals": 0}
        files_importing_internals = 0
        for f in mine:
            r = scan_py_test(read(root, f), pkgs)
            files_importing_internals += bool(r["internal_imports"])
            for k, v in r.items():
                if k == "no_assert":
                    agg[k].extend(f"{f}::{n}" for n in v)
                elif isinstance(v, Counter):
                    agg[k].update(v)
                else:
                    agg[k] += v
        support = [f for f in files if nearest_root(f, roots) == proj and f.endswith(".py")
                   and (Path(f).name == "conftest.py" or "/tests/" in f"/{f}" or "/testing/" in f"/{f}")]
        support_text = "\n".join(read(root, f) for f in support[:400])
        cov = ini_section(cfg_text["pyproject.toml"], "tool.coverage.run") or read(root, f"{proj}/.coveragerc" if proj else ".coveragerc")
        cfg = pytest_cfg or ""
        projects.append({
            "root": proj or ".", "packages": sorted(pkgs), "pytest_config": cfg_src,
            "flags": {
                "strict_markers": "--strict-markers" in cfg or "strict = true" in cfg,
                "strict_config": "--strict-config" in cfg or "strict = true" in cfg,
                "xfail_strict": bool(re.search(r"xfail_strict\s*=\s*true", cfg, re.I)),
                "warnings_as_errors": bool(re.search(r"^\s*['\"]?error['\"]?", ini_section(cfg, "x") or "", re.M)) or "filterwarnings = error" in cfg or '"error"' in cfg,
                "xdist_in_addopts": bool(re.search(r"(^|\s|['\"])-n['\"]?\s*,?\s*['\"]?\w+|numprocesses", cfg)),
                "random_order": "pytest-randomly" in deps_text or "pytest_randomly" in deps_text,
                "coverage_config": bool(cov) or "--cov" in cfg,
                "coverage_omits_tests": bool(re.search(r"omit[^\n]*\n?[^\[]*tests", cov or "")),
            },
            "registered_markers": re.findall(r"^\s*['\"]?(\w+)\s*(?:\(|:)", ini_section("[m]\n" + (re.search(r"markers\s*=\s*(.*?)(?=^\S|\Z)", cfg, re.S | re.M).group(1) if re.search(r"markers\s*=", cfg) else ""), "m") or "", re.M),
            "plugins": [p for p in PY_PLUGINS if re.search(rf"['\"\s]{re.escape(p)}([<>=~!\[\s'\";]|$)", deps_text, re.M | re.I)],
            "test_files": len(mine), "tests": agg["tests"], "inherited_suites": agg["inherited_suites"],
            "marker_usage": dict(agg["markers"].most_common()), "skips": agg["skips"],
            "no_visible_assert": agg["no_assert"],
            "files_importing_internals": files_importing_internals,
            "internal_import_top": dict(agg["internal_imports"].most_common(8)),
            "patch_internal": agg["patch_internal"], "patch_other": agg["patch_other"],
            "harness_escapes": agg["escapes"], "snapshot_calls": agg["snapshot"], "dirty_equals_uses": agg["dirty_equals"],
            "db_hints": [k for k, rx in DB_HINTS.items() if re.search(rx, support_text)],
            "conftests": [f for f in support if f.endswith("conftest.py")],
            "static_guard_tests": [f for f in mine if re.search(GUARD_HINT, read(root, f))],
        })
    return projects


# ---------------------------------------------------------------- TypeScript / JS

TS_TEST_CALL = re.compile(r"^\s*(?:it|test)(?:\.(?:each\(.*?\)|concurrent|sequential|fails))?\s*\(", re.M)


def node_projects(root: Path, files: list[str]) -> list[dict]:
    pkg_files = [f for f in files if Path(f).name == "package.json"]
    roots = sorted(str(Path(f).parent) if str(Path(f).parent) != "." else "" for f in pkg_files)
    test_files = [f for f in files if TS_TEST_FILE.search(f) or re.search(r"(^|/)tests?/[^/]+\.(test|spec)?\.?[cm]?[jt]sx?$", f)]
    projects = []
    for proj in roots:
        pj_text = read(root, f"{proj}/package.json" if proj else "package.json")
        try:
            pj = json.loads(pj_text)
        except json.JSONDecodeError:
            continue
        deps = {**pj.get("dependencies", {}), **pj.get("devDependencies", {})}
        scripts = {k: v for k, v in pj.get("scripts", {}).items() if "test" in k or "vitest" in v or "playwright" in v}
        mine = [f for f in test_files if nearest_root(f, roots) == proj]
        if not mine and not scripts and not any(p in deps for p in ("vitest", "jest", "@playwright/test")):
            continue
        agg = Counter()
        for f in mine:
            t = read(root, f)
            agg["tests"] += len(TS_TEST_CALL.findall(t))
            agg["only"] += len(re.findall(r"\b(?:it|test|describe)\.only\(|\bf(?:it|describe)\(", t))
            agg["skips"] += len(re.findall(r"\b(?:it|test|describe)\.(?:skip|todo)\(|\bx(?:it|describe|test)\(", t))
            agg["expects"] += len(re.findall(r"\bexpect(?:\.\w+)?\(|\bassert[\w.]*\(", t))
            agg["mock_internal"] += len(re.findall(r"""\b(?:vi|jest)\.mock\(\s*['"](?:\.|@/|~/|#)""", t))
            agg["mock_external"] += len(re.findall(r"""\b(?:vi|jest)\.mock\(\s*['"][^.@~#]""", t))
            agg["inline_snapshots"] += t.count("toMatchInlineSnapshot(")
            agg["file_snapshots"] += t.count("toMatchSnapshot(")
            agg["node_test"] += "node:test" in t
        here = [f for f in files if nearest_root(f, roots) == proj]
        configs = [f for f in here if re.search(r"(^|/)(vitest|jest|playwright)\.(config|workspace)\.[cm]?[jt]s$", f)]
        support_text = "\n".join(read(root, f) for f in configs + [f for f in here if re.search(r"(^|/)(tests?|__tests__)/.*(setup|global|fixture|helper|db)[^/]*\.[cm]?[jt]s$", f)][:100])
        projects.append({
            "root": proj or ".", "name": pj.get("name"), "test_scripts": scripts,
            "plugins": [p for p in TS_PLUGINS if p in deps], "configs": configs,
            "test_files": len(mine), "tests": agg["tests"], "expect_calls": agg["expects"],
            "only": agg["only"], "skips": agg["skips"], "mock_internal": agg["mock_internal"],
            "mock_external": agg["mock_external"], "inline_snapshots": agg["inline_snapshots"],
            "file_snapshots": agg["file_snapshots"], "node_test_files": agg["node_test"],
            "db_hints": [k for k, rx in DB_HINTS.items() if re.search(rx, support_text)],
            "orm": [o for o in ("drizzle-orm", "prisma", "@prisma/client", "kysely", "typeorm") if o in deps],
        })
    return projects


# ---------------------------------------------------------------- repo-level


FRAMEWORKS = ["next", "react", "vue", "nuxt", "@trpc/server", "hono", "express", "fastify", "@nestjs/core", "electron",
              "drizzle-orm", "prisma", "@prisma/client", "pg", "postgres", "bullmq", "ioredis", "stripe", "ai", "openai",
              "@anthropic-ai/sdk", "fastapi", "django", "flask", "litestar", "aiogram", "sqlalchemy", "alembic", "duckdb",
              "asyncpg", "psycopg", "redis", "arq", "celery", "httpx", "pydantic-ai", "openai", "anthropic"]


def stack(root: Path, files: list[str]) -> dict:
    res = {}
    for f in files:
        name = Path(f).name
        if name == "package.json":
            try:
                pj = json.loads(read(root, f))
            except json.JSONDecodeError:
                continue
            deps = {**pj.get("dependencies", {}), **pj.get("devDependencies", {})}
            hit = [d for d in FRAMEWORKS if d in deps]
            if hit:
                res[f] = hit
        elif name in {"pyproject.toml"} or re.search(r"requirements[^/]*\.txt$", f):
            t = read(root, f).lower()
            hit = [d for d in FRAMEWORKS if re.search(rf"['\"\s]{re.escape(d)}([<>=~!\[\s'\";]|$)", t, re.M)]
            if hit:
                res[f] = hit
    return res


def agent_setup(root: Path, files: list[str]) -> dict:
    docs = {}
    for f in files:
        if Path(f).name in {"CLAUDE.md", "AGENTS.md", "CLAUDE.local.md", "copilot-instructions.md"} and f.count("/") <= 3:
            t = read(root, f)
            docs[f] = {"lines": t.count("\n"), "test_lines": len(re.findall(r"^.*\b(test|pytest|vitest|jest|playwright)\b.*$", t, re.M | re.I))}
    rules = {}
    for f in files:
        if f.startswith(".claude/rules/") and f.endswith(".md"):
            t = read(root, f)
            m = re.match(r"---\n(.*?)\n---", t, re.S)
            paths = frontmatter_paths(m.group(1)) if m else []
            rules[f] = {"lines": t.count("\n"), "paths": paths, "covers_tests": any("test" in p or "conftest" in p for p in paths)}
    hooks = {}
    for name in (".claude/settings.json", ".claude/settings.local.json"):
        try:
            data = json.loads(read(root, name) or "{}")
        except json.JSONDecodeError:
            continue
        for event, entries in (data.get("hooks") or {}).items():
            for e in entries:
                for h in e.get("hooks", []):
                    hooks.setdefault(event, []).append({"matcher": e.get("matcher", ""), "command": h.get("command", "")[:120], "file": name})
    return {"docs": docs, "rules": rules, "hooks": hooks,
            "goalpost_kit": (root / ".claude/goalpost/config.json").exists(),
            "stop_hook": "Stop" in hooks,
            "test_lock_hook": any("lock" in h["command"] for h in hooks.get("PreToolUse", []))}


def commands(root: Path, files: list[str]) -> dict:
    targets = {}
    for f in files:
        if re.search(r"(^|/)Makefile[^/]*$|\.mk$", f) and f.count("/") <= 2:
            for t in re.findall(r"^([A-Za-z0-9_.-]*test[A-Za-z0-9_.-]*)\s*:", read(root, f), re.M):
                targets.setdefault(f, []).append(t)
    return targets


def ci(root: Path, files: list[str]) -> dict:
    res = {}
    for f in files:
        if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            t = read(root, f)
            found = [k for k, rx in {
                "pytest": r"pytest|make test", "vitest/jest": r"vitest|jest|bun test|npm test|pnpm test", "playwright": r"playwright",
                "import-linter": r"lint-imports", "dependency-cruiser": r"depcruise|dependency-cruiser",
                "migration check": r"alembic check|pytest-alembic|drizzle-kit check", "mutation": r"mutmut|stryker",
                "test integrity": r"test_integrity", "coverage": r"--cov|coverage",
            }.items() if re.search(rx, t)]
            res[f] = found or ["(no test steps)"]
    return res


def guards(root: Path, files: list[str]) -> dict:
    return {
        "import_linter": [f for f in files if Path(f).name == ".importlinter"] + [f for f in files if Path(f).name in {"setup.cfg", "pyproject.toml"} and "importlinter" in read(root, f)],
        "dependency_cruiser": [f for f in files if re.search(r"(^|/)\.dependency-cruiser\.[cm]?js(on)?$", f)],
        "guard_dirs": sorted({str(Path(f).parent) for f in files if re.search(r"(^|/)(repo_invariants|guards|invariants)/", f)}),
        "baselines": [f for f in files if re.search(r"baseline[^/]*\.(txt|json)$", f) and re.search(r"test|guard|invariant", f)],
    }


def fixtures_table(root: Path, files: list[str]) -> dict:
    """Fixture names defined or re-exported per conftest.py (for the rules file)."""
    table = defaultdict(list)
    for f in files:
        if Path(f).name != "conftest.py":
            continue
        try:
            tree = ast.parse(read(root, f))
        except SyntaxError:
            continue
        names = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any("fixture" in ast.unparse(d) for d in node.decorator_list):
                names.append(node.name)
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") in {"__all__", "pytest_plugins"} for t in node.targets):
                try:
                    v = ast.literal_eval(node.value)
                    names += [f"{n} (re-export)" if node.targets[0].id == "__all__" else f"plugin:{n}" for n in (v if isinstance(v, (list, tuple)) else [v])]
                except ValueError:
                    pass
        table[str(Path(f).parent)] = names
    return dict(table)


# ---------------------------------------------------------------- output


def to_markdown(r: dict) -> str:
    out = [f"# Test-setup facts: {r['repo']}", "", f"Branch `{r['branch']}` · {r['files']} files scanned (git-tracked + untracked, ignored excluded)", ""]
    out += ["## Stack", "", *[f"- `{k}`: {', '.join(v)}" for k, v in r["stack"].items()], ""]
    if not r["python"] and not r["node"]:
        out += ["**No test tooling found** (no test files, no pytest config, no test runner in any package.json).", ""]
    empty = [f"`{p['root']}` (pytest config: {p['pytest_config'] or '—'})" for p in r["python"] if not p["test_files"]]
    empty += [f"`{p['root']}` ({', '.join(p['plugins']) or 'no test deps'})" for p in r["node"] if not p["test_files"]]
    if empty:
        out += ["Projects with test tooling but no test files: " + "; ".join(empty), ""]
    for p in [p for p in r["python"] if p["test_files"]]:
        f = p["flags"]
        out += [f"## Python project `{p['root']}`", "",
                f"- pytest config: {p['pytest_config'] or '— none'}; own packages: {', '.join(p['packages']) or '—'}",
                f"- tests: **{p['tests']}** functions in {p['test_files']} files, {p['inherited_suites']} inherited suite classes",
                f"- markers used: {p['marker_usage'] or '—'}; registered: {p['registered_markers'] or '—'}",
                f"- flags: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in f.items()),
                f"- plugins: {', '.join(p['plugins']) or '—'}",
                f"- DB hints (conftest/tests): {', '.join(p['db_hints']) or '—'}",
                f"- files importing own code (non-test modules): {p['files_importing_internals']}/{p['test_files']}; top: {p['internal_import_top'] or '—'}",
                f"- patch() targets: {p['patch_internal']} own-code, {p['patch_other']} other",
                f"- skips/xfails: {p['skips']}; harness escapes (sys.exit/os._exit/report hooks): {p['harness_escapes']}",
                f"- inline-snapshot calls: {p['snapshot_calls']}; dirty-equals uses: {p['dirty_equals_uses']}",
                f"- tests with no visible assertion: {len(p['no_visible_assert'])}" + (f" (e.g. {', '.join(p['no_visible_assert'][:5])})" if p['no_visible_assert'] else ""),
                f"- static guard tests: {len(p['static_guard_tests'])} {p['static_guard_tests'][:6] if p['static_guard_tests'] else ''}",
                f"- conftests: {len(p['conftests'])}", ""]
    for p in [p for p in r["node"] if p["test_files"]]:
        out += [f"## JS/TS project `{p['root']}` ({p['name']})", "",
                f"- test scripts: {p['test_scripts'] or '—'}; configs: {p['configs'] or '—'}",
                f"- tests: **{p['tests']}** in {p['test_files']} files ({p['node_test_files']} use node:test); expect/assert calls: {p['expect_calls']}",
                f"- plugins: {', '.join(p['plugins']) or '—'}; ORM: {', '.join(p['orm']) or '—'}",
                f"- `.only`: {p['only']}; skips/todos: {p['skips']}; mocks of own modules: {p['mock_internal']}, of packages: {p['mock_external']}",
                f"- snapshots: {p['inline_snapshots']} inline, {p['file_snapshots']} file; DB hints: {', '.join(p['db_hints']) or '—'}", ""]
    a = r["agent"]
    out += ["## Agent setup", "",
            *[f"- `{k}`: {v['lines']} lines, {v['test_lines']} mention tests" for k, v in a["docs"].items()],
            *[f"- rule `{k}`: {v['lines']} lines, paths={v['paths'] or 'always loaded'}{' ← tests' if v['covers_tests'] else ''}" for k, v in a["rules"].items()],
            f"- hooks: " + (", ".join(f"{ev}({len(hs)})" for ev, hs in a["hooks"].items()) or "none"),
            f"- Stop hook: {'yes' if a['stop_hook'] else 'no'}; test lock: {'yes' if a['test_lock_hook'] else 'no'}; goalpost kit installed: {'yes' if a['goalpost_kit'] else 'no'}", "",
            "## Commands and CI", "",
            *[f"- `{k}`: {', '.join(v)}" for k, v in r["commands"].items()],
            *[f"- `{k}`: {', '.join(v)}" for k, v in r["ci"].items()], "",
            "## Guards", "", *[f"- {k}: {v or '—'}" for k, v in r["guards"].items()], ""]
    if r.get("fixtures"):
        out += ["## Fixtures per conftest", "", *[f"- `{d}`: {', '.join(n) or '—'}" for d, n in sorted(r["fixtures"].items())], ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fixtures", action="store_true", help="add the fixture table per conftest.py")
    args = ap.parse_args()
    root = Path(args.repo).resolve()
    files = list_files(root)
    report = {
        "repo": str(root), "branch": sh(["git", "branch", "--show-current"], root).strip() or "?", "files": len(files),
        "python": python_projects(root, files), "node": node_projects(root, files),
        "stack": stack(root, files), "agent": agent_setup(root, files), "commands": commands(root, files), "ci": ci(root, files), "guards": guards(root, files),
    }
    if args.fixtures:
        report["fixtures"] = fixtures_table(root, files)
    print(json.dumps(report, indent=2, default=list) if args.json else to_markdown(report))


if __name__ == "__main__":
    main()
