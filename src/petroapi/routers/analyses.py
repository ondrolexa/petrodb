from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from petroapi.deps import DB, OwnedProject
from petroapi.minerals import normalize_mineral
from petroapi.models import Profile, Sample, Spot
from petroapi.schema import AnalysisSchema

router = APIRouter()

# ---------------------------------- ANALYSES


def analysis(kind: str, record, sample: Sample, **fields) -> AnalysisSchema:
    own = {
        name: getattr(record, name)
        for name in AnalysisSchema.model_fields
        if hasattr(record, name)
    }
    return AnalysisSchema.model_validate(
        own
        | fields
        | {"kind": kind, "sample_id": sample.id, "sample_name": sample.name}
    )


@router.get("/analyses/{project_id}", response_model=list[AnalysisSchema])
def get_analyses(
    project: OwnedProject,
    db: DB,
    sample_id: int | None = None,
    mineral: str | None = None,
):
    """Spots and profile spots of a project, sample by sample.

    Within a sample the spots come first, then each profile in its own order.
    """
    samples = select(Sample).where(Sample.project_id == project.id)
    if sample_id is not None:
        samples = samples.where(Sample.id == sample_id)
    found = db.scalars(samples.order_by(Sample.id)).all()
    if sample_id is not None and not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found"
        )
    ids = [sample.id for sample in found]

    spots = select(Spot).where(Spot.sample_id.in_(ids)).order_by(Spot.id)
    profiles = (
        select(Profile)
        .where(Profile.sample_id.in_(ids))
        .options(selectinload(Profile.spots))
        .order_by(Profile.id)
    )
    if mineral is not None:
        wanted = normalize_mineral(mineral)
        spots = spots.where(Spot.mineral == wanted)
        profiles = profiles.where(Profile.mineral == wanted)

    by_sample: dict[int, list[AnalysisSchema]] = {i: [] for i in ids}
    samples_by_id = {sample.id: sample for sample in found}
    for spot in db.scalars(spots):
        sample = samples_by_id[spot.sample_id]
        by_sample[sample.id].append(analysis("spot", spot, sample))
    for profile in db.scalars(profiles):
        sample = samples_by_id[profile.sample_id]
        by_sample[sample.id] += [
            analysis(
                "profile",
                point,
                sample,
                profile_id=profile.id,
                label=profile.label,
                mineral=profile.mineral,
                session_id=profile.session_id,
            )
            for point in sorted(profile.spots, key=lambda p: p.index)
        ]
    return [record for sample in ids for record in by_sample[sample]]
