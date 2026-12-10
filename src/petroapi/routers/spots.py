from fastapi import APIRouter, HTTPException, status

from petroapi.batch import OnConflict, create_batch
from petroapi.deps import DB, ProjectSample
from petroapi.minerals import check_minerals, normalize_mineral
from petroapi.models import Spot
from petroapi.schema import SpotCreateSchema, SpotSchema
from petroapi.sessions import check_sessions

router = APIRouter()

# ---------------------------------- SPOT


# CREATE Sample Spot
@router.post("/spot/{project_id}/{sample_id}", response_model=SpotSchema)
def create_spot(
    sample: ProjectSample,
    spot: SpotCreateSchema,
    db: DB,
    allow_custom_mineral: bool = False,
):
    check_sessions(db, sample.project_id, [spot])
    check_minerals([spot], allow_custom_mineral)
    if (
        db.query(Spot)
        .filter_by(sample_id=sample.id)
        .filter_by(label=spot.label)
        .first()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Spot with same label already exists",
        )
    new_spot = Spot(**spot.model_dump())
    sample.spots.append(new_spot)
    db.add(sample)
    db.commit()
    db.refresh(new_spot)
    return new_spot


# CREATE Sample Spots
@router.post("/spots/{project_id}/{sample_id}", response_model=list[SpotSchema])
def create_spots(
    sample: ProjectSample,
    spots: list[SpotCreateSchema],
    db: DB,
    on_conflict: OnConflict = "error",
    allow_custom_mineral: bool = False,
):
    check_sessions(db, sample.project_id, spots)
    existing = dict(
        db.query(Spot.label, Spot.mineral).filter_by(sample_id=sample.id).all()
    )
    check_minerals(
        # a skipped record is not written
        [s for s in spots if on_conflict != "skip" or s.label not in existing],
        allow_custom_mineral,
        stored=lambda s: existing.get(s.label),
    )
    return create_batch(
        db, Spot, SpotSchema, spots, "label", on_conflict, sample_id=sample.id
    )


# READ All Sample Spots
@router.get("/spots/{project_id}/{sample_id}", response_model=list[SpotSchema])
def get_spots(sample: ProjectSample, db: DB):
    return db.query(Spot).filter_by(sample_id=sample.id)


# READ Sample Spots by mineral
@router.get(
    "/spots/{project_id}/{sample_id}/{mineral}", response_model=list[SpotSchema]
)
def get_spots_by_mineral(sample: ProjectSample, mineral: str, db: DB):
    mineral = normalize_mineral(mineral)
    spots = db.query(Spot).filter_by(sample_id=sample.id, mineral=mineral).all()
    if not spots:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mineral not found"
        )
    return spots


# READ Single Sample Spot
@router.get("/spot/{project_id}/{sample_id}/{spot_id}", response_model=SpotSchema)
def get_spot(sample: ProjectSample, spot_id: int, db: DB):
    spot = db.query(Spot).filter_by(sample_id=sample.id, id=spot_id).first()
    if spot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found"
        )
    return spot


# UPDATE Sample Spot
@router.put("/spot/{project_id}/{sample_id}/{spot_id}", response_model=SpotSchema)
def update_spot(
    sample: ProjectSample,
    spot_id: int,
    spot_update: SpotCreateSchema,
    db: DB,
    allow_custom_mineral: bool = False,
):
    check_sessions(db, sample.project_id, [spot_update])
    spot = db.query(Spot).filter_by(sample_id=sample.id, id=spot_id).first()
    if spot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found"
        )
    check_minerals([spot_update], allow_custom_mineral, stored=lambda _: spot.mineral)
    for field, value in spot_update.model_dump(exclude_unset=True).items():
        setattr(spot, field, value)

    db.commit()
    db.refresh(spot)
    return spot


# DELETE Sample Spot
@router.delete(
    "/spot/{project_id}/{sample_id}/{spot_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_spot(sample: ProjectSample, spot_id: int, db: DB):
    spot = db.query(Spot).filter_by(sample_id=sample.id, id=spot_id).first()
    if spot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found"
        )
    db.delete(spot)
    db.commit()
