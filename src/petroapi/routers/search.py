from fastapi import APIRouter, HTTPException, status

from petroapi.deps import DB, CurrentUser, OwnedProject, ProjectSample
from petroapi.models import Profile, Project, Sample, Spot
from petroapi.schema import ProfileSchema, ProjectSchema, SampleSchema, SpotSchema

router = APIRouter()

# ---------------------------------- SEARCH


@router.get("/search/project/{project_name}", response_model=ProjectSchema)
def get_project(project_name: str, user: CurrentUser, db: DB):
    project = (
        db.query(Project)
        .where(Project.users.any(id=user.id))
        .filter_by(name=project_name)
        .first()
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    return project


@router.get("/search/sample/{project_id}/{sample_name}", response_model=SampleSchema)
def get_sample(project_id: int, sample_name: str, user: CurrentUser, db: DB):
    sample = (
        db.query(Sample)
        .join(Project)
        .where(Project.users.any(id=user.id))
        .filter(Project.id == project_id)
        .filter(Sample.name == sample_name)
        .first()
    )
    if sample is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found"
        )
    return sample


@router.get("/search/spot/{project_id}/{sample_id}/{label}", response_model=SpotSchema)
def get_spot(project_id: int, sample_id: int, label: str, user: CurrentUser, db: DB):
    spot = (
        db.query(Spot)
        .join(Sample)
        .join(Project)
        .where(Project.users.any(id=user.id))
        .filter(Project.id == project_id)
        .filter(Sample.id == sample_id)
        .filter(Spot.label == label)
        .first()
    )
    if spot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found"
        )
    return spot


@router.get(
    "/search/profile/{project_id}/{sample_id}/{label}", response_model=ProfileSchema
)
def get_profile(project_id: int, sample_id: int, label: str, user: CurrentUser, db: DB):
    profile = (
        db.query(Profile)
        .join(Sample)
        .join(Project)
        .where(Project.users.any(id=user.id))
        .filter(Project.id == project_id)
        .filter(Sample.id == sample_id)
        .filter(Profile.label == label)
        .first()
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found"
        )
    return profile


# The routes below take the name as a query parameter, so it may contain "/".


def found(record, what: str):
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found"
        )
    return record


@router.get("/search/project", response_model=ProjectSchema)
def get_project_by_name(name: str, user: CurrentUser, db: DB):
    return get_project(name, user, db)


@router.get("/search/sample/{project_id}", response_model=SampleSchema)
def get_sample_by_name(project: OwnedProject, name: str, db: DB):
    sample = db.query(Sample).filter_by(project_id=project.id, name=name).first()
    return found(sample, "Sample")


@router.get("/search/spot/{project_id}/{sample_id}", response_model=SpotSchema)
def get_spot_by_label(sample: ProjectSample, label: str, db: DB):
    spot = db.query(Spot).filter_by(sample_id=sample.id, label=label).first()
    return found(spot, "Spot")


@router.get("/search/profile/{project_id}/{sample_id}", response_model=ProfileSchema)
def get_profile_by_label(sample: ProjectSample, label: str, db: DB):
    profile = db.query(Profile).filter_by(sample_id=sample.id, label=label).first()
    return found(profile, "Profile")
