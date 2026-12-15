from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi import storage
from petroapi.deps import DB, OwnedProject
from petroapi.models import AnalyticalSession, Project, Sample, StoredFile
from petroapi.schema import FileKind, FileSchema, FileUpdateSchema

router = APIRouter()

# ---------------------------------- FILE


def check_owned(db: Session, project: Project, sample_id, session_id) -> None:
    """Reject a sample or session of another project."""
    for model, value, what in (
        (Sample, sample_id, "Sample"),
        (AnalyticalSession, session_id, "Session"),
    ):
        if value is not None and not db.scalar(
            select(model.id).where(model.project_id == project.id, model.id == value)
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found"
            )


def find(db: Session, project: Project, file_id: int) -> StoredFile:
    record = db.scalar(
        select(StoredFile).where(
            StoredFile.project_id == project.id, StoredFile.id == file_id
        )
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        )
    return record


Finite = Annotated[float | None, Form(allow_inf_nan=False)]


@router.post("/file/{project_id}", response_model=FileSchema)
def upload_file(
    project: OwnedProject,
    db: DB,
    file: Annotated[UploadFile, File()],
    kind: Annotated[FileKind, Form()],
    sample_id: Annotated[int | None, Form()] = None,
    session_id: Annotated[int | None, Form()] = None,
    element: Annotated[str | None, Form(max_length=16)] = None,
    pixel_size_um: Annotated[float | None, Form(gt=0, allow_inf_nan=False)] = None,
    origin_x_um: Finite = None,
    origin_y_um: Finite = None,
    rotation_deg: Finite = None,
    comment: Annotated[str | None, Form()] = None,
):
    check_owned(db, project, sample_id, session_id)
    try:
        sha256, size = storage.save(file.file)
    except storage.TooLarge:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File is too large"
        ) from None
    record = StoredFile(
        project_id=project.id,
        sample_id=sample_id,
        session_id=session_id,
        kind=kind,
        filename=PurePosixPath(file.filename or "file").name[-255:],
        sha256=sha256,
        size=size,
        media_type=(file.content_type or "")[:127] or None,
        element=element,
        pixel_size_um=pixel_size_um,
        origin_x_um=origin_x_um,
        origin_y_um=origin_y_um,
        rotation_deg=rotation_deg,
        comment=comment,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/files/{project_id}", response_model=list[FileSchema])
def get_files(
    project: OwnedProject,
    db: DB,
    sample_id: int | None = None,
    kind: FileKind | None = None,
):
    query = select(StoredFile).where(StoredFile.project_id == project.id)
    if sample_id is not None:
        query = query.where(StoredFile.sample_id == sample_id)
    if kind is not None:
        query = query.where(StoredFile.kind == kind)
    return db.scalars(query.order_by(StoredFile.id)).all()


@router.get("/file/{project_id}/{file_id}", response_model=FileSchema)
def get_file(project: OwnedProject, file_id: int, db: DB):
    return find(db, project, file_id)


@router.get("/file/{project_id}/{file_id}/content", response_class=FileResponse)
def download_file(project: OwnedProject, file_id: int, db: DB):
    record = find(db, project, file_id)
    stored = storage.path(record.sha256)
    if not stored.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The content of the file is missing from the server",
        )
    # always a download: an uploaded page must not run in the API's origin
    return FileResponse(
        stored,
        media_type=record.media_type or "application/octet-stream",
        filename=record.filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.patch("/file/{project_id}/{file_id}", response_model=FileSchema)
def update_file(project: OwnedProject, file_id: int, update: FileUpdateSchema, db: DB):
    record = find(db, project, file_id)
    changes = update.model_dump(exclude_unset=True)
    if "kind" in changes and changes["kind"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="kind cannot be empty",
        )
    check_owned(db, project, update.sample_id, update.session_id)
    for field, value in changes.items():
        setattr(record, field, value)
    db.commit()
    db.refresh(record)
    return record


@router.delete("/file/{project_id}/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_file(project: OwnedProject, file_id: int, db: DB):
    db.delete(find(db, project, file_id))
    db.commit()
