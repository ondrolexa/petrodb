"""Images, maps and reports."""

import hashlib

import pytest
from conftest import create

CONTENT = b"\x89PNG not really " * 100


def upload(client, ids, content=CONTENT, name="bse.png", **data):
    return client.post(
        f"/api/v2/file/{ids['project_id']}",
        files={"file": (name, content, "image/png")},
        data={"kind": "bse"} | data,
    )


def stored(content: bytes):
    from petroapi import storage

    return storage.path(hashlib.sha256(content).hexdigest())


def test_round_trip(alice, ids):
    fields = {
        "sample_id": ids["sample_id"],
        "session_id": ids["session_id"],
        "pixel_size_um": 0.5,
        "origin_x_um": -120.0,
        "origin_y_um": 40.0,
        "rotation_deg": 90.0,
        "comment": "rim",
    }
    response = upload(alice, ids, **fields)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record | fields == record
    assert record["size"] == len(CONTENT) and record["filename"] == "bse.png"
    assert record["sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert record["created_by"] == "alice"

    url = f"/api/v2/file/{ids['project_id']}/{record['id']}"
    download = alice.get(f"{url}/content")
    assert download.content == CONTENT
    assert download.headers["content-disposition"].startswith("attachment")
    changed = alice.patch(url, json={"comment": None, "element": "Mg"}).json()
    assert (changed["comment"], changed["element"]) == (None, "Mg")
    assert changed["pixel_size_um"] == 0.5
    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404
    assert stored(CONTENT).is_file()  # kept for older dumps


def test_list_and_filter(alice, ids):
    upload(alice, ids)
    url = f"/api/v2/files/{ids['project_id']}"
    assert [f["kind"] for f in alice.get(url).json()] == ["xray_map", "bse"]
    assert len(alice.get(url, params={"kind": "bse"}).json()) == 1
    only = alice.get(url, params={"sample_id": ids["sample_id"]}).json()
    assert [f["element"] for f in only] == ["Ca"]


def test_same_content_is_stored_once(alice, ids):
    first, second = (upload(alice, ids).json() for _ in range(2))
    assert first["id"] != second["id"] and first["sha256"] == second["sha256"]
    assert len(list(stored(CONTENT).parent.parent.glob(f"*/{first['sha256']}"))) == 1


@pytest.mark.parametrize(
    "data", [{"kind": "movie"}, {"pixel_size_um": 0}, {"origin_x_um": "inf"}]
)
def test_validation(alice, ids, data):
    assert upload(alice, ids, **data).status_code == 422


def test_too_large_is_not_stored(alice, ids, monkeypatch):
    from petroapi.settings import get_settings

    monkeypatch.setattr(get_settings(), "max_file_mb", 0)
    assert upload(alice, ids, content=b"big").status_code == 413
    assert not stored(b"big").exists()


def test_links_into_another_project_are_refused(alice, bob, ids):
    other = create(bob, "/api/v2/project/", {"name": "B"})["id"]
    foreign = create(bob, f"/api/v2/sample/{other}", {"name": "S"})["id"]
    assert upload(alice, ids, sample_id=foreign).status_code == 404
    url = f"/api/v2/file/{ids['project_id']}/{ids['file_id']}"
    assert alice.patch(url, json={"sample_id": foreign}).status_code == 404


def test_unused_content_is_collected(alice, ids, monkeypatch, capsys):
    from petroapi import files_gc

    record = upload(alice, ids).json()
    alice.delete(f"/api/v2/file/{ids['project_id']}/{record['id']}")
    files_gc.main()
    assert stored(CONTENT).is_file()  # too young
    monkeypatch.setattr(files_gc, "_MIN_AGE", -1)
    files_gc.main()
    assert not stored(CONTENT).exists()
    assert stored(b"pixels").is_file()  # still named by a record
