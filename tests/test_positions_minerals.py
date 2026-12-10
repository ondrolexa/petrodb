"""Stage coordinates, sample information and mineral names."""

import pytest
from conftest import create

SAMPLE = {
    "name": "S2",
    "latitude": 49.18,
    "longitude": 20.06,
    "locality": "Mnich",
    "lithology": "eclogite",
    "igsn": "IEABC0001",
}


@pytest.fixture
def base(ids):
    return f"{ids['project_id']}/{ids['sample_id']}"


def test_sample_information(alice, ids):
    sample = create(alice, f"/api/sample/{ids['project_id']}", SAMPLE)
    assert sample | SAMPLE == sample
    url = f"/api/sample/{ids['project_id']}/{sample['id']}"
    changed = alice.put(url, json={"name": "S2", "lithology": "mylonite"}).json()
    assert changed["lithology"] == "mylonite" and changed["locality"] == "Mnich"


@pytest.mark.parametrize(
    "change", [{"latitude": 91}, {"longitude": -181}, {"igsn": "x" * 65}]
)
def test_sample_information_validation(alice, ids, change):
    url = f"/api/sample/{ids['project_id']}"
    assert alice.post(url, json=SAMPLE | change).status_code == 422


def test_positions(alice, ids, base):
    position = {"x": -1200.5, "y": 0.0, "z": 3.0}
    spot = create(alice, f"/api/spot/{base}", {"label": "p", "values": {}} | position)
    assert spot | position == spot
    point = create(
        alice,
        f"/api/profilespot/{base}/{ids['profile_id']}",
        {"index": 1, "values": {}, "distance": 12.5} | position,
    )
    assert point | position == point and point["distance"] == 12.5


@pytest.mark.parametrize("position", [{"x": "nan"}, {"distance": -1}])
def test_position_validation(alice, ids, base, position):
    url = f"/api/profilespot/{base}/{ids['profile_id']}"
    body = {"index": 1, "values": {}} | position
    assert alice.post(url, json=body).status_code == 422


@pytest.mark.parametrize(
    "typed, stored",
    [
        ("garnet", "Grt"),
        (" GRT ", "Grt"),
        ("K-feldspar", "Kfs"),
        ("sphene", "Ttn"),
        ("g", "Grt"),
        ("bi", "Bt"),
        ("", None),
        (None, None),
    ],
)
def test_mineral_names(alice, base, typed, stored):
    body = {"label": "m", "mineral": typed, "values": {}}
    assert create(alice, f"/api/spot/{base}", body)["mineral"] == stored


def test_minerals_in_profiles_and_filters(alice, base):
    body = {"label": "m", "mineral": "plagioclase"}
    assert create(alice, f"/api/profile/{base}", body)["mineral"] == "Pl"
    for name in ("Grt", "garnet", "grt"):
        assert alice.get(f"/api/spots/{base}/{name}").status_code == 200, name


def test_unknown_mineral_is_rejected(alice, base):
    body = {"label": "m", "mineral": "granet", "values": {}}
    for url in (f"/api/spot/{base}", f"/api/profile/{base}"):
        response = alice.post(url, json=body)
        assert response.status_code == 422, url
        assert "Did you mean Garnet" in response.json()["detail"]


def test_custom_mineral_is_stored_when_asked(alice, base):
    body = {"label": "m", "mineral": " Stuff ", "values": {}}
    for kind in ("spot", "profile"):
        url = f"/api/{kind}/{base}?allow_custom_mineral=true"
        assert create(alice, url, body)["mineral"] == "Stuff"


def test_batch_with_unknown_mineral_writes_nothing(alice, base):
    spots = [
        {"label": "a", "mineral": "garnet", "values": {}},
        {"label": "b", "mineral": "stuff", "values": {}},
        {"label": "c", "mineral": "thing", "values": {}},
    ]
    response = alice.post(f"/api/spots/{base}", json=spots)
    assert response.status_code == 422
    assert "'stuff'" in response.json()["detail"]
    assert "'thing'" in response.json()["detail"]
    assert [s["label"] for s in alice.get(f"/api/spots/{base}").json()] == ["g1"]
    url = f"/api/spots/{base}?allow_custom_mineral=true"
    assert [s["mineral"] for s in create(alice, url, spots)] == [
        "Grt",
        "stuff",
        "thing",
    ]


def test_old_custom_mineral_stays_editable(alice, base):
    body = {"label": "m", "mineral": "stuff", "values": {}}
    spot = create(alice, f"/api/spot/{base}?allow_custom_mineral=true", body)
    url = f"/api/spot/{base}/{spot['id']}"
    changed = alice.put(url, json=body | {"values": {"SiO2": 1}})
    assert changed.status_code == 200, changed.text
    assert alice.put(url, json=body | {"mineral": "other"}).status_code == 422
    assert alice.put(url, json=body | {"mineral": "bi"}).json()["mineral"] == "Bt"
    # batches: only what is written is checked
    old = {"label": "o", "mineral": "stuff", "values": {}}
    create(alice, f"/api/spot/{base}?allow_custom_mineral=true", old)
    for mode in ("overwrite", "skip"):
        response = alice.post(f"/api/spots/{base}?on_conflict={mode}", json=[old])
        assert response.status_code == 200, response.text


def test_profile_mineral_change_is_checked(alice, ids, base):
    url = f"/api/profile/{base}/{ids['profile_id']}"
    body = {"label": "p1", "mineral": "stuff"}
    assert alice.put(url, json=body).status_code == 422
    assert alice.put(url, json=body | {"mineral": "g"}).json()["mineral"] == "Grt"
