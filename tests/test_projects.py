import pytest
from conftest import create
from sqlalchemy import text


def test_crud(alice):
    project = create(alice, "/api/project/", {"name": "P1", "description": "d"})
    url = f"/api/project/{project['id']}"
    assert alice.get(url).json() == project
    assert alice.get("/api/projects/").json() == [project]
    # an omitted description is kept
    changed = alice.put(url, json={"name": "P2"}).json()
    assert changed == project | {"name": "P2", "updated_at": changed["updated_at"]}
    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404


def test_name_validation(alice):
    assert alice.post("/api/project/", json={}).status_code == 422
    assert alice.post("/api/project/", json={"name": "x" * 33}).status_code == 422
    create(alice, "/api/project/", {"name": "P1"})
    assert alice.post("/api/project/", json={"name": "P1"}).status_code == 400


def test_names_stay_unique_for_each_member(alice, bob):
    shared = create(alice, "/api/project/", {"name": "Shared"})["id"]
    other = create(alice, "/api/project/", {"name": "Other"})["id"]
    create(bob, "/api/project/", {"name": "Bobs"})
    url = f"/api/project/{shared}"

    # different users may use the same name
    create(bob, "/api/project/", {"name": "Other"})

    assert alice.put(url, json={"name": "Other"}).status_code == 400
    assert alice.put(url, json={"name": "Shared"}).status_code == 200
    assert (
        alice.put(f"/api/project/{other}/adduser", json={"username": "bob"}).status_code
        == 400
    )
    alice.put(f"{url}/adduser", json={"username": "bob"})
    assert alice.put(url, json={"name": "Bobs"}).status_code == 400


def test_membership_errors(alice, bob):
    project = create(alice, "/api/project/", {"name": "P1"})["id"]
    url = f"/api/project/{project}"
    for action, username, status in [
        ("adduser", "nobody", 404),
        ("adduser", "alice", 400),
        ("removeuser", "nobody", 404),
        ("removeuser", "alice", 400),  # not yourself
        ("removeuser", "bob", 400),  # not a member
    ]:
        response = alice.put(f"{url}/{action}", json={"username": username})
        assert response.status_code == status, (action, username)


@pytest.mark.parametrize("level", ["project", "sample"])
def test_delete_cascades(alice, ids, engine, level):
    url = {
        "project": "/api/project/{project_id}",
        "sample": "/api/sample/{project_id}/{sample_id}",
    }[level].format(**ids)
    assert alice.delete(url).status_code == 204
    with engine.connect() as connection:
        tables = ["samples", "spots", "bulks", "profiles", "profilespots"]
        if level == "project":
            tables.append("analytical_sessions")
        for table in tables:
            count = connection.scalar(text(f"SELECT count(*) FROM {table}"))
            assert count == 0, table
