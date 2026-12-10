from fastapi import APIRouter, HTTPException, status

from petroapi.batch import OnConflict, create_batch
from petroapi.deps import DB, ProjectSample
from petroapi.models import Bulk
from petroapi.schema import BulkCreateSchema, BulkSchema
from petroapi.sessions import check_sessions

router = APIRouter()

# ---------------------------------- BULK


# CREATE Sample Bulk
@router.post("/bulk/{project_id}/{sample_id}", response_model=BulkSchema)
def create_bulk(sample: ProjectSample, bulk: BulkCreateSchema, db: DB):
    check_sessions(db, sample.project_id, [bulk])
    if (
        db.query(Bulk)
        .filter_by(sample_id=sample.id)
        .filter_by(label=bulk.label)
        .first()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bulk with same label already exists",
        )
    new_bulk = Bulk(**bulk.model_dump())
    sample.bulks.append(new_bulk)
    db.add(sample)
    db.commit()
    db.refresh(new_bulk)
    return new_bulk


# CREATE Sample Bulks
@router.post("/bulks/{project_id}/{sample_id}", response_model=list[BulkSchema])
def create_bulks(
    sample: ProjectSample,
    bulks: list[BulkCreateSchema],
    db: DB,
    on_conflict: OnConflict = "error",
):
    check_sessions(db, sample.project_id, bulks)
    return create_batch(
        db, Bulk, BulkSchema, bulks, "label", on_conflict, sample_id=sample.id
    )


# READ All Sample Bulks
@router.get("/bulks/{project_id}/{sample_id}", response_model=list[BulkSchema])
def get_bulks(sample: ProjectSample, db: DB):
    return db.query(Bulk).filter_by(sample_id=sample.id)


# READ Single Sample Bulk
@router.get("/bulk/{project_id}/{sample_id}/{bulk_id}", response_model=BulkSchema)
def get_bulk(sample: ProjectSample, bulk_id: int, db: DB):
    bulk = db.query(Bulk).filter_by(sample_id=sample.id, id=bulk_id).first()
    if bulk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Bulk not found"
        )
    return bulk


# UPDATE Sample Bulk
@router.put("/bulk/{project_id}/{sample_id}/{bulk_id}", response_model=BulkSchema)
def update_bulk(
    sample: ProjectSample, bulk_id: int, bulk_update: BulkCreateSchema, db: DB
):
    check_sessions(db, sample.project_id, [bulk_update])
    bulk = db.query(Bulk).filter_by(sample_id=sample.id, id=bulk_id).first()
    if bulk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Bulk not found"
        )
    for field, value in bulk_update.model_dump(exclude_unset=True).items():
        setattr(bulk, field, value)

    db.commit()
    db.refresh(bulk)
    return bulk


# DELETE Sample Bulk
@router.delete(
    "/bulk/{project_id}/{sample_id}/{bulk_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_bulk(sample: ProjectSample, bulk_id: int, db: DB):
    bulk = db.query(Bulk).filter_by(sample_id=sample.id, id=bulk_id).first()
    if bulk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Bulk not found"
        )
    db.delete(bulk)
    db.commit()
