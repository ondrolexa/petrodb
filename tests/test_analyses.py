"""Spots, areas, profiles and profile spots."""

import pytest
from conftest import create

# kind: (collection, key field, body without the key)
KINDS = {
    "spot": ("spots", "label", {"mineral": "Grt", "values": {"SiO2": 1.0}}),
    "area": ("areas", "label", {"values": {"SiO2": 1.0}}),
    "profilespot": ("profilespots", "index", {"values": {"SiO2": 1.0}}),
}


@pytest.fixture(params=KINDS)
def records(request, alice, ids):
    kind = request.param
    collection, key, body = KINDS[kind]
    parent = f"{ids['project_id']}/{ids['sample_id']}"
    if kind == "profilespot":
        parent += f"/{ids['profile_id']}"

    class Records:
        one = f"/api/{kind}/{parent}"
        many = f"/api/{collection}/{parent}"
        existing = ids[f"{kind}_id"]
        taken = {"spot": "g1", "area": "a1", "profilespot": 0}[kind]

        def body(self, number, **changes):
            name = number if key == "index" else f"n{number}"
            return {key: name, **body, **changes}

        def count(self):
            return len(alice.get(self.many).json())

    records = Records()
    records.key = key
    return records


def test_crud(alice, records):
    record = create(alice, records.one, records.body(5))
    url = f"{records.one}/{record['id']}"
    assert alice.get(url).json() == record
    assert records.count() == 2

    changed = alice.put(url, json=records.body(5, values={"MgO": 2.0}))
    assert changed.json()["values"] == {"MgO": 2.0}

    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404
    assert records.count() == 1


def test_unique_within_parent(alice, records):
    duplicate = records.body(1, **{records.key: records.taken})
    assert alice.post(records.one, json=duplicate).status_code == 400
    record = create(alice, records.one, records.body(1))
    # renaming onto a sibling is caught by the database constraint
    url = f"{records.one}/{record['id']}"
    assert alice.put(url, json=duplicate).status_code == 409


def test_batch(alice, records):
    response = alice.post(records.many, json=[records.body(1), records.body(2)])
    assert response.status_code == 200
    created = response.json()
    assert [c[records.key] for c in created] == [
        records.body(n)[records.key] for n in (1, 2)
    ]
    assert all(c["id"] for c in created)
    assert records.count() == 3
    assert alice.post(records.many, json=[]).json() == []


def test_batch_is_all_or_nothing(alice, records):
    repeated = records.body(2)
    existing = records.body(1, **{records.key: records.taken})
    batch = [records.body(3), repeated, repeated, existing]
    response = alice.post(records.many, json=batch)
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert str(repeated[records.key]) in detail
    assert str(records.taken) in detail
    assert records.count() == 1


def test_values_keep_text_and_convert_numbers(alice, records):
    values = {"a": "<0.01", "b": "12.5", "c": 3, "d": "n.d."}
    record = create(alice, records.one, records.body(1, values=values))
    assert record["values"] == {"a": "<0.01", "b": 12.5, "c": 3.0, "d": "n.d."}


@pytest.mark.parametrize("value", ['"nan"', '"-inf"', "NaN", "Infinity", "1e400"])
def test_non_finite_values_are_rejected(alice, records, value):
    key = "9" if records.key == "index" else '"n9"'
    body = f'{{"{records.key}": {key}, "values": {{"SiO2": {value}}}}}'
    headers = {"Content-Type": "application/json"}
    for url, content in [(records.one, body), (records.many, f"[{body}]")]:
        response = alice.post(url, content=content, headers=headers)
        assert response.status_code == 422, response.text
    assert records.count() == 1


def test_spots_by_mineral(alice, ids):
    url = f"/api/spots/{ids['project_id']}/{ids['sample_id']}"
    assert [s["label"] for s in alice.get(f"{url}/Grt").json()] == ["g1"]
    assert alice.get(f"{url}/Bt").status_code == 404


def test_profile_crud(alice, ids):
    base = f"{ids['project_id']}/{ids['sample_id']}"
    body = {"label": "p2", "mineral": "Pl"}
    profile = create(alice, f"/api/profile/{base}", body)
    url = f"/api/profile/{base}/{profile['id']}"

    assert alice.get(url).json() == profile
    assert len(alice.get(f"/api/profiles/{base}").json()) == 2
    assert alice.post(f"/api/profile/{base}", json=body).status_code == 400
    assert alice.post(f"/api/profile/{base}", json={"label": "p3"}).status_code == 422
    assert alice.put(url, json=body | {"label": "p1"}).status_code == 409
    assert alice.put(url, json=body | {"mineral": "Kfs"}).json()["mineral"] == "Kfs"
    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404


def test_profile_spots_come_in_profile_order(alice, ids):
    url = "/api/profilespots/{project_id}/{sample_id}/{profile_id}".format(**ids)
    create(alice, url, [{"index": i, "values": {}} for i in (3, 1, 2)])
    assert [s["index"] for s in alice.get(url).json()] == [0, 1, 2, 3]
