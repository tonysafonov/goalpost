"""pytest-alembic fixtures: the app's migrations run on an empty database of their own.

Copy into your test support package (or a conftest) and import into the folder that runs the
migration suite. Needs `pytest-alembic` and `testcontainers` in the dev dependencies of every
project whose tests use them (in a uv workspace, an app's `uv sync --dev` installs only its own group).

Why a separate database: the normal suite builds its schema with `Base.metadata.create_all`, so the
shared test database already has every table and `alembic upgrade head` would fail on it.
Why `skip_test_models`: tests sometimes map tables of their own onto the shared `Base`; whenever those
tests are collected in the same run they sit in `Base.metadata`, and the drift check passes alone
but fails inside the full suite.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from myapp.db import Base  # adjust: your declarative Base

POSTGRES_FIXTURE = "postgres_container"  # adjust: your session-scoped testcontainers fixture


def _defined_in_tests(module: str) -> bool:
    return bool({"tests", "test", "conftest"} & set(module.split(".")))


def skip_test_models(obj, name, type_, reflected, compare_to) -> bool:
    """alembic `include_object`: leave out tables mapped by classes that live in test modules."""
    if type_ != "table" or reflected:
        return True
    test_tables = {m.local_table.name for m in Base.registry.mappers if _defined_in_tests(m.class_.__module__)}
    return name not in test_tables


def _psql(container, sql: str) -> None:
    code, output = container.exec(["psql", "-U", container.username, "-d", "postgres", "-c", sql])
    assert code == 0, output.decode()


@pytest.fixture
def alembic_engine(request) -> Iterator[AsyncEngine]:
    """pytest-alembic's `alembic_engine` override: an async engine on a fresh, empty database.

    Sync apps: return `sqlalchemy.create_engine(url.set(drivername="postgresql+psycopg"))` instead.
    """
    container = request.getfixturevalue(POSTGRES_FIXTURE)
    name = f"alembic_{uuid4().hex[:12]}"
    _psql(container, f"CREATE DATABASE {name}")
    url = make_url(container.get_connection_url()).set(drivername="postgresql+asyncpg", database=name)
    engine = create_async_engine(url)
    yield engine
    _psql(container, f"DROP DATABASE {name} WITH (FORCE)")
