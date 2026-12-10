from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
    event,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    Mapped,
    Session,
    declared_attr,
    mapped_column,
    relationship,
)

from petroapi.database import Base

users_projects = Table(
    "users_projects",
    Base.metadata,
    Column(
        "user_id",
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    ),
    Column(
        "project_id",
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    ),
    Column("role", String(16), nullable=False, server_default="viewer"),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    email: Mapped[str] = mapped_column(String, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    projects: Mapped[list["Project"]] = relationship(
        secondary=users_projects, back_populates="users"
    )


class Provenance:
    """Who made a record and when. Null for records older than these columns."""

    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    @declared_attr
    def creator(cls) -> Mapped[User | None]:
        return relationship(User, lazy="selectin")

    @property
    def created_by(self) -> str | None:
        return self.creator.username if self.creator else None


@event.listens_for(Session, "before_flush")
def set_creator(session: Session, context, instances) -> None:
    # get_current_user records who is making the request
    for obj in session.new:
        if isinstance(obj, Provenance) and obj.created_by_id is None:
            obj.created_by_id = session.info.get("user_id")


def session_column() -> Mapped[int | None]:
    return mapped_column(
        ForeignKey("analytical_sessions.id", ondelete="SET NULL"), index=True
    )


class AnalyticalSession(Provenance, Base):
    """How a set of analyses was made, shared by all of them."""

    __tablename__ = "analytical_sessions"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    analysis_date: Mapped[date | None] = mapped_column(Date)
    method: Mapped[str | None] = mapped_column(String(32))
    instrument: Mapped[str | None] = mapped_column(String)
    analyst: Mapped[str | None] = mapped_column(String)
    comment: Mapped[str | None] = mapped_column(String)
    units: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    detection_limits: Mapped[dict[str, float] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    methods: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))


def meta_column() -> Mapped[dict | None]:
    """Units, detection limits and methods that differ from the session's."""
    return mapped_column(JSONB(none_as_null=True))


class Position:
    """Stage coordinates in micrometres."""

    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    z: Mapped[float | None] = mapped_column(Float)


class Spot(Position, Provenance, Base):
    __tablename__ = "spots"
    __table_args__ = (UniqueConstraint("sample_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    mineral: Mapped[str | None] = mapped_column(String)
    values: Mapped[dict[str, float | str]] = mapped_column(JSONB, nullable=False)
    meta: Mapped[dict | None] = meta_column()
    session_id: Mapped[int | None] = session_column()
    sample: Mapped["Sample"] = relationship(back_populates="spots")


class Area(Provenance, Base):
    __tablename__ = "areas"
    __table_args__ = (UniqueConstraint("sample_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    values: Mapped[dict[str, float | str]] = mapped_column(JSONB, nullable=False)
    meta: Mapped[dict | None] = meta_column()
    session_id: Mapped[int | None] = session_column()
    sample: Mapped["Sample"] = relationship(back_populates="areas")


class ProfileSpot(Position, Provenance, Base):
    __tablename__ = "profilespots"
    __table_args__ = (UniqueConstraint("profile_id", "index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    distance: Mapped[float | None] = mapped_column(Float)  # along the profile, um
    values: Mapped[dict[str, float | str]] = mapped_column(JSONB, nullable=False)
    meta: Mapped[dict | None] = meta_column()
    profile: Mapped["Profile"] = relationship(back_populates="spots")


class Profile(Provenance, Base):
    __tablename__ = "profiles"
    __table_args__ = (UniqueConstraint("sample_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    mineral: Mapped[str] = mapped_column(String, nullable=False)
    session_id: Mapped[int | None] = session_column()
    spots: Mapped[list[ProfileSpot]] = relationship(
        back_populates="profile", cascade="all, delete"
    )
    sample: Mapped["Sample"] = relationship(back_populates="profiles")


class Sample(Provenance, Base):
    __tablename__ = "samples"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String)
    latitude: Mapped[float | None] = mapped_column(Float)  # WGS84
    longitude: Mapped[float | None] = mapped_column(Float)
    locality: Mapped[str | None] = mapped_column(String)
    lithology: Mapped[str | None] = mapped_column(String)
    igsn: Mapped[str | None] = mapped_column(String(64))
    spots: Mapped[list[Spot]] = relationship(
        back_populates="sample", cascade="all, delete"
    )
    areas: Mapped[list[Area]] = relationship(
        back_populates="sample", cascade="all, delete"
    )
    profiles: Mapped[list[Profile]] = relationship(
        back_populates="sample", cascade="all, delete"
    )
    project: Mapped["Project"] = relationship(back_populates="samples")


class Project(Provenance, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String)
    samples: Mapped[list[Sample]] = relationship(
        back_populates="project", cascade="all, delete"
    )
    sessions: Mapped[list[AnalyticalSession]] = relationship(cascade="all, delete")
    users: Mapped[list[User]] = relationship(
        secondary=users_projects,
        back_populates="projects",
    )
