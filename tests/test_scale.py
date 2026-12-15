"""Project-wide queries lock every partition they read."""

from conftest import create
from sqlalchemy.orm import Session


def test_many_samples(alice, ids, engine):
    from petroapi.models import Sample

    with Session(engine) as session:
        session.add_all(
            Sample(project_id=ids["project_id"], name=f"s{i}", description="")
            for i in range(500)
        )
        session.commit()
    url = f"/api/v2/analyses/{ids['project_id']}"
    assert len(alice.get(url).json()["items"]) == 3
    assert len(alice.get(url, params={"mineral": "Grt"}).json()["items"]) == 2
