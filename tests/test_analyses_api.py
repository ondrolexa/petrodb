"""All analyses at once, search by query parameter and batch conflicts."""

import pytest
from conftest import create


@pytest.fixture
def base(ids):
    return f"{ids['project_id']}/{ids['sample_id']}"


def test_analyses(alice, ids, base):
    project = ids["project_id"]
    url = f"/api/analyses/{project}"
    create(alice, f"/api/spot/{base}", {"label": "b1", "mineral": "Bt", "values": {}})
    profile = f"/api/profilespot/{base}/{ids['profile_id']}"
    create(alice, profile, {"index": -1, "values": {"SiO2": 2}})
    second = create(alice, f"/api/sample/{project}", {"name": "S2"})["id"]
    create(
        alice,
        f"/api/spot/{project}/{second}",
        {"label": "g1", "mineral": "garnet", "values": {}},
    )

    everything = alice.get(url).json()
    assert [
        (a["sample_name"], a["kind"], a["label"], a["index"]) for a in everything
    ] == [
        ("S1", "spot", "g1", None),
        ("S1", "spot", "b1", None),
        ("S1", "profile", "p1", -1),
        ("S1", "profile", "p1", 0),
        ("S2", "spot", "g1", None),
    ]
    point = everything[2]
    assert point["mineral"] == "Grt" and point["profile_id"] == ids["profile_id"]
    assert point["values"] == {"SiO2": 2.0} and point["created_by"] == "alice"

    garnet = alice.get(url, params={"mineral": "garnet"}).json()
    assert [a["label"] for a in garnet] == ["g1", "p1", "p1", "g1"]
    only = alice.get(url, params={"sample_id": second}).json()
    assert [a["sample_name"] for a in only] == ["S2"]
    assert alice.get(url, params={"mineral": "Ky"}).json() == []


def test_analyses_do_not_reach_into_another_project(alice, bob, ids):
    own = create(bob, "/api/project/", {"name": "B"})["id"]
    url = f"/api/analyses/{own}"
    assert bob.get(url, params={"sample_id": ids["sample_id"]}).status_code == 404
    assert bob.get(url).json() == []


def test_search_by_query_finds_names_with_slashes(alice, bob):
    project = create(alice, "/api/project/", {"name": "A/B"})["id"]
    sample = create(alice, f"/api/sample/{project}", {"name": "S/1"})["id"]
    base = f"{project}/{sample}"
    spot = create(alice, f"/api/spot/{base}", {"label": "g/1", "values": {}})["id"]
    profile = create(alice, f"/api/profile/{base}", {"label": "p/1", "mineral": "Grt"})[
        "id"
    ]
    for url, params, expected in [
        ("/api/search/project", {"name": "A/B"}, project),
        (f"/api/search/sample/{project}", {"name": "S/1"}, sample),
        (f"/api/search/spot/{base}", {"label": "g/1"}, spot),
        (f"/api/search/profile/{base}", {"label": "p/1"}, profile),
    ]:
        assert alice.get(url, params=params).json()["id"] == expected, url
        missing = {key: "x/y" for key in params}
        assert alice.get(url, params=missing).status_code == 404, url
        assert bob.get(url, params=params).status_code == 404, url


# collection, key, taken key, new key
BATCHES = [
    ("spots", "label", "g1", "g2"),
    ("areas", "label", "a1", "a2"),
    ("profilespots", "index", 0, 1),
]


@pytest.fixture(params=BATCHES, ids=lambda batch: batch[0])
def batch(request, alice, ids, base):
    collection, key, taken, new = request.param
    url = f"/api/{collection}/{base}"
    if collection == "profilespots":
        url += f"/{ids['profile_id']}"
    return url, key, taken, new


def test_skip_existing(alice, batch):
    url, key, taken, new = batch
    items = [{key: taken, "values": {"a": 1}}, {key: new, "values": {"a": 1}}]
    response = alice.post(url, params={"on_conflict": "skip"}, json=items)
    assert [r[key] for r in response.json()] == [new]
    stored = {r[key]: r["values"] for r in alice.get(url).json()}
    assert stored == {taken: {"SiO2": 38.0}, new: {"a": 1.0}}


def test_overwrite_existing(alice, batch):
    url, key, taken, new = batch
    before = alice.get(url).json()[0]
    meta = {"units": {"a": "ppm"}, "detection_limits": {}, "methods": {}}
    items = [{key: taken, "values": {"a": 1}, "meta": meta}, {key: new, "values": {}}]
    written = alice.post(url, params={"on_conflict": "overwrite"}, json=items).json()
    assert [r[key] for r in written] == [taken, new]
    assert written[0]["id"] == before["id"]
    assert written[0]["values"] == {"a": 1.0} and written[0]["meta"] == meta
    assert written[0]["created_at"] == before["created_at"]
    assert len(alice.get(url).json()) == 2

    # fields left out are kept, except the metadata of replaced values
    again = alice.post(
        url, params={"on_conflict": "overwrite"}, json=[{key: taken, "values": {}}]
    ).json()[0]
    assert again["meta"] is None
    assert again.get("mineral") == before.get("mineral")


@pytest.mark.parametrize("mode", ["skip", "overwrite"])
def test_repeats_within_a_request_are_always_rejected(alice, batch, mode):
    url, key, _, new = batch
    items = [{key: new, "values": {}}] * 2
    response = alice.post(url, params={"on_conflict": mode}, json=items)
    assert response.status_code == 400
    assert len(alice.get(url).json()) == 1


def test_unknown_conflict_mode(alice, batch):
    url, *_ = batch
    assert alice.post(url, params={"on_conflict": "merge"}, json=[]).status_code == 422
