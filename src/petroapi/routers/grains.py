from fastapi import APIRouter, HTTPException, status

from petroapi.deps import DB, ProjectSample
from petroapi.links import check_links
from petroapi.minerals import check_minerals
from petroapi.models import Grain, Sample
from petroapi.schema import GrainCreateSchema, GrainSchema

router = APIRouter()

# ---------------------------------- GRAIN


def find(db: DB, sample: Sample, grain_id: int) -> Grain:
    grain = db.query(Grain).filter_by(sample_id=sample.id, id=grain_id).first()
    if grain is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Grain not found"
        )
    return grain


def check_label_is_free(db: DB, sample: Sample, label: str) -> None:
    if db.query(Grain).filter_by(sample_id=sample.id, label=label).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Grain with same label already exists",
        )


def check_grain(db: DB, sample: Sample, grain: GrainCreateSchema, current, custom):
    check_links(db, sample, [grain])
    check_minerals([grain], custom, stored=lambda _: current and current.mineral)


@router.post("/grain/{project_id}/{sample_id}", response_model=GrainSchema)
def create_grain(
    sample: ProjectSample,
    grain: GrainCreateSchema,
    db: DB,
    allow_custom_mineral: bool = False,
):
    check_label_is_free(db, sample, grain.label)
    check_grain(db, sample, grain, None, allow_custom_mineral)
    new_grain = Grain(**grain.model_dump(), sample_id=sample.id)
    db.add(new_grain)
    db.commit()
    db.refresh(new_grain)
    return new_grain


@router.get("/grains/{project_id}/{sample_id}", response_model=list[GrainSchema])
def get_grains(sample: ProjectSample, db: DB):
    return db.query(Grain).filter_by(sample_id=sample.id).order_by(Grain.id)


@router.get("/grain/{project_id}/{sample_id}/{grain_id}", response_model=GrainSchema)
def get_grain(sample: ProjectSample, grain_id: int, db: DB):
    return find(db, sample, grain_id)


@router.put("/grain/{project_id}/{sample_id}/{grain_id}", response_model=GrainSchema)
def update_grain(
    sample: ProjectSample,
    grain_id: int,
    update: GrainCreateSchema,
    db: DB,
    allow_custom_mineral: bool = False,
):
    grain = find(db, sample, grain_id)
    if update.label != grain.label:
        check_label_is_free(db, sample, update.label)
    check_grain(db, sample, update, grain, allow_custom_mineral)
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(grain, field, value)
    db.commit()
    db.refresh(grain)
    return grain


@router.delete(
    "/grain/{project_id}/{sample_id}/{grain_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_grain(sample: ProjectSample, grain_id: int, db: DB):
    db.delete(find(db, sample, grain_id))
    db.commit()
