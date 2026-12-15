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
    sample = create(alice, f"/api/v2/sample/{ids['project_id']}", SAMPLE)
    assert sample | SAMPLE == sample
    url = f"/api/v2/sample/{ids['project_id']}/{sample['id']}"
    changed = alice.put(url, json={"name": "S2", "lithology": "mylonite"}).json()
    assert changed["lithology"] == "mylonite" and changed["locality"] == "Mnich"


@pytest.mark.parametrize(
    "change", [{"latitude": 91}, {"longitude": -181}, {"igsn": "x" * 65}]
)
def test_sample_information_validation(alice, ids, change):
    url = f"/api/v2/sample/{ids['project_id']}"
    assert alice.post(url, json=SAMPLE | change).status_code == 422


def spot(label="m", **fields) -> dict:
    return {"kind": "spot", "label": label, "values": {}} | fields


def post(client, base, *items, **params):
    return client.post(f"/api/v2/analyses/{base}", json=list(items), params=params)


def test_positions(alice, ids, base):
    position = {"x": -1200.5, "y": 0.0, "z": 3.0}
    (record,) = post(alice, base, spot(**position)).json()
    assert record | position == record
    point = {
        "kind": "profile",
        "profile_id": ids["profile_id"],
        "point_index": 1,
        "distance": 12.5,
        "values": {},
    } | position
    (record,) = post(alice, base, point).json()
    assert record | position == record and record["distance"] == 12.5


@pytest.mark.parametrize("position", [{"x": "nan"}, {"distance": -1}])
def test_position_validation(alice, base, position):
    assert post(alice, base, spot(**position)).status_code == 422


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
    (record,) = post(alice, base, spot(mineral=typed)).json()
    assert record["mineral"] == stored


def test_minerals_in_profiles_and_filters(alice, ids, base):
    profile = f"/api/v2/profile/{base}/{ids['profile_id']}"
    point = {"kind": "profile", "profile_id": ids["profile_id"], "point_index": 1}
    post(alice, base, point | {"mineral": "plagioclase", "values": {}})
    assert alice.get(profile).json()["minerals"] == ["Grt", "Pl"]
    url = f"/api/v2/analyses/{ids['project_id']}"
    for name in ("Grt", "garnet", "grt"):
        found = alice.get(url, params={"mineral": name}).json()["items"]
        assert [a["mineral"] for a in found] == ["Grt", "Grt"], name


def test_unknown_mineral_is_rejected(alice, base):
    body = {"label": "m", "mineral": "granet"}
    for response in (
        post(alice, base, spot(mineral="granet")),
        alice.post(f"/api/v2/grain/{base}", json=body),
    ):
        assert response.status_code == 422
        assert "Did you mean Garnet" in response.json()["detail"]


def test_custom_mineral_is_stored_when_asked(alice, base):
    (record,) = post(
        alice, base, spot(mineral=" Stuff "), allow_custom_mineral=True
    ).json()
    assert record["mineral"] == "Stuff"
    grain = create(
        alice,
        f"/api/v2/grain/{base}?allow_custom_mineral=true",
        {"label": "m", "mineral": "Stuff"},
    )
    assert grain["mineral"] == "Stuff"


def test_batch_with_unknown_mineral_writes_nothing(alice, ids, base):
    items = [
        spot("a", mineral="garnet"),
        spot("b", mineral="stuff"),
        spot("c", mineral="thing"),
    ]
    response = post(alice, base, *items)
    assert response.status_code == 422
    assert "'stuff'" in response.json()["detail"]
    assert "'thing'" in response.json()["detail"]
    url = f"/api/v2/analyses/{ids['project_id']}?kind=spot"
    assert [s["label"] for s in alice.get(url).json()["items"]] == ["g1"]
    written = post(alice, base, *items, allow_custom_mineral=True).json()
    assert [s["mineral"] for s in written] == ["Grt", "stuff", "thing"]


def test_old_custom_mineral_stays_editable(alice, base):
    (record,) = post(
        alice, base, spot(mineral="stuff"), allow_custom_mineral=True
    ).json()
    url = f"/api/v2/analysis/{base}/{record['id']}"
    body = {"mineral": "stuff", "values": {"SiO2": 1}}
    changed = alice.patch(url, json=body)
    assert changed.status_code == 200, changed.text
    assert alice.patch(url, json={"mineral": "other"}).status_code == 422
    assert alice.patch(url, json={"mineral": "bi"}).json()["mineral"] == "Bt"
    # batches: only what is written is checked
    post(alice, base, spot("o", mineral="stuff"), allow_custom_mineral=True)
    for mode in ("overwrite", "skip"):
        response = post(alice, base, spot("o", mineral="stuff"), on_conflict=mode)
        assert response.status_code == 200, response.text
