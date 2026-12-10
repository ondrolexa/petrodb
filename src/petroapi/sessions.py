from collections.abc import Iterable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi.models import AnalyticalSession


def check_sessions(db: Session, project_id: int, items: Iterable) -> None:
    """Reject items that point to a session outside the project."""
    wanted = {item.session_id for item in items} - {None}
    if not wanted:
        return
    found = db.scalars(
        select(AnalyticalSession.id).where(
            AnalyticalSession.project_id == project_id,
            AnalyticalSession.id.in_(wanted),
        )
    )
    if wanted - set(found):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Session not found"
        )
