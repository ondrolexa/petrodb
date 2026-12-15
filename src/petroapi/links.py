"""Records an analysis, profile or grain may point to."""

from collections.abc import Iterable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi.models import (
    AnalyticalSession,
    Grain,
    Import,
    Profile,
    Sample,
)

# field -> (model, column of its owner, attribute of the sample that must match)
_LINKS = {
    "session_id": (AnalyticalSession, "project_id", "project_id", "Session"),
    "import_id": (Import, "project_id", "project_id", "Import"),
    "grain_id": (Grain, "sample_id", "id", "Grain"),
    "host_grain_id": (Grain, "sample_id", "id", "Host grain"),
    "profile_id": (Profile, "sample_id", "id", "Profile"),
}


def check_links(db: Session, sample: Sample, items: Iterable) -> None:
    """Reject items that point outside their project or sample."""
    items = list(items)
    for field, (model, owner, attribute, what) in _LINKS.items():
        wanted = {getattr(item, field, None) for item in items} - {None}
        if not wanted:
            continue
        found = db.scalars(
            select(model.id).where(
                getattr(model, owner) == getattr(sample, attribute),
                model.id.in_(wanted),
            )
        )
        if wanted - set(found):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found"
            )
