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
LEGACY_TABLES = {"bulks", "profilespots", "spots"}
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
        if table in LEGACY_TABLES:
            table = f"legacy_{table}"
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
                "SELECT values, created_at, created_by_id, overrides FROM analyses"
                " WHERE extra->>'legacy' = 'spot:1'"
            )
        ).one()
        assert tuple(spot) == ({"SiO2": 1}, None, None, None)
        minerals = connection.scalars(text("SELECT mineral FROM analyses ORDER BY id"))
        # "Gt" meant garnet; "Bi" is bismuth by its symbol; typos are kept
        assert minerals.all() == ["Grt", "Grt", "Bi", "stuff", None, "granet"]
        mineral = connection.scalar(text("SELECT legacy_mineral FROM profiles"))
        assert mineral == "Bt"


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

    command.upgrade(config, "f5a6b7c8d9e0")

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


OLD_DATA = (
    "INSERT INTO projects (id, name, description) VALUES (1, 'P', '')",
    "INSERT INTO samples (id, project_id, name, description)"
    " VALUES (1, 1, 'S1', ''), (2, 1, 'S2', '')",
    "INSERT INTO analytical_sessions (id, project_id, name, method, units,"
    " detection_limits)"
    """ VALUES (1, 1, 'run', 'epma', '{"SiO2": "wt%", "Cr": "ppm"}',"""
    """ '{"Cr": 120}'), (2, 1, 'other', 'Raman', NULL, NULL)""",
    "INSERT INTO spots (sample_id, label, mineral, values, session_id) VALUES"
    """ (1, 'a', 'Bt', '{"SiO2": 38, "Total": 96.5, "No.": 7, "index": 3,"""
    """ "Position": "Inclusion in kyanite", "Notes": "near rim"}', 1),"""
    """ (1, 'b', 'Bt', '{"BaO": "<0.02", "F": "n.d.", "Comment": " c ","""
    """ "Position": "Inclusion in kyanite"}', NULL),"""
    """ (2, 'a', 'Pl', '{"CaO": "12.5", "Position": "Matrix"}', NULL)""",
    "INSERT INTO bulks (sample_id, label, values)"
    """ VALUES (1, 'a', '{"SiO2": 50}')""",
    "INSERT INTO profiles (id, sample_id, label, mineral, session_id)"
    " VALUES (1, 2, 'p', 'Grt', 1)",
    "INSERT INTO profilespots (profile_id, index, distance, values)"
    """ VALUES (1, 0, 0, '{"MgO": 3, "Comment": "Line 001"}'),"""
    """ (1, 1, 2.5, '{"MgO": 4}')""",
)


def test_analyses_migration_keeps_everything(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "f5a6b7c8d9e0")
    with scratch.begin() as connection:
        for statement in OLD_DATA:
            connection.execute(text(statement))

    command.upgrade(config, "head")
    command.check(config)

    with scratch.connect() as connection:
        rows = connection.execute(
            text("SELECT * FROM analyses ORDER BY sample_id, id")
        ).mappings()
        rows = {r["extra"]["legacy"]: r for r in rows}
        grains = connection.execute(text("SELECT * FROM grains ORDER BY id")).mappings()
        grains = list(grains)
        channels = connection.execute(
            text(
                "SELECT name, unit, detection_limit FROM session_channels ORDER BY name"
            )
        ).all()
        sessions = connection.execute(
            text("SELECT method, conditions FROM analytical_sessions ORDER BY id")
        ).all()

    assert len(rows) == 6
    first, second, bulk, _, point, _ = rows.values()
    assert first["values"] == {"SiO2": 38}
    assert (first["point_no"], first["reported_total"]) == (7, 96.5)
    assert first["comment"] == "near rim" and first["extra"]["index"] == 3
    assert second["values"] == {} and second["below_dl"] == {"BaO": 0.02}
    assert second["extra"]["F"] == "n.d." and second["comment"] == "c"
    assert bulk["kind"] == "bulk" and bulk["values"] == {"SiO2": 50}
    assert point["kind"] == "profile" and point["sample_id"] == 2
    assert (point["mineral"], point["session_id"]) == ("Grt", 1)
    assert (point["point_index"], point["distance"]) == (0, 0)
    assert point["comment"] == "Line 001"

    # one placeholder grain for each sample, mineral and position
    assert [(g["sample_id"], g["mineral"], g["setting"]) for g in grains] == [
        (1, "Bt", "inclusion"),
        (2, "Pl", "matrix"),
    ]
    assert grains[0]["host_mineral"] == "Ky"
    assert first["grain_id"] == second["grain_id"] == grains[0]["id"]

    assert [tuple(c) for c in channels] == [("Cr", "ppm", 120), ("SiO2", "wt%", None)]
    assert [tuple(s) for s in sessions] == [
        ("EMPA", {}),
        ("other", {"method": "Raman"}),
    ]

    command.downgrade(config, "f5a6b7c8d9e0")
    with scratch.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM spots")) == 3
        assert connection.scalar(text("SELECT mineral FROM profiles")) == "Grt"
    command.upgrade(config, "head")


def test_downgrade_refuses_to_lose_new_analyses(scratch):
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "f5a6b7c8d9e0")
    with scratch.begin() as connection:
        for statement in OLD_DATA[:2]:
            connection.execute(text(statement))
    command.upgrade(config, "head")
    with scratch.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO samples (id, project_id, name, description)"
                " VALUES (99, 1, 'new', '');"
                "CREATE TABLE analyses_s99 PARTITION OF analyses FOR VALUES IN (99);"
                "INSERT INTO analyses (sample_id, kind, label, values)"
                " VALUES (99, 'spot', 'x', '{}')"
            )
        )
    with pytest.raises(RuntimeError, match="would be lost"):
        command.downgrade(config, "f5a6b7c8d9e0")
