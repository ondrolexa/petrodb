from collections import Counter
from collections.abc import Sequence
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from petroapi.models import Analysis
from petroapi.schema import AnalysisCreateSchema

# what a batch does with a record that is already there
OnConflict = Literal["error", "skip", "overwrite"]

# data that describes particular values, and goes when they are replaced
_WITH_VALUES = ("uncertainties", "below_dl", "correlations", "overrides")


def key(record: AnalysisCreateSchema | Analysis) -> tuple:
    """What must be unique within a sample."""
    if record.kind == "profile":
        return ("profile", record.profile_id, record.point_index)
    return (record.kind, record.label)


def describe(k: tuple) -> str:
    if k[0] == "profile":
        return f"point {k[2]} of profile {k[1]}"
    return f"{k[0]} {k[1]}"


def existing_records(
    db: Session, sample_id: int, items: Sequence[AnalysisCreateSchema]
) -> dict[tuple, Analysis]:
    """The records of a sample that the items would collide with."""
    labels = {i.label for i in items if i.kind != "profile"}
    profiles = {i.profile_id for i in items if i.kind == "profile"}
    found = db.scalars(
        select(Analysis).where(
            Analysis.sample_id == sample_id,
            or_(Analysis.label.in_(labels), Analysis.profile_id.in_(profiles)),
        )
    )
    return {key(record): record for record in found}


def write_batch(
    db: Session,
    sample_id: int,
    items: Sequence[AnalysisCreateSchema],
    existing: dict[tuple, Analysis],
    on_conflict: OnConflict = "error",
) -> list[Analysis]:
    """Add the analyses of a sample, without committing.

    A key repeated in `items` is always rejected, and nothing is written then.
    A record that already exists is rejected too (``"error"``), left as it is
    and not returned (``"skip"``), or updated with the fields given
    (``"overwrite"``).
    """
    duplicates = [
        k
        for k, n in Counter(map(key, items)).items()
        if n > 1 or (on_conflict == "error" and k in existing)
    ]
    if duplicates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Repeated or already existing: "
            + ", ".join(map(describe, duplicates)),
        )
    written = []
    for item in items:
        record = existing.get(key(item))
        if record is None:
            record = Analysis(**item.model_dump(), sample_id=sample_id)
            db.add(record)
        elif on_conflict == "skip":
            continue
        else:
            apply(record, item.model_dump(exclude_unset=True))
        written.append(record)
    db.flush()
    return written


def apply(record: Analysis, changes: dict) -> None:
    if "values" in changes:
        changes = dict.fromkeys(_WITH_VALUES) | changes
    for field, value in changes.items():
        setattr(record, field, value)
