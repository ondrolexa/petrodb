"""Analytical sessions, column metadata and who made what."""

import pytest
from conftest import create

SESSION = {
    "name": "run-1",
    "analysis_date": "2026-03-12",
    "method": "EMPA",
    "instrument": "JXA-8530F",
    "analyst": "A. Analyst",
    "units": {"SiO2": "wt%", "Cr": "ppm"},
    "detection_limits": {"Cr": 120},
    "methods": {"Cr": "WDS"},
}


@pytest.fixture
def base(ids):
    return f"{ids['project_id']}/{ids['sample_id']}"


def test_session_crud(alice, ids):
    project = ids["project_id"]
    session = create(alice, f"/api/session/{project}", SESSION)
    url = f"/api/session/{project}/{session['id']}"
    assert session | SESSION == session
    assert session["created_by"] == "alice"
    assert alice.get(url).json() == session
    assert len(alice.get(f"/api/sessions/{project}").json()) == 2

    assert alice.post(f"/api/session/{project}", json=SESSION).status_code == 400
    assert alice.put(url, json={"name": "d1"}).status_code == 400
    changed = alice.put(url, json={"name": "run-1", "analyst": "B"}).json()
    assert changed["analyst"] == "B"
    assert changed["units"] == SESSION["units"]  # omitted fields are kept
    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"units": {"Cr": "ppmv"}},
        {"detection_limits": {"Cr": 0}},
        {"detection_limits": {"Cr": "inf"}},
        {"analysis_date": "March"},
    ],
)
def test_session_validation(alice, ids, change):
    url = f"/api/session/{ids['project_id']}"
    assert alice.post(url, json=SESSION | change).status_code == 422


def test_records_keep_session_and_meta(alice, ids, base):
    session = ids["session_id"]
    meta = {"units": {"Cr": "ppm"}, "detection_limits": {"Cr": 5.0}, "methods": {}}
    body = {"values": {"Cr": 10}, "meta": meta, "session_id": session}
    spot = create(alice, f"/api/spot/{base}", body | {"label": "m1"})
    (bulk,) = create(alice, f"/api/bulks/{base}", [body | {"label": "m1"}])
    profile = create(
        alice,
        f"/api/profile/{base}",
        {"label": "m1", "mineral": "Grt", "session_id": session},
    )
    point = create(
        alice,
        f"/api/profilespot/{base}/{profile['id']}",
        {"index": 0, "values": {}, "meta": meta},
    )
    for record in (spot, bulk):
        assert record["meta"] == meta and record["session_id"] == session
    assert profile["session_id"] == session and point["meta"] == meta

    # deleting the session keeps the analyses
    alice.delete(f"/api/session/{ids['project_id']}/{session}")
    kept = alice.get(f"/api/spot/{base}/{spot['id']}").json()
    assert kept["session_id"] is None and kept["meta"] == meta


@pytest.mark.parametrize(
    "kind, collection, body",
    [
        ("spot", "spots", {"label": "z", "values": {}}),
        ("bulk", "bulks", {"label": "z", "values": {}}),
        ("profile", None, {"label": "z", "mineral": "Grt"}),
    ],
)
def test_session_of_another_project_is_refused(
    alice, bob, ids, base, kind, collection, body
):
    other = create(bob, "/api/project/", {"name": "B"})["id"]
    foreign = create(bob, f"/api/session/{other}", {"name": "s"})["id"]
    body = body | {"session_id": foreign}
    url = f"/api/{kind}/{base}"
    assert alice.post(url, json=body).status_code == 404
    if collection:
        assert alice.post(f"/api/{collection}/{base}", json=[body]).status_code == 404
    existing = f"{url}/{ids[f'{kind}_id']}"
    assert alice.put(existing, json=body).status_code == 404
    assert alice.get(existing).json()["session_id"] is None


def test_records_say_who_made_them_and_when(alice, bob, ids, base):
    project = f"/api/project/{ids['project_id']}"
    alice.put(f"{project}/adduser", json={"username": "bob", "role": "editor"})
    (spot,) = create(bob, f"/api/spots/{base}", [{"label": "who", "values": {}}])
    assert spot["created_by"] == "bob"
    assert spot["created_at"] == spot["updated_at"] is not None

    url = f"/api/spot/{base}/{spot['id']}"
    changed = alice.put(url, json={"label": "who", "values": {"a": 1}}).json()
    assert changed["created_by"] == "bob"
    assert changed["created_at"] == spot["created_at"]
    assert changed["updated_at"] > spot["updated_at"]
    for url in (project, f"/api/sample/{base}", f"/api/bulk/{base}/{ids['bulk_id']}"):
        assert alice.get(url).json()["created_by"] == "alice", url
