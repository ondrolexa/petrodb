from conftest import create


def test_crud_and_unique_names(alice):
    first = create(alice, "/api/v2/project/", {"name": "P1"})["id"]
    second = create(alice, "/api/v2/project/", {"name": "P2"})["id"]
    sample = create(alice, f"/api/v2/sample/{first}", {"name": "S1"})
    url = f"/api/v2/sample/{first}/{sample['id']}"

    assert alice.get(url).json() == sample
    assert alice.get(f"/api/v2/samples/{first}").json() == [sample]
    assert alice.post(f"/api/v2/sample/{first}", json={"name": "S1"}).status_code == 400
    create(alice, f"/api/v2/sample/{second}", {"name": "S1"})

    create(alice, f"/api/v2/sample/{first}", {"name": "S2"})
    assert alice.put(url, json={"name": "S2"}).status_code == 409
    assert alice.put(url, json={"name": "S3"}).json()["name"] == "S3"

    assert alice.delete(url).status_code == 204
    assert alice.get(url).status_code == 404
