from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi.deps import DB, CurrentUser, OwnedProject
from petroapi.models import AnalyticalSession, Import
from petroapi.schema import ImportCreateSchema, ImportSchema

router = APIRouter()

# ---------------------------------- IMPORT


def read(db: Session, record: Import) -> ImportSchema:
    result = ImportSchema.model_validate(record)
    if record.sha256:
        result.duplicate_of = list(
            db.scalars(
                select(Import.id)
                .where(
                    Import.project_id == record.project_id,
                    Import.sha256 == record.sha256,
                    Import.id < record.id,
                )
                .order_by(Import.id)
            )
        )
    return result


@router.post("/import/{project_id}", response_model=ImportSchema)
def create_import(
    project: OwnedProject, data: ImportCreateSchema, user: CurrentUser, db: DB
):
    if data.session_id is not None and not db.scalar(
        select(AnalyticalSession.id).where(
            AnalyticalSession.project_id == project.id,
            AnalyticalSession.id == data.session_id,
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Session not found"
        )
    record = Import(**data.model_dump(), project_id=project.id, imported_by_id=user.id)
    db.add(record)
    db.commit()
    db.refresh(record)
    return read(db, record)


@router.get("/imports/{project_id}", response_model=list[ImportSchema])
def get_imports(project: OwnedProject, db: DB):
    records = db.scalars(
        select(Import).where(Import.project_id == project.id).order_by(Import.id)
    )
    return [read(db, record) for record in records.all()]
