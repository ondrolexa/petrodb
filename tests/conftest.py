"""Tests run against a throwaway PostgreSQL container (Docker is required)."""

import os
import shutil
import tempfile
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from testcontainers.community.postgres import PostgresContainer

from alembic import command

PASSWORD = "test-password-123"
ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


def pytest_configure(config):
    # petroapi reads its settings on import, so the environment has to point at
    # the container before any test module imports it. Environment variables
    # take precedence over .env, which keeps the tests away from real data.
    postgres = PostgresContainer(
        "postgres:18-alpine", username="test", password="test", dbname="test"
    )
    # as in the compose files
    postgres.with_command("postgres -c max_locks_per_transaction=256")
    postgres.start()
    config.stash[POSTGRES] = postgres
    os.environ.update(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD=PASSWORD,
        SECRET_KEY="test-secret-key-only-for-the-test-suite",
        ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES="10",
        DBHOST=f"{postgres.get_container_host_ip()}:{postgres.get_exposed_port(5432)}",
        DBNAME="test",
        DBUSER="test",
        DBPASSWORD="test",
        FILES_DIR=tempfile.mkdtemp(prefix="petrodb-test-files-"),
    )


def pytest_unconfigure(config):
    if files := os.environ.get("FILES_DIR"):
        shutil.rmtree(files, ignore_errors=True)
    if postgres := config.stash.get(POSTGRES, None):
        postgres.stop()


POSTGRES = pytest.StashKey[PostgresContainer]()


@pytest.fixture(scope="session")
def migrated():
    command.upgrade(Config(ALEMBIC_INI), "head")


@pytest.fixture
def engine(migrated):
    from petroapi.database import engine

    # never empty anything but the container's database
    assert f"{engine.url.host}:{engine.url.port}" == os.environ["DBHOST"]
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, projects RESTART IDENTITY CASCADE"))
        # truncating bypasses the models, which drop the partitions of samples
        partitions = connection.scalars(
            text(
                "SELECT inhrelid::regclass::text FROM pg_inherits"
                " WHERE inhparent = 'analyses'::regclass"
            )
        ).all()
        for partition in partitions:
            connection.execute(text(f"DROP TABLE {partition}"))
    return engine


@pytest.fixture
def anonymous(engine):
    from petroapi import app

    with TestClient(app) as client:  # runs the lifespan, which seeds the admin
        yield client


def login(username: str) -> TestClient:
    from petroapi import app

    client = TestClient(app)
    response = client.post("/token", data={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return client


@pytest.fixture
def admin(anonymous):
    return login("admin")


@pytest.fixture
def make_user(admin):
    def make(username: str) -> TestClient:
        response = admin.post(
            "/api/v2/user/",
            json={
                "username": username,
                "password": PASSWORD,
                "email": f"{username}@example.com",
            },
        )
        assert response.status_code == 200, response.text
        return login(username)

    return make


@pytest.fixture
def alice(make_user):
    return make_user("alice")


@pytest.fixture
def bob(make_user):
    return make_user("bob")


def create(client: TestClient, url: str, body) -> dict:
    response = client.post(url, json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def ids(alice):
    """One record of each kind, all owned by alice."""
    project = create(alice, "/api/v2/project/", {"name": "P1"})["id"]
    sample = create(alice, f"/api/v2/sample/{project}", {"name": "S1"})["id"]
    base = f"{project}/{sample}"
    values = {"SiO2": 38.0}
    session = create(alice, f"/api/v2/session/{project}", {"name": "d1"})["id"]
    grain = create(alice, f"/api/v2/grain/{base}", {"label": "grt1", "mineral": "Grt"})[
        "id"
    ]
    profile = create(alice, f"/api/v2/profile/{base}", {"label": "p1"})["id"]
    spot, bulk, point = create(
        alice,
        f"/api/v2/analyses/{base}",
        [
            {"kind": "spot", "label": "g1", "mineral": "Grt", "values": values},
            {"kind": "bulk", "label": "a1", "values": values},
            {
                "kind": "profile",
                "profile_id": profile,
                "point_index": 0,
                "mineral": "Grt",
                "values": values,
            },
        ],
    )
    upload = alice.post(
        f"/api/v2/file/{project}",
        files={"file": ("map.tif", b"pixels", "image/tiff")},
        data={"kind": "xray_map", "sample_id": sample, "element": "Ca"},
    )
    assert upload.status_code == 200, upload.text
    return {
        "file_id": upload.json()["id"],
        "project_id": project,
        "sample_id": sample,
        "grain_id": grain,
        "profile_id": profile,
        "analysis_id": spot["id"],
        "bulk_id": bulk["id"],
        "point_id": point["id"],
        "session_id": session,
    }
