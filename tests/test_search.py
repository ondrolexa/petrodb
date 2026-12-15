from urllib.parse import quote

from conftest import create


def test_search(alice, ids):
    project, sample = ids["project_id"], ids["sample_id"]
    for url, expected in [
        ("/api/v2/search/project/P1", project),
        (f"/api/v2/search/sample/{project}/S1", sample),
        (f"/api/v2/search/profile/{project}/{sample}/p1", ids["profile_id"]),
    ]:
        assert alice.get(url).json()["id"] == expected, url
        assert alice.get(url + "x").status_code == 404, url


def test_names_with_reserved_characters(alice):
    name = "A#1? 50%"
    project = create(alice, "/api/v2/project/", {"name": name})
    assert alice.get(f"/api/v2/search/project/{quote(name, safe='')}").json() == project
