"""Roles of project members."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from petroapi.models import User, users_projects

# every role can do what the ones before it can
ROLES = ("viewer", "editor", "owner")


def allows(role: str, needed: str) -> bool:
    return ROLES.index(role) >= ROLES.index(needed)


def get_role(db: Session, project_id: int, user_id: int) -> str | None:
    """The user's role in the project, or None if not a member."""
    return db.scalar(
        select(users_projects.c.role).where(
            users_projects.c.project_id == project_id,
            users_projects.c.user_id == user_id,
        )
    )


def set_role(db: Session, project_id: int, user_id: int, role: str) -> None:
    db.execute(
        users_projects.update()
        .where(
            users_projects.c.project_id == project_id,
            users_projects.c.user_id == user_id,
        )
        .values(role=role)
    )


def has_other_owner(db: Session, project_id: int, user_id: int) -> bool:
    """True if an active owner besides `user_id` is left to run the project."""
    return bool(
        db.scalar(
            select(func.count())
            .select_from(users_projects.join(User))
            .where(
                users_projects.c.project_id == project_id,
                users_projects.c.user_id != user_id,
                users_projects.c.role == "owner",
                User.is_active,
            )
        )
    )
