from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from petroapi.auth import get_password_hash, verify_password
from petroapi.deps import DB, AdminUser, CurrentUser
from petroapi.models import Project, User, users_projects
from petroapi.roles import has_other_owner
from petroapi.schema import (
    PasswordChangeSchema,
    PasswordResetSchema,
    UserCreateSchema,
    UserSchema,
    UserUpdateSchema,
)

router = APIRouter()

# ---------------------------------- AUTH


# Create User
@router.post("/user/", response_model=UserSchema)
def create_user(new_user: UserCreateSchema, admin: AdminUser, db: DB):
    if db.query(User).filter_by(username=new_user.username).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered",
        )
    db_user = User(
        username=new_user.username,
        email=new_user.email,
        hashed_password=get_password_hash(new_user.password),
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


# READ All Users
@router.get("/users/", response_model=list[UserSchema])
def get_users(admin: AdminUser, db: DB):
    return db.query(User).order_by(User.id)


# ---------------------------------- OWN ACCOUNT


@router.get("/user/me", response_model=UserSchema)
def get_me(user: CurrentUser):
    return user


@router.put("/user/me", response_model=UserSchema)
def update_me(user: CurrentUser, update: UserUpdateSchema, db: DB):
    user.email = update.email
    db.commit()
    db.refresh(user)
    return user


@router.put("/user/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(user: CurrentUser, change: PasswordChangeSchema, db: DB):
    if not verify_password(change.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is wrong",
        )
    user.hashed_password = get_password_hash(change.new_password)
    db.commit()


# ---------------------------------- ADMINISTRATION


def find_user(db: DB, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    return user


@router.put("/user/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(user_id: int, reset: PasswordResetSchema, admin: AdminUser, db: DB):
    find_user(db, user_id).hashed_password = get_password_hash(reset.new_password)
    db.commit()


def orphaned_projects(db: DB, user_id: int) -> list[str]:
    """Shared projects that would be left without an owner without this user."""
    owned = db.scalars(
        select(Project)
        .join(users_projects)
        .where(users_projects.c.user_id == user_id, users_projects.c.role == "owner")
    )
    return [
        project.name
        for project in owned
        if len(project.users) > 1 and not has_other_owner(db, project.id, user_id)
    ]


@router.put("/user/{user_id}/deactivate", response_model=UserSchema)
def deactivate_user(user_id: int, admin: AdminUser, db: DB):
    user = find_user(db, user_id)
    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate yourself",
        )
    if names := orphaned_projects(db, user.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is the only owner of shared projects: " + ", ".join(names),
        )
    user.is_active = False
    db.commit()
    db.refresh(user)
    return user


@router.put("/user/{user_id}/activate", response_model=UserSchema)
def activate_user(user_id: int, admin: AdminUser, db: DB):
    user = find_user(db, user_id)
    user.is_active = True
    db.commit()
    db.refresh(user)
    return user
