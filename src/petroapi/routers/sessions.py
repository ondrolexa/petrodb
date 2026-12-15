from fastapi import APIRouter, HTTPException, status

from petroapi.deps import DB, OwnedProject
from petroapi.models import AnalyticalSession, SessionChannel
from petroapi.schema import SessionCreateSchema, SessionSchema

router = APIRouter()

# ---------------------------------- ANALYTICAL SESSION


def find_session(db: DB, project_id: int, session_id: int) -> AnalyticalSession:
    session = (
        db.query(AnalyticalSession)
        .filter_by(project_id=project_id, id=session_id)
        .first()
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Session not found"
        )
    return session


def check_name_is_free(db: DB, project_id: int, name: str) -> None:
    if db.query(AnalyticalSession).filter_by(project_id=project_id, name=name).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session with same name already exists",
        )


@router.post("/session/{project_id}", response_model=SessionSchema)
def create_session(project: OwnedProject, session: SessionCreateSchema, db: DB):
    check_name_is_free(db, project.id, session.name)
    new_session = AnalyticalSession(
        **session.model_dump(exclude={"channels"}), project_id=project.id
    )
    new_session.channels = [SessionChannel(**c.model_dump()) for c in session.channels]
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return new_session


@router.get("/sessions/{project_id}", response_model=list[SessionSchema])
def get_sessions(project: OwnedProject, db: DB):
    return (
        db.query(AnalyticalSession)
        .filter_by(project_id=project.id)
        .order_by(AnalyticalSession.id)
    )


@router.get("/session/{project_id}/{session_id}", response_model=SessionSchema)
def get_session(project: OwnedProject, session_id: int, db: DB):
    return find_session(db, project.id, session_id)


@router.put("/session/{project_id}/{session_id}", response_model=SessionSchema)
def update_session(
    project: OwnedProject, session_id: int, update: SessionCreateSchema, db: DB
):
    session = find_session(db, project.id, session_id)
    if update.name != session.name:
        check_name_is_free(db, project.id, update.name)
    for field, value in update.model_dump(
        exclude_unset=True, exclude={"channels"}
    ).items():
        setattr(session, field, value)
    if "channels" in update.model_fields_set:
        session.channels = []
        db.flush()  # the old names must be gone before they are inserted again
        session.channels = [SessionChannel(**c.model_dump()) for c in update.channels]
    db.commit()
    db.refresh(session)
    return session


@router.delete(
    "/session/{project_id}/{session_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_session(project: OwnedProject, session_id: int, db: DB):
    db.delete(find_session(db, project.id, session_id))
    db.commit()
