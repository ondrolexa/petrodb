"""Who may reach what. Authorization is query scoping, so test every route."""

import pytest
from conftest import create
from test_auth import operations


def project_urls(client, ids):
    """Every operation on something inside a project, with real ids filled in."""
    for method, path in operations(client):
        if "{project_id}" not in path:
            continue
        label = "p1"
        url = path.format(**ids, mineral="Grt", sample_name="S1", label=label)
        # searches by query parameter
        if path == "/api/v2/search/sample/{project_id}":
            url += "?name=S1"
        elif path.startswith("/api/v2/search/") and not path.endswith("{label}"):
            if "{sample_id}" in path:
                url += f"?label={label}"
        yield method, url


def test_owner_can_read_every_route(alice, ids):
    # shows that the 404s below come from access control, not from bad URLs
    for method, url in project_urls(alice, ids):
        if method == "get":
            assert alice.get(url).status_code == 200, url


def test_outsider_gets_404_everywhere(alice, bob, ids):
    urls = list(project_urls(bob, ids))
    assert len(urls) > 30
    for method, url in urls:
        response = bob.request(method, url)
        assert response.status_code == 404, (method, url, response.text)
    # nothing was changed or deleted
    for method, url in urls:
        if method == "get":
            assert alice.get(url).status_code == 200, url
    assert bob.get("/api/v2/projects/").json() == []
    assert bob.get("/api/v2/search/project/P1").status_code == 404


def test_own_project_gives_no_way_into_another(alice, bob, ids):
    own = create(bob, "/api/v2/project/", {"name": "B"})["id"]
    own_sample = create(bob, f"/api/v2/sample/{own}", {"name": "S"})["id"]
    sample, spot = ids["sample_id"], ids["analysis_id"]
    for url in (
        f"/api/v2/sample/{own}/{sample}",
        f"/api/v2/grains/{own}/{sample}",
        f"/api/v2/analysis/{own}/{own_sample}/{spot}",
        f"/api/v2/analysis/{own}/{sample}/{spot}",
        f"/api/v2/grain/{own}/{own_sample}/{ids['grain_id']}",
        f"/api/v2/profile/{own}/{own_sample}/{ids['profile_id']}",
        f"/api/v2/search/profile/{own}/{sample}/p1",
    ):
        assert bob.get(url).status_code == 404, url


def test_added_member_has_access_until_removed(alice, bob, ids):
    project = f"/api/v2/project/{ids['project_id']}"
    assert alice.put(f"{project}/adduser", json={"username": "bob"}).status_code == 200
    assert bob.get(project).status_code == 200
    assert (
        alice.put(f"{project}/removeuser", json={"username": "bob"}).status_code == 200
    )
    assert bob.get(project).status_code == 404


# operations on the project itself, which need the owner role
OWNER_ONLY = {
    ("put", "/api/v2/project/{project_id}"),
    ("delete", "/api/v2/project/{project_id}"),
    ("put", "/api/v2/project/{project_id}/adduser"),
    ("put", "/api/v2/project/{project_id}/setrole"),
    ("put", "/api/v2/project/{project_id}/removeuser"),
}


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_role_limits(alice, bob, ids, role):
    project = f"/api/v2/project/{ids['project_id']}"
    create_member = {"username": "bob", "role": role}
    assert alice.put(f"{project}/adduser", json=create_member).status_code == 200
    templates = {
        (method, path) for method, path in operations(bob) if "{project_id}" in path
    }
    assert OWNER_ONLY <= templates
    for (method, url), (_, path) in zip(
        project_urls(bob, ids),
        [o for o in operations(bob) if "{project_id}" in o[1]],
        strict=True,
    ):
        forbidden = method != "get" and (
            role == "viewer" or (method, path) in OWNER_ONLY
        )
        # without a body, an allowed write answers 422 and changes nothing
        if method == "delete" and not forbidden:
            continue
        response = bob.request(method, url)
        if forbidden:
            assert response.status_code == 403, (method, url, response.text)
        else:
            assert response.status_code != 403, (method, url)


def test_editor_changes_data_and_viewer_does_not(alice, bob, ids):
    project = f"/api/v2/project/{ids['project_id']}"
    samples = f"/api/v2/sample/{ids['project_id']}"
    alice.put(f"{project}/adduser", json={"username": "bob"})
    assert bob.post(samples, json={"name": "S9"}).status_code == 403
    alice.put(f"{project}/setrole", json={"username": "bob", "role": "editor"})
    assert bob.post(samples, json={"name": "S9"}).status_code == 200
    assert bob.delete(f"{samples}/{ids['sample_id']}").status_code == 204


def test_creator_is_owner_and_new_members_are_viewers(alice, bob, ids):
    project = f"/api/v2/project/{ids['project_id']}"
    alice.put(f"{project}/adduser", json={"username": "bob"})
    assert bob.get(f"{project}/members").json() == [
        {"username": "alice", "role": "owner"},
        {"username": "bob", "role": "viewer"},
    ]


def test_a_project_keeps_an_owner(alice, bob, ids):
    project = f"/api/v2/project/{ids['project_id']}"
    demote = {"username": "alice", "role": "editor"}
    assert alice.put(f"{project}/setrole", json=demote).status_code == 400
    owner = {"username": "bob", "role": "owner"}
    alice.put(f"{project}/adduser", json=owner)
    assert alice.put(f"{project}/setrole", json=demote).status_code == 200
    assert alice.delete(project).status_code == 403
    assert bob.delete(project).status_code == 204


def test_setrole_errors(alice, bob, ids):
    url = f"/api/v2/project/{ids['project_id']}/setrole"
    for body, status in [
        ({"username": "nobody", "role": "editor"}, 404),
        ({"username": "bob", "role": "editor"}, 400),  # not a member
        ({"username": "alice", "role": "boss"}, 422),
    ]:
        assert alice.put(url, json=body).status_code == status, body
