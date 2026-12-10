from collections import Counter
from collections.abc import Sequence
from typing import Literal

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi.database import Base

# what a batch does with a record that is already there
OnConflict = Literal["error", "skip", "overwrite"]


def create_batch(
    db: Session,
    model: type[Base],
    schema: type[BaseModel],
    items: Sequence[BaseModel],
    key: str,
    on_conflict: OnConflict = "error",
    **parent: int,
) -> list[BaseModel]:
    """Insert several children of one parent in a single transaction.

    `key` is the field that must be unique within the parent. A value of it
    repeated in `items` is always rejected, and nothing is written then. A
    record that already exists is rejected too (``"error"``), left as it is
    and not returned (``"skip"``), or updated with the fields given
    (``"overwrite"``).
    """
    keys = [getattr(item, key) for item in items]
    column = getattr(model, key)
    conditions = [getattr(model, name) == value for name, value in parent.items()]
    existing = {
        getattr(obj, key): obj
        for obj in db.scalars(select(model).where(*conditions, column.in_(keys)))
    }
    duplicates = [
        k
        for k, n in Counter(keys).items()
        if n > 1 or (on_conflict == "error" and k in existing)
    ]
    if duplicates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Repeated or already existing {key}: "
            + ", ".join(map(str, duplicates)),
        )
    written = []
    for item in items:
        obj = existing.get(getattr(item, key))
        if obj is None:
            obj = model(**item.model_dump(), **parent)
            db.add(obj)
        elif on_conflict == "skip":
            continue
        else:
            changes = item.model_dump(exclude_unset=True)
            # column metadata describes the values it came with
            changes.setdefault("meta", None)
            for field, value in changes.items():
                setattr(obj, field, value)
        written.append(obj)
    db.flush()
    # serialize before commit expires the objects and each needs a reload
    result = [schema.model_validate(obj) for obj in written]
    db.commit()
    return result
