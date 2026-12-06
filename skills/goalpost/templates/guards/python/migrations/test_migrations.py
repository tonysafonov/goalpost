"""Migrations build the schema the models describe.

Tests use `create_all`, so nothing else notices a model change shipped without a migration: it passes
CI and breaks `alembic upgrade head` on deploy. In a monorepo, put this class in the shared testing
package as `BaseMigrationTests` and subclass it in every app (`class TestMigrations(BaseMigrationTests): pass`).

The folder's conftest provides `alembic_config` (below), `alembic_engine` (fixtures.py) and the
Postgres container fixture.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from pytest_alembic import MigrationContext, tests

from .fixtures import alembic_engine, skip_test_models  # noqa: F401  (adjust the import)

BACKEND = Path(__file__).resolve().parents[2]  # adjust: the folder holding alembic.ini


@pytest.fixture
def alembic_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["include_object"] = skip_test_models
    return config


class TestMigrations:
    def test_model_definitions_match_ddl(self, alembic_runner: MigrationContext):
        """Upgrade an empty database to head, then autogenerate: any non-empty diff is a missing migration."""
        tests.test_model_definitions_match_ddl(alembic_runner)

    def test_single_head_revision(self, alembic_runner: MigrationContext):
        tests.test_single_head_revision(alembic_runner)
