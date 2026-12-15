"""Analytical sessions, column metadata and who made what."""

import pytest
from conftest import create

SESSION = {
    "name": "run-1",
    "analysis_date": "2026-03-12",
    "method": "EMPA",
    "instrument": "JXA-8530F",
    "laboratory": "Bratislava",
    "analyst": "A. Analyst",
    "conditions": {"accelerating_voltage_kV": 15, "beam_current_nA": 20},
    "channels": [
        {"name": "SiO2", "unit": "wt%"},
        {"name": "Cr", "unit": "ppm", "detection_limit": 120.0, "method": "WDS"},
    ],
}


@pytest.fixture
def base(ids):
    return f"{ids['project_id']}/{ids['sample_id']}"


def test_session_crud(alice, ids):
    project = ids["project_id"]
    session = create(alice, f"/api/v2/session/{project}", SESSION)
    url = f"/api/v2/session/{project}/{session['id']}"
    assert [c["name"] for c in session["channels"]] == ["SiO2", "Cr"]
    assert session["channels"][1]["detection_limit"] == 120.0
    assert session["channels"][0]["quantity"] == "concentration"
    assert session["created_by"] == "alice"
    assert alice.get(url).json() == session
    assert len(alice.get(f"/api/v2/sessions/{project}").json()) == 2

    again = alice.post(f"/api/v2/session/{project}", json=SESSION)
    assert again.status_code == 400
    assert alice.put(url, json={"name": "d1"}).status_code == 400
    changed = alice.put(url, json={"name": "run-1", "analyst": "B"}).json()
    assert changed["analyst"] == "B"
    assert changed["channels"] == session["channels"]  # omitted fields are kept
    new = [{"name": "Cr", "unit": "wt%"}, {"name": "La", "unit": "ppm"}]
    changed = alice.put(url, json={"name": "run-1", "channels": new}).json()
    assert [(c["name"], c["unit"]) for c in changed["channels"]] == [
        ("Cr", "wt%"),
        ("La", "ppm"),
    ]
    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"method": "microprobe"},
        {"channels": [{"name": "Cr", "unit": "ppmv"}]},
        {"channels": [{"name": "Cr", "detection_limit": 0}]},
        {"channels": [{"name": "Cr", "detection_limit": "inf"}]},
        {"channels": [{"name": "Cr"}, {"name": "Cr"}]},
        {"analysis_date": "March"},
    ],
)
def test_session_validation(alice, ids, change):
    url = f"/api/v2/session/{ids['project_id']}"
    assert alice.post(url, json=SESSION | change).status_code == 422


def test_analyses_keep_session_and_overrides(alice, ids, base):
    session = ids["session_id"]
    overrides = {"units": {"Cr": "ppm"}, "detection_limits": {}, "methods": {}}
    body = {"kind": "spot", "label": "m1", "values": {"Cr": 10}}
    body |= {"session_id": session, "overrides": overrides}
    (spot,) = create(alice, f"/api/v2/analyses/{base}", [body])
    assert spot["overrides"] == overrides and spot["session_id"] == session

    # deleting the session keeps the analyses
    alice.delete(f"/api/v2/session/{ids['project_id']}/{session}")
    kept = alice.get(f"/api/v2/analysis/{base}/{spot['id']}").json()
    assert kept["session_id"] is None and kept["overrides"] == overrides


@pytest.mark.parametrize("field", ["session_id", "import_id", "grain_id", "profile_id"])
def test_links_into_another_project_are_refused(alice, bob, ids, base, field):
    other = create(bob, "/api/v2/project/", {"name": "B"})["id"]
    sample = create(bob, f"/api/v2/sample/{other}", {"name": "S"})["id"]
    theirs = f"{other}/{sample}"
    url, what = {
        "session_id": (f"/api/v2/session/{other}", {"name": "s"}),
        "import_id": (f"/api/v2/import/{other}", {}),
        "grain_id": (f"/api/v2/grain/{theirs}", {"label": "g"}),
        "profile_id": (f"/api/v2/profile/{theirs}", {"label": "p"}),
    }[field]
    foreign = create(bob, url, what)["id"]
    body = {"kind": "spot", "label": "z", "values": {}, field: foreign}
    if field == "profile_id":
        body = {"kind": "profile", "point_index": 7, "values": {}, field: foreign}
    response = alice.post(f"/api/v2/analyses/{base}", json=[body])
    assert response.status_code == 404, response.text
    if field != "profile_id":
        existing = f"/api/v2/analysis/{base}/{ids['analysis_id']}"
        assert alice.patch(existing, json={field: foreign}).status_code == 404
        assert alice.get(existing).json()[field] is None


def test_records_say_who_made_them_and_when(alice, bob, ids, base):
    project = f"/api/v2/project/{ids['project_id']}"
    alice.put(f"{project}/adduser", json={"username": "bob", "role": "editor"})
    body = {"kind": "spot", "label": "who", "values": {}}
    (spot,) = create(bob, f"/api/v2/analyses/{base}", [body])
    assert spot["created_by"] == "bob"
    assert spot["created_at"] == spot["updated_at"] is not None

    url = f"/api/v2/analysis/{base}/{spot['id']}"
    changed = alice.patch(url, json={"values": {"a": 1}}).json()
    assert changed["created_by"] == "bob"
    assert changed["created_at"] == spot["created_at"]
    assert changed["updated_at"] > spot["updated_at"]
    for url in (
        project,
        f"/api/v2/sample/{base}",
        f"/api/v2/analysis/{base}/{ids['bulk_id']}",
    ):
        assert alice.get(url).json()["created_by"] == "alice", url
