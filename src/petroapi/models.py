from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    event,
    func,
    text,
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

from petroapi import partitions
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
    laboratory: Mapped[str | None] = mapped_column(String)
    analyst: Mapped[str | None] = mapped_column(String)
    comment: Mapped[str | None] = mapped_column(String)
    # accelerating voltage, beam current, spot size, laser fluence, ...
    conditions: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    channels: Mapped[list["SessionChannel"]] = relationship(
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="SessionChannel.id",
        passive_deletes=True,
    )


class SessionChannel(Base):
    """A measured column of a session: its unit, limit, method and standard."""

    __tablename__ = "session_channels"
    __table_args__ = (UniqueConstraint("session_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("analytical_sessions.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    quantity: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="concentration"
    )
    unit: Mapped[str | None] = mapped_column(String(16))
    detection_limit: Mapped[float | None] = mapped_column(Float)
    method: Mapped[str | None] = mapped_column(String)
    standard: Mapped[str | None] = mapped_column(String)
    isotope: Mapped[str | None] = mapped_column(String(16))


class Import(Base):
    """A file analyses were read from."""

    __tablename__ = "imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[int | None] = session_column()
    filename: Mapped[str | None] = mapped_column(String)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    reader: Mapped[str | None] = mapped_column(String)
    reader_version: Mapped[str | None] = mapped_column(String)
    source: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    imported_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class StoredFile(Provenance, Base):
    """An image, map or report. The bytes are on disk, see `petroapi.storage`."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sample_id: Mapped[int | None] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[int | None] = session_column()
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(127))
    element: Mapped[str | None] = mapped_column(String(16))  # of an X-ray map
    # georeference: stage position of the top-left pixel, size of a pixel and
    # anticlockwise rotation of the image, all in the stage frame
    pixel_size_um: Mapped[float | None] = mapped_column(Float)
    origin_x_um: Mapped[float | None] = mapped_column(Float)
    origin_y_um: Mapped[float | None] = mapped_column(Float)
    rotation_deg: Mapped[float | None] = mapped_column(Float)
    comment: Mapped[str | None] = mapped_column(String)


class Grain(Provenance, Base):
    """A grain and where it sits in the texture of its sample."""

    __tablename__ = "grains"
    __table_args__ = (UniqueConstraint("sample_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    mineral: Mapped[str | None] = mapped_column(String)
    setting: Mapped[str | None] = mapped_column(String(16))
    host_grain_id: Mapped[int | None] = mapped_column(
        ForeignKey("grains.id", ondelete="SET NULL")
    )
    host_mineral: Mapped[str | None] = mapped_column(String)
    generation: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(String)


class Profile(Provenance, Base):
    __tablename__ = "profiles"
    __table_args__ = (UniqueConstraint("sample_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    grain_id: Mapped[int | None] = mapped_column(
        ForeignKey("grains.id", ondelete="SET NULL")
    )
    comment: Mapped[str | None] = mapped_column(String)
    sample: Mapped["Sample"] = relationship(back_populates="profiles")


class Analysis(Provenance, Base):
    """A spot, a profile point or a bulk analysis.

    The table is partitioned by sample, see `petroapi.partitions`, so the
    sample is part of the primary key and of every unique index.
    """

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("kind IN ('spot', 'profile', 'bulk')", name="analyses_kind"),
        CheckConstraint(
            "(kind = 'profile') = (profile_id IS NOT NULL)"
            " AND (kind = 'profile') = (point_index IS NOT NULL)",
            name="analyses_profile_fields",
        ),
        CheckConstraint("kind = 'profile' OR label IS NOT NULL", name="analyses_label"),
        Index(
            "uq_analyses_spot_label",
            "sample_id",
            "label",
            unique=True,
            postgresql_where=text("kind = 'spot'"),
        ),
        Index(
            "uq_analyses_bulk_label",
            "sample_id",
            "label",
            unique=True,
            postgresql_where=text("kind = 'bulk'"),
        ),
        Index(
            "uq_analyses_profile_point",
            "sample_id",
            "profile_id",
            "point_index",
            unique=True,
            postgresql_where=text("kind = 'profile'"),
        ),
        Index("ix_analyses_mineral", "mineral"),
        Index("ix_analyses_values", "values", postgresql_using="gin"),
        {"postgresql_partition_by": "LIST (sample_id)"},
    )

    sample_id: Mapped[int] = mapped_column(
        ForeignKey("samples.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)

    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    label: Mapped[str | None] = mapped_column(String(64))
    mineral: Mapped[str | None] = mapped_column(String)
    grain_id: Mapped[int | None] = mapped_column(
        ForeignKey("grains.id", ondelete="SET NULL")
    )

    # position: stage coordinates and distance along the profile, in um
    profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE")
    )
    point_index: Mapped[int | None] = mapped_column(Integer)
    distance: Mapped[float | None] = mapped_column(Float)
    x: Mapped[float | None] = mapped_column(Float)
    y: Mapped[float | None] = mapped_column(Float)
    z: Mapped[float | None] = mapped_column(Float)

    # acquisition
    session_id: Mapped[int | None] = session_column()
    import_id: Mapped[int | None] = mapped_column(
        ForeignKey("imports.id", ondelete="SET NULL")
    )
    point_no: Mapped[int | None] = mapped_column(Integer)
    analysed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quality: Mapped[str] = mapped_column(String(8), nullable=False, server_default="ok")
    comment: Mapped[str | None] = mapped_column(String)

    # data
    values: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    # absolute 1 sigma
    uncertainties: Mapped[dict[str, float] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    below_dl: Mapped[dict[str, float | None] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    # error correlation of pairs of ratios, "a|b" -> rho
    correlations: Mapped[dict[str, float] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    reported_total: Mapped[float | None] = mapped_column(Float)
    # units, detection limits and methods that differ from the session's
    overrides: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    extra: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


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
    elevation_m: Mapped[float | None] = mapped_column(Float)
    locality: Mapped[str | None] = mapped_column(String)
    unit: Mapped[str | None] = mapped_column(String)  # tectonic or stratigraphic
    lithology: Mapped[str | None] = mapped_column(String)
    igsn: Mapped[str | None] = mapped_column(String(64))
    collected_on: Mapped[date | None] = mapped_column(Date)
    collector: Mapped[str | None] = mapped_column(String)
    # a reference material measured along with the samples
    is_reference: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    extra: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # the database cascades to them, once the partition is gone
    grains: Mapped[list[Grain]] = relationship(
        cascade="all, delete", passive_deletes=True
    )
    profiles: Mapped[list[Profile]] = relationship(
        back_populates="sample", cascade="all, delete", passive_deletes=True
    )
    project: Mapped["Project"] = relationship(back_populates="samples")


@event.listens_for(Sample, "before_insert")
def lock_partitions(mapper, connection, sample) -> None:
    partitions.lock(connection)


@event.listens_for(Sample, "after_insert")
def create_partition(mapper, connection, sample) -> None:
    partitions.create(connection, sample.id)


@event.listens_for(Sample, "before_delete")
def drop_partition(mapper, connection, sample) -> None:
    partitions.drop(connection, sample.id)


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
