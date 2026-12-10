from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from petroapi.auth import get_current_user
from petroapi.database import get_db
from petroapi.models import Profile, Project, Sample, User
from petroapi.roles import allows, get_role

CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]


def get_admin_user(user: CurrentUser) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an administrator can do this",
        )
    return user


AdminUser = Annotated[User, Depends(get_admin_user)]


def require_role(db: Session, project_id: int, user: User, needed: str) -> None:
    """404 for non-members, 403 for members whose role is too low."""
    role = get_role(db, project_id, user.id)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    if not allows(role, needed):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This needs the {needed} role in the project",
        )


def get_owned_project(
    request: Request, project_id: int, user: CurrentUser, db: DB
) -> Project:
    """The project, if the user's role allows the request's method.

    Reading needs the viewer role and anything else the editor role, so a new
    route is protected without further code.
    """
    needed = "viewer" if request.method in ("GET", "HEAD") else "editor"
    require_role(db, project_id, user, needed)
    return db.get_one(Project, project_id)


OwnedProject = Annotated[Project, Depends(get_owned_project)]


def get_administered_project(
    project: OwnedProject, user: CurrentUser, db: DB
) -> Project:
    """For managing the project itself, which only owners may do."""
    # the lock keeps two owners from demoting each other at the same time
    db.get_one(Project, project.id, with_for_update=True)
    require_role(db, project.id, user, "owner")
    return project


AdministeredProject = Annotated[Project, Depends(get_administered_project)]


def get_project_sample(sample_id: int, project: OwnedProject, db: DB) -> Sample:
    sample = db.query(Sample).filter_by(project_id=project.id, id=sample_id).first()
    if sample is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found"
        )
    return sample


ProjectSample = Annotated[Sample, Depends(get_project_sample)]


def get_sample_profile(profile_id: int, sample: ProjectSample, db: DB) -> Profile:
    profile = db.query(Profile).filter_by(sample_id=sample.id, id=profile_id).first()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found"
        )
    return profile


SampleProfile = Annotated[Profile, Depends(get_sample_profile)]
