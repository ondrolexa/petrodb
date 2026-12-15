import operator

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from petroapi.batch import OnConflict, apply, existing_records, key, write_batch
from petroapi.deps import DB, OwnedProject, ProjectSample
from petroapi.links import check_links
from petroapi.minerals import check_minerals, normalize_mineral
from petroapi.models import Analysis, AnalyticalSession, Grain, Profile, Sample
from petroapi.schema import (
    AnalysisCreateSchema,
    AnalysisPageSchema,
    AnalysisSchema,
    AnalysisUpdateSchema,
    Kind,
    Quality,
    Setting,
)

router = APIRouter()

# ---------------------------------- ANALYSES

_OPERATORS = {
    "gt": operator.gt,
    "ge": operator.ge,
    "lt": operator.lt,
    "le": operator.le,
    "eq": operator.eq,
}


def condition(where: str):
    """``"SiO2:gt:45"`` as a filter on the stored numbers."""
    try:
        column, name, number = where.rsplit(":", 2)
        return _OPERATORS[name](Analysis.values[column].as_float(), float(number))
    except ValueError, KeyError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Filter {where!r} is not column:gt|ge|lt|le|eq:number",
        ) from None


def cursor(after: str) -> tuple[int, int]:
    try:
        sample_id, analysis_id = map(int, after.split(":"))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Not a page cursor: {after!r}",
        ) from None
    return sample_id, analysis_id


def read(db: Session, records: list[Analysis]) -> list[AnalysisSchema]:
    """Records with the names they take from their sample and profile."""
    samples = dict(
        db.execute(
            select(Sample.id, Sample.name).where(
                Sample.id.in_({r.sample_id for r in records})
            )
        ).all()
    )
    profiles = dict(
        db.execute(
            select(Profile.id, Profile.label).where(
                Profile.id.in_({r.profile_id for r in records} - {None})
            )
        ).all()
    )
    result = []
    for record in records:
        item = AnalysisSchema.model_validate(record)
        item.sample_name = samples[record.sample_id]
        item.profile_label = profiles.get(record.profile_id)
        result.append(item)
    return result


@router.get("/analyses/{project_id}", response_model=AnalysisPageSchema)
def get_analyses(
    project: OwnedProject,
    db: DB,
    sample_id: list[int] | None = Query(None),
    kind: list[Kind] | None = Query(None),
    mineral: str | None = None,
    label: str | None = None,
    setting: Setting | None = None,
    grain_id: int | None = None,
    profile_id: int | None = None,
    session_id: int | None = None,
    quality: Quality | None = None,
    where: list[str] | None = Query(None),
    after: str | None = None,
    limit: int = Query(5000, ge=1, le=20000),
):
    """Analyses of a project, ordered by sample and then as they were added."""
    ids = set(
        db.scalars(select(Sample.id).where(Sample.project_id == project.id)).all()
    )
    if sample_id is not None:
        if not set(sample_id) <= ids:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found"
            )
        ids = set(sample_id)

    # the sample ids let PostgreSQL skip the other partitions
    query = select(Analysis).where(Analysis.sample_id.in_(ids))
    if kind:
        query = query.where(Analysis.kind.in_(kind))
    if mineral is not None:
        query = query.where(Analysis.mineral == normalize_mineral(mineral))
    for column, value in (
        (Analysis.label, label),
        (Analysis.grain_id, grain_id),
        (Analysis.profile_id, profile_id),
        (Analysis.session_id, session_id),
        (Analysis.quality, quality),
    ):
        if value is not None:
            query = query.where(column == value)
    if setting is not None:
        query = query.where(
            Analysis.grain_id.in_(select(Grain.id).where(Grain.setting == setting))
        )
    for text in where or []:
        query = query.where(condition(text))
    if after is not None:
        query = query.where(tuple_(Analysis.sample_id, Analysis.id) > cursor(after))
    records = db.scalars(
        query.order_by(Analysis.sample_id, Analysis.id).limit(limit + 1)
    ).all()

    page = records[:limit]
    sessions = db.scalars(
        select(AnalyticalSession)
        .where(AnalyticalSession.id.in_({r.session_id for r in page} - {None}))
        .order_by(AnalyticalSession.id)
    ).all()
    following = None
    if len(records) > limit:
        following = f"{page[-1].sample_id}:{page[-1].id}"
    return {"items": read(db, page), "sessions": sessions, "next": following}


# CREATE Sample Analyses
@router.post("/analyses/{project_id}/{sample_id}", response_model=list[AnalysisSchema])
def create_analyses(
    sample: ProjectSample,
    analyses: list[AnalysisCreateSchema],
    db: DB,
    on_conflict: OnConflict = "error",
    allow_custom_mineral: bool = False,
):
    check_links(db, sample, analyses)
    existing = existing_records(db, sample.id, analyses)

    def stored(item):
        record = existing.get(key(item))
        return record.mineral if record else None

    check_minerals(
        # a skipped record is not written
        [i for i in analyses if on_conflict != "skip" or key(i) not in existing],
        allow_custom_mineral,
        stored=stored,
    )
    written = write_batch(db, sample.id, analyses, existing, on_conflict)
    # serialize before commit expires the objects and each needs a reload
    result = read(db, written)
    db.commit()
    return result


def find(db: Session, sample: Sample, analysis_id: int) -> Analysis:
    record = db.scalar(
        select(Analysis).where(
            Analysis.sample_id == sample.id, Analysis.id == analysis_id
        )
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found"
        )
    return record


# READ Single Analysis
@router.get(
    "/analysis/{project_id}/{sample_id}/{analysis_id}", response_model=AnalysisSchema
)
def get_analysis(sample: ProjectSample, analysis_id: int, db: DB):
    return read(db, [find(db, sample, analysis_id)])[0]


# UPDATE Analysis
@router.patch(
    "/analysis/{project_id}/{sample_id}/{analysis_id}", response_model=AnalysisSchema
)
def update_analysis(
    sample: ProjectSample,
    analysis_id: int,
    update: AnalysisUpdateSchema,
    db: DB,
    allow_custom_mineral: bool = False,
):
    record = find(db, sample, analysis_id)
    check_links(db, sample, [update])
    check_minerals([update], allow_custom_mineral, stored=lambda _: record.mineral)
    changes = update.model_dump(exclude_unset=True)
    for required, kinds in (
        ("values", ("spot", "bulk", "profile")),
        ("quality", ("spot", "bulk", "profile")),
        ("label", ("spot", "bulk")),
        ("point_index", ("profile",)),
    ):
        if required in changes and changes[required] is None and record.kind in kinds:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{required} cannot be empty",
            )
    if record.kind != "profile" and changes.get("point_index") is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only a profile point has a point_index",
        )
    apply(record, changes)
    db.commit()
    db.refresh(record)
    return read(db, [record])[0]


# DELETE Analysis
@router.delete(
    "/analysis/{project_id}/{sample_id}/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_analysis(sample: ProjectSample, analysis_id: int, db: DB):
    db.delete(find(db, sample, analysis_id))
    db.commit()
