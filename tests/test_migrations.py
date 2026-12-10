import os

import pytest
from alembic.config import Config
from conftest import ALEMBIC_INI
from sqlalchemy import create_engine, inspect, text

from alembic import command

CONSTRAINTS = {
    "bulks": ["sample_id", "label"],
    "profiles": ["sample_id", "label"],
    "profilespots": ["profile_id", "index"],
    "samples": ["project_id", "name"],
    "spots": ["sample_id", "label"],
}
# what tables were called before they were renamed
OLD_NAMES = {"bulks": "areas"}


@pytest.fixture
def scratch(engine, monkeypatch):
    """An empty database that Alembic is pointed at, apart from the API's."""
    from petroapi.settings import get_settings

    admin = engine.execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS migrations"))
        connection.execute(text("CREATE DATABASE migrations"))
    monkeypatch.setitem(os.environ, "DBNAME", "migrations")
    get_settings.cache_clear()
    scratch = create_engine(get_settings().database_url)
    yield scratch
    scratch.dispose()
    monkeypatch.undo()
    get_settings.cache_clear()


def test_fresh_database(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "head")
    command.check(config)  # fails if models.py has changes without a migration
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_database_that_predates_alembic(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "a2a17f918abd")
    with scratch.begin() as connection:
        for table, columns in CONSTRAINTS.items():
            table = OLD_NAMES.get(table, table)
            name = f"{table}_{'_'.join(columns)}_key"
            connection.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT {name}"))
        connection.execute(text("ALTER TABLE users DROP COLUMN is_admin"))
        connection.execute(
            text(
                "INSERT INTO users (username, id, email, hashed_password)"
                " VALUES ('old', 1, 'old@example.com', 'x')"
            )
        )

    command.upgrade(config, "head")
    command.check(config)

    inspector = inspect(scratch)
    for table, columns in CONSTRAINTS.items():
        unique = inspector.get_unique_constraints(table)
        assert [c["column_names"] for c in unique] == [columns], table
    with scratch.connect() as connection:
        assert connection.scalar(text("SELECT is_admin FROM users")) is False


def test_roles_migration_keeps_members_able_to_do_everything(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "e1a1fe0360b8")
    with scratch.begin() as connection:
        for statement in (
            "INSERT INTO users (id, username, email, hashed_password, is_admin)"
            " VALUES (1, 'old', 'old@example.com', 'x', false)",
            "INSERT INTO projects (id, name, description) VALUES (1, 'P', '')",
            "INSERT INTO users_projects (user_id, project_id) VALUES (1, 1)",
            "INSERT INTO samples (id, project_id, name, description)"
            " VALUES (1, 1, 'S', '')",
            "INSERT INTO spots (id, sample_id, label, values)"
            """ VALUES (1, 1, 'g', '{"SiO2": 1}')""",
            "UPDATE spots SET mineral = 'garnet'",
            "INSERT INTO spots (id, sample_id, label, values, mineral) VALUES"
            " (2, 1, 'b', '{}', 'Gt'), (3, 1, 'c', '{}', ' Bi '),"
            " (4, 1, 'd', '{}', 'stuff'), (5, 1, 'e', '{}', '  '),"
            " (6, 1, 'f', '{}', 'granet')",
            "INSERT INTO profiles (id, sample_id, label, mineral)"
            " VALUES (1, 1, 'p', 'BIOTITE')",
        ):
            connection.execute(text(statement))

    command.upgrade(config, "head")

    with scratch.connect() as connection:
        assert connection.scalar(text("SELECT role FROM users_projects")) == "owner"
        assert connection.scalar(text("SELECT is_active FROM users")) is True
        # old records survive, without an invented time or author
        spot = connection.execute(
            text(
                "SELECT values, created_at, created_by_id, meta FROM spots WHERE id = 1"
            )
        ).one()
        assert tuple(spot) == ({"SiO2": 1}, None, None, None)
        minerals = connection.scalars(text("SELECT mineral FROM spots ORDER BY id"))
        # "Gt" meant garnet; "Bi" is bismuth by its symbol; typos are kept
        assert minerals.all() == ["Grt", "Grt", "Bi", "stuff", None, "granet"]
        assert connection.scalar(text("SELECT mineral FROM profiles")) == "Bt"


def test_areas_become_bulks_with_their_data(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "e4f5a6b7c8d9")
    with scratch.begin() as connection:
        for statement in (
            "INSERT INTO projects (id, name, description) VALUES (1, 'P', '')",
            "INSERT INTO samples (id, project_id, name, description)"
            " VALUES (1, 1, 'S', '')",
            "INSERT INTO analytical_sessions (id, project_id, name, method)"
            " VALUES (1, 1, 'run', 'XRF')",
            "INSERT INTO areas (sample_id, label, values, session_id)"
            """ VALUES (1, 'a', '{"SiO2": 1}', 1)""",
        ):
            connection.execute(text(statement))

    command.upgrade(config, "head")

    with scratch.begin() as connection:
        old = connection.execute(
            text("SELECT id, label, values, session_id FROM bulks")
        ).one()
        assert tuple(old) == (1, "a", {"SiO2": 1}, 1)
        # the renamed sequence goes on where it was
        new = connection.scalar(
            text(
                "INSERT INTO bulks (sample_id, label, values)"
                " VALUES (1, 'b', '{}') RETURNING id"
            )
        )
        assert new == 2

    inspector = inspect(scratch)
    names = [inspector.get_pk_constraint("bulks")["name"]]
    names += [fk["name"] for fk in inspector.get_foreign_keys("bulks")]
    names += [i["name"] for i in inspector.get_indexes("bulks")]
    assert not [name for name in names if "area" in name], names
