from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from petroapi.deps import DB, AdministeredProject, CurrentUser, OwnedProject
from petroapi.models import Project, User, users_projects
from petroapi.roles import get_role, has_other_owner, set_role
from petroapi.schema import (
    MemberCreateSchema,
    MemberSchema,
    ProjectCreateSchema,
    ProjectSchema,
    UserNameSchema,
)

router = APIRouter()

# ---------------------------------- PROJECT


def check_name_is_free(
    db: DB, name: str, users: list[User], project_id: int, detail: str
) -> None:
    """Reject `name` if one of `users` has another project with that name."""
    if (
        db.query(Project)
        .where(Project.users.any(User.id.in_([u.id for u in users])))
        .where(Project.name == name, Project.id != project_id)
        .first()
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


# CREATE Project
@router.post("/project/", response_model=ProjectSchema)
def create_project(project: ProjectCreateSchema, user: CurrentUser, db: DB):
    if (
        db.query(Project)
        .where(Project.users.any(id=user.id))
        .filter_by(name=project.name)
        .first()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project with same name already exists",
        )

    new_project = Project(**project.model_dump(), users=[user])
    db.add(new_project)
    db.flush()
    set_role(db, new_project.id, user.id, "owner")
    db.commit()
    db.refresh(new_project)
    return new_project


# READ All Projects
@router.get("/projects/", response_model=list[ProjectSchema])
def get_projects(user: CurrentUser, db: DB):
    return db.query(Project).where(Project.users.any(id=user.id))


# READ Single Project
@router.get("/project/{project_id}", response_model=ProjectSchema)
def get_project(project: OwnedProject):
    return project


# UPDATE Project
@router.put("/project/{project_id}", response_model=ProjectSchema)
def update_project(
    project: AdministeredProject, project_update: ProjectCreateSchema, db: DB
):
    if project_update.name != project.name:
        check_name_is_free(
            db,
            project_update.name,
            project.users,
            project.id,
            "A project member already has a project with this name",
        )
    for field, value in project_update.model_dump(exclude_unset=True).items():
        setattr(project, field, value)

    db.commit()
    db.refresh(project)
    return project


# READ Project members
@router.get("/project/{project_id}/members", response_model=list[MemberSchema])
def get_members(project: OwnedProject, db: DB):
    return db.execute(
        select(User.username, users_projects.c.role)
        .join(users_projects)
        .where(users_projects.c.project_id == project.id)
        .order_by(User.username)
    ).all()


def find_user(db: DB, username: str) -> User:
    user = db.query(User).filter_by(username=username).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    return user


# ADD USER Project
@router.put("/project/{project_id}/adduser", response_model=ProjectSchema)
def adduser_project(project: AdministeredProject, member: MemberCreateSchema, db: DB):
    new_user = find_user(db, member.username)
    if new_user in project.users:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already in project",
        )
    check_name_is_free(
        db,
        project.name,
        [new_user],
        project.id,
        "User already has a project with this name",
    )
    project.users.append(new_user)
    db.flush()
    set_role(db, project.id, new_user.id, member.role)
    db.commit()
    db.refresh(project)
    return project


# CHANGE ROLE of a Project member
@router.put("/project/{project_id}/setrole", response_model=MemberSchema)
def setrole_project(project: AdministeredProject, member: MemberSchema, db: DB):
    user = find_user(db, member.username)
    role = get_role(db, project.id, user.id)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Username not in project"
        )
    if (
        role == "owner"
        and member.role != "owner"
        and not has_other_owner(db, project.id, user.id)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The project needs another owner first",
        )
    set_role(db, project.id, user.id, member.role)
    db.commit()
    return member


# REMOVE USER Project
@router.put("/project/{project_id}/removeuser", response_model=ProjectSchema)
def removeuser_project(
    project: AdministeredProject, user_update: UserNameSchema, user: CurrentUser, db: DB
):
    user_todel = find_user(db, user_update.username)
    if user_todel.id == user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove yourself",
        )
    if user_todel not in project.users:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username not in project",
        )
    project.users.remove(user_todel)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


# DELETE Project
@router.delete("/project/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project: AdministeredProject, db: DB):
    db.delete(project)
    db.commit()
