"""Every sample has a partition of `analyses`, which goes with it."""

from concurrent.futures import ThreadPoolExecutor

from conftest import create
from sqlalchemy import text


def partitions(engine) -> set[str]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT inhrelid::regclass::text FROM pg_inherits"
                " WHERE inhparent = 'analyses'::regclass"
            )
        )
        return {name for (name,) in rows}


def count(engine, table: str) -> int:
    with engine.connect() as connection:
        return connection.scalar(text(f"SELECT count(*) FROM {table}"))


def test_analyses_go_into_the_partition_of_their_sample(alice, ids, engine):
    name = f"analyses_s{ids['sample_id']}"
    assert partitions(engine) == {name}
    assert count(engine, name) == 3


def test_deleting_a_sample_drops_only_its_partition(alice, ids, engine):
    project = ids["project_id"]
    second = create(alice, f"/api/v2/sample/{project}", {"name": "S2"})["id"]
    create(
        alice,
        f"/api/v2/analyses/{project}/{second}",
        [{"kind": "spot", "label": "g1", "values": {}}],
    )
    response = alice.delete(f"/api/v2/sample/{project}/{ids['sample_id']}")
    assert response.status_code == 204, response.text
    assert partitions(engine) == {f"analyses_s{second}"}
    assert count(engine, "analyses") == 1
    assert count(engine, "grains") == count(engine, "profiles") == 0


def test_deleting_a_project_drops_its_partitions(alice, ids, engine):
    create(alice, f"/api/v2/sample/{ids['project_id']}", {"name": "S2"})
    response = alice.delete(f"/api/v2/project/{ids['project_id']}")
    assert response.status_code == 204, response.text
    assert partitions(engine) == set()


def test_refused_sample_leaves_no_partition(alice, ids, engine):
    url = f"/api/v2/sample/{ids['project_id']}"
    assert alice.post(url, json={"name": "S1"}).status_code == 400
    assert partitions(engine) == {f"analyses_s{ids['sample_id']}"}


def test_samples_created_at_once(alice, ids, engine):
    url = f"/api/v2/sample/{ids['project_id']}"
    with ThreadPoolExecutor(8) as pool:
        responses = list(
            pool.map(lambda i: alice.post(url, json={"name": f"c{i}"}), range(24))
        )
    assert [r.status_code for r in responses] == [200] * 24
    assert len(partitions(engine)) == 25


def test_only_the_partition_of_the_sample_is_read(alice, ids, engine):
    create(alice, f"/api/v2/sample/{ids['project_id']}", {"name": "S2"})
    with engine.connect() as connection:
        query = "EXPLAIN SELECT * FROM analyses WHERE sample_id IN (:id)"
        plan = "\n".join(connection.scalars(text(query), {"id": ids["sample_id"]}))
    assert f"analyses_s{ids['sample_id']}" in plan
    assert plan.count("analyses_s") <= 2  # the table and its index
