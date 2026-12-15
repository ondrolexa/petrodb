"""Spots, profile points and bulk analyses, which share one table."""

import pytest
from conftest import create


@pytest.fixture
def base(ids):
    return f"{ids['project_id']}/{ids['sample_id']}"


# the record of each kind in `ids`, and another of the same kind
KINDS = {
    "spot": ("analysis_id", {"label": "g1"}, {"label": "g2"}),
    "bulk": ("bulk_id", {"label": "a1"}, {"label": "a2"}),
    "profile": ("point_id", {"point_index": 0}, {"point_index": 1}),
}


@pytest.fixture(params=KINDS)
def kind(request, ids):
    name, taken, new = KINDS[request.param]
    common = {"kind": request.param, "values": {"a": 1}}
    if request.param == "profile":
        common["profile_id"] = ids["profile_id"]

    field = next(iter(taken))

    class Kind:
        existing = ids[name]
        key = field

        def taken(self, **changes):
            return common | KINDS[request.param][1] | changes

        def new(self, **changes):
            return common | KINDS[request.param][2] | changes

    return Kind()


def listing(client, ids, **params) -> list[dict]:
    url = f"/api/v2/analyses/{ids['project_id']}"
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_crud(alice, ids, base, kind):
    (record,) = create(alice, f"/api/v2/analyses/{base}", [kind.new()])
    url = f"/api/v2/analysis/{base}/{record['id']}"
    assert alice.get(url).json() == record
    assert len(listing(alice, ids, kind=record["kind"])) == 2

    changed = alice.patch(url, json={"values": {"MgO": 2.0}, "quality": "suspect"})
    assert changed.json()["values"] == {"MgO": 2.0}
    assert changed.json()["quality"] == "suspect"
    assert changed.json()[kind.key] == record[kind.key]

    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404
    assert len(listing(alice, ids, kind=record["kind"])) == 1


def test_batch_is_all_or_nothing(alice, ids, base, kind):
    url = f"/api/v2/analyses/{base}"
    batch = [kind.new(), kind.taken()]
    response = alice.post(url, json=batch)
    assert response.status_code == 400, response.text
    assert len(listing(alice, ids)) == 3


def test_renaming_onto_a_sibling_is_refused(alice, base, kind):
    (record,) = create(alice, f"/api/v2/analyses/{base}", [kind.new()])
    url = f"/api/v2/analysis/{base}/{record['id']}"
    taken = {kind.key: kind.taken()[kind.key]}
    assert alice.patch(url, json=taken).status_code == 409
    assert alice.patch(url, json={kind.key: None}).status_code == 422


def test_skip_existing(alice, base, kind):
    url = f"/api/v2/analyses/{base}"
    items = [kind.taken(), kind.new()]
    written = alice.post(url, params={"on_conflict": "skip"}, json=items).json()
    assert [r[kind.key] for r in written] == [kind.new()[kind.key]]
    old = alice.get(f"/api/v2/analysis/{base}/{kind.existing}").json()
    assert old["values"] == {"SiO2": 38.0}


def test_overwrite_existing(alice, base, kind):
    url = f"/api/v2/analyses/{base}"
    one = f"/api/v2/analysis/{base}/{kind.existing}"
    before = alice.get(one).json()
    item = kind.taken(below_dl={"Cr": 0.02}, comment="c")
    params = {"on_conflict": "overwrite"}
    (written,) = alice.post(url, params=params, json=[item]).json()
    assert written["id"] == kind.existing
    assert written["values"] == {"a": 1.0} and written["below_dl"] == {"Cr": 0.02}
    assert written["created_at"] == before["created_at"]

    # fields left out are kept, except what described the replaced values
    (again,) = alice.post(url, params=params, json=[kind.taken()]).json()
    assert again["below_dl"] is None
    assert again["comment"] == "c"
    assert again["mineral"] == before["mineral"]


@pytest.mark.parametrize("mode", ["skip", "overwrite"])
def test_repeats_within_a_request_are_always_rejected(alice, ids, base, kind, mode):
    url = f"/api/v2/analyses/{base}"
    response = alice.post(url, params={"on_conflict": mode}, json=[kind.new()] * 2)
    assert response.status_code == 400
    assert len(listing(alice, ids)) == 3


def test_labels_are_unique_per_kind(alice, base):
    # a bulk analysis may be called like a spot
    item = {"kind": "bulk", "label": "g1", "values": {}}
    create(alice, f"/api/v2/analyses/{base}", [item])


@pytest.mark.parametrize(
    "item",
    [
        {"kind": "spot", "values": {}},
        {"kind": "spot", "label": "x", "point_index": 1, "values": {}},
        {"kind": "profile", "point_index": 1, "values": {}},
        {"kind": "other", "label": "x", "values": {}},
        {"kind": "spot", "label": "x"},
        {"kind": "spot", "label": "x", "values": {"SiO2": "<0.01"}},
        {"kind": "spot", "label": "x", "values": {"Comment": "rim"}},
        {"kind": "spot", "label": "x", "values": {}, "uncertainties": {"a": -1}},
        {"kind": "spot", "label": "x", "values": {}, "correlations": {"a|b": 2}},
        {"kind": "spot", "label": "x", "values": {}, "Comment": "rim"},
    ],
)
def test_validation(alice, base, item):
    response = alice.post(f"/api/v2/analyses/{base}", json=[item])
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("value", ['"nan"', '"-inf"', "NaN", "Infinity", "1e400"])
def test_non_finite_values_are_rejected(alice, ids, base, value):
    body = f'[{{"kind": "spot", "label": "x", "values": {{"SiO2": {value}}}}}]'
    headers = {"Content-Type": "application/json"}
    response = alice.post(f"/api/v2/analyses/{base}", content=body, headers=headers)
    assert response.status_code == 422, response.text
    assert len(listing(alice, ids)) == 3


def test_metadata_round_trip(alice, ids, base):
    record = create(
        alice,
        f"/api/v2/import/{ids['project_id']}",
        {"filename": "a.xlsx", "sha256": "0" * 64, "source": {"lab": "x"}},
    )
    again = create(alice, f"/api/v2/import/{ids['project_id']}", {"sha256": "0" * 64})
    assert again["duplicate_of"] == [record["id"]]
    fields = {
        "grain_id": ids["grain_id"],
        "import_id": record["id"],
        "session_id": ids["session_id"],
        "point_no": 12,
        "analysed_at": "2026-03-12T10:30:00Z",
        "comment": "rim",
        "uncertainties": {"SiO2": 0.2},
        "below_dl": {"BaO": 0.02, "F": None},
        "correlations": {"Pb207/U235|Pb206/U238": 0.8},
        "reported_total": 99.5,
        "extra": {"Line": "001"},
    }
    item = {"kind": "spot", "label": "full", "values": {"SiO2": "38.5"}} | fields
    (written,) = create(alice, f"/api/v2/analyses/{base}", [item])
    assert written | fields == written
    assert written["values"] == {"SiO2": 38.5}
    assert written["sample_name"] == "S1"


def test_filters(alice, ids, base):
    second = create(alice, f"/api/v2/sample/{ids['project_id']}", {"name": "S2"})["id"]
    grain = create(
        alice, f"/api/v2/grain/{base}", {"label": "i", "setting": "inclusion"}
    )["id"]
    create(
        alice,
        f"/api/v2/analyses/{ids['project_id']}/{second}",
        [{"kind": "spot", "label": "g1", "values": {"SiO2": 55, "K2O": 9}}],
    )
    create(
        alice,
        f"/api/v2/analyses/{base}",
        [{"kind": "spot", "label": "i1", "grain_id": grain, "values": {}}],
    )

    def labels(**params):
        return [a["label"] for a in listing(alice, ids, **params)]

    assert labels() == ["g1", "a1", None, "i1", "g1"]
    assert labels(sample_id=second) == ["g1"]
    assert labels(kind=["bulk", "profile"]) == ["a1", None]
    assert labels(setting="inclusion") == ["i1"]
    assert labels(grain_id=grain) == ["i1"]
    assert labels(where=["SiO2:gt:40", "K2O:le:9"]) == ["g1"]
    assert labels(where="SiO2:le:38") == ["g1", "a1", None]
    assert labels(profile_id=ids["profile_id"]) == [None]
    assert listing(alice, ids, profile_id=ids["profile_id"])[0]["profile_label"] == "p1"
    url = f"/api/v2/analyses/{ids['project_id']}"
    for bad in ({"where": "SiO2>4"}, {"where": "SiO2:like:4"}, {"after": "x"}):
        assert alice.get(url, params=bad).status_code == 422, bad
    assert alice.get(url, params={"sample_id": 999}).status_code == 404


def test_pages(alice, ids):
    url = f"/api/v2/analyses/{ids['project_id']}"
    first = alice.get(url, params={"limit": 2}).json()
    assert len(first["items"]) == 2 and first["next"]
    second = alice.get(url, params={"limit": 2, "after": first["next"]}).json()
    assert len(second["items"]) == 1 and second["next"] is None
    assert [a["id"] for a in first["items"] + second["items"]] == [
        ids["analysis_id"],
        ids["bulk_id"],
        ids["point_id"],
    ]


def test_sessions_come_with_the_page(alice, ids, base):
    item = {"kind": "spot", "label": "s", "session_id": ids["session_id"]}
    create(alice, f"/api/v2/analyses/{base}", [item | {"values": {}}])
    page = alice.get(f"/api/v2/analyses/{ids['project_id']}").json()
    assert [s["name"] for s in page["sessions"]] == ["d1"]
