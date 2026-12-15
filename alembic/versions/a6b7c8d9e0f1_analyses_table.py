"""one analyses table partitioned by sample, grains, session channels, imports

Spots, bulk analyses and profile points move into `analyses`, and what was
stored among their measured values (point numbers, comments, textural
positions) moves into its own columns. Nothing is deleted: the old tables and
columns are kept with a `legacy_` prefix, to be dropped by a later revision.
Take a dump before upgrading.

Revision ID: a6b7c8d9e0f1
Revises: f5a6b7c8d9e0
Create Date: 2026-12-15

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from petroapi import ima, partitions

# revision identifiers, used by Alembic.
revision: str = "a6b7c8d9e0f1"
down_revision: Union[str, Sequence[str], None] = "f5a6b7c8d9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_TABLES = ("spots", "bulks", "profilespots")
LEGACY_COLUMNS = {
    "profiles": ("mineral", "session_id"),
    "analytical_sessions": ("units", "detection_limits", "methods"),
}
METHODS = {
    "empa": "EMPA",
    "epma": "EMPA",
    "sem": "SEM-EDS",
    "sem-eds": "SEM-EDS",
    "eds": "SEM-EDS",
    "la-icp-ms": "LA-ICP-MS",
    "laicpms": "LA-ICP-MS",
    "sims": "SIMS",
    "tims": "TIMS",
    "icp-ms": "ICP-MS",
    "xrf": "XRF",
}
SETTINGS = (
    "inclusion",
    "corona",
    "symplectite",
    "pseudomorph",
    "overgrowth",
    "vein",
    "matrix",
)
# keys of the old values that were never measurements
JUNK_KEYS = ("index", "level_0", "label", "sample", "mineral")


def json_column(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(none_as_null=True), nullable=nullable)


def provenance_columns() -> list[sa.schema.SchemaItem]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column("created_by_id", sa.Integer()),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
    ]


def fk(column: str, table: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{table}.id"], ondelete=ondelete)


def create_tables() -> None:
    op.create_table(
        "session_channels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "quantity",
            sa.String(length=16),
            nullable=False,
            server_default="concentration",
        ),
        sa.Column("unit", sa.String(length=16)),
        sa.Column("detection_limit", sa.Float()),
        sa.Column("method", sa.String()),
        sa.Column("standard", sa.String()),
        sa.Column("isotope", sa.String(length=16)),
        fk("session_id", "analytical_sessions", "CASCADE"),
        sa.UniqueConstraint("session_id", "name"),
    )
    op.create_table(
        "imports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer()),
        sa.Column("filename", sa.String()),
        sa.Column("sha256", sa.String(length=64)),
        sa.Column("reader", sa.String()),
        sa.Column("reader_version", sa.String()),
        json_column("source"),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("imported_by_id", sa.Integer()),
        fk("project_id", "projects", "CASCADE"),
        fk("session_id", "analytical_sessions", "SET NULL"),
        fk("imported_by_id", "users", "SET NULL"),
    )
    for column in ("project_id", "session_id", "sha256"):
        op.create_index(f"ix_imports_{column}", "imports", [column])
    op.create_table(
        "grains",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sample_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("mineral", sa.String()),
        sa.Column("setting", sa.String(length=16)),
        sa.Column("host_grain_id", sa.Integer()),
        sa.Column("host_mineral", sa.String()),
        sa.Column("generation", sa.String(length=32)),
        sa.Column("description", sa.String()),
        *provenance_columns(),
        fk("sample_id", "samples", "CASCADE"),
        fk("host_grain_id", "grains", "SET NULL"),
        sa.UniqueConstraint("sample_id", "label"),
    )
    op.create_table(
        "analyses",
        sa.Column("sample_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("label", sa.String(length=64)),
        sa.Column("mineral", sa.String()),
        sa.Column("grain_id", sa.Integer()),
        sa.Column("profile_id", sa.Integer()),
        sa.Column("point_index", sa.Integer()),
        sa.Column("distance", sa.Float()),
        sa.Column("x", sa.Float()),
        sa.Column("y", sa.Float()),
        sa.Column("z", sa.Float()),
        sa.Column("session_id", sa.Integer()),
        sa.Column("import_id", sa.Integer()),
        sa.Column("point_no", sa.Integer()),
        sa.Column("analysed_at", sa.DateTime(timezone=True)),
        sa.Column("quality", sa.String(length=8), nullable=False, server_default="ok"),
        sa.Column("comment", sa.String()),
        json_column("values", nullable=False),
        json_column("uncertainties"),
        json_column("below_dl"),
        json_column("correlations"),
        sa.Column("reported_total", sa.Float()),
        json_column("overrides"),
        json_column("extra"),
        *provenance_columns(),
        sa.PrimaryKeyConstraint("sample_id", "id"),
        fk("sample_id", "samples", "CASCADE"),
        fk("grain_id", "grains", "SET NULL"),
        fk("profile_id", "profiles", "CASCADE"),
        fk("session_id", "analytical_sessions", "SET NULL"),
        fk("import_id", "imports", "SET NULL"),
        sa.CheckConstraint("kind IN ('spot', 'profile', 'bulk')", name="analyses_kind"),
        sa.CheckConstraint(
            "(kind = 'profile') = (profile_id IS NOT NULL)"
            " AND (kind = 'profile') = (point_index IS NOT NULL)",
            name="analyses_profile_fields",
        ),
        sa.CheckConstraint(
            "kind = 'profile' OR label IS NOT NULL", name="analyses_label"
        ),
        postgresql_partition_by="LIST (sample_id)",
    )
    for name, columns, kind in (
        ("uq_analyses_spot_label", ["sample_id", "label"], "spot"),
        ("uq_analyses_bulk_label", ["sample_id", "label"], "bulk"),
        (
            "uq_analyses_profile_point",
            ["sample_id", "profile_id", "point_index"],
            "profile",
        ),
    ):
        op.create_index(
            name,
            "analyses",
            columns,
            unique=True,
            postgresql_where=sa.text(f"kind = '{kind}'"),
        )
    op.create_index("ix_analyses_session_id", "analyses", ["session_id"])
    op.create_index("ix_analyses_mineral", "analyses", ["mineral"])
    op.create_index(
        "ix_analyses_values", "analyses", ["values"], postgresql_using="gin"
    )


def split_values(values: dict) -> dict:
    """Sort what one record kept in `values` into the columns of `analyses`."""
    out: dict = {"values": {}, "extra": {}, "below_dl": {}, "position": None}
    comments = []
    for key, value in values.items():
        if value is None or value == "":
            continue
        if key in ("Comment", "Notes"):
            comments.append(str(value).strip())
        elif key == "No." and as_number(value) is not None:
            out["point_no"] = int(as_number(value))
        elif key == "Position":
            out["position"] = str(value).strip()
        elif key == "Total" and as_number(value) is not None:
            out["reported_total"] = as_number(value)
        elif key in JUNK_KEYS:
            out["extra"][key] = value
        elif as_number(value) is not None:
            out["values"][key] = as_number(value)
        elif str(value).startswith("<") and as_number(str(value)[1:]) is not None:
            out["below_dl"][key] = as_number(str(value)[1:])
        else:
            out["extra"][key] = value
    out["comment"] = "; ".join(comments) or None
    return out


def as_number(value) -> float | None:
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if number - number == 0 else None  # not NaN or infinite


def read_position(position: str) -> tuple[str, str | None]:
    """Setting and host mineral of a free-text textural position."""
    text = position.lower()
    setting = next((s for s in SETTINGS if s in text), "other")
    host = None
    if " in " in text:
        try:
            host = ima.symbol(text.rsplit(" in ", 1)[1].strip())
        except ima.UnknownMineralError:
            pass
    return setting, host


def grain_for(connection, grains: dict, sample_id: int, mineral, position: str) -> int:
    """A placeholder grain for all analyses of a mineral at one position."""
    key = (sample_id, mineral, position.lower())
    if key not in grains:
        setting, host = read_position(position)
        label = f"{mineral or 'unknown'} {position}"[:64]
        grains[key] = connection.scalar(
            sa.text(
                "INSERT INTO grains (sample_id, label, mineral, setting, host_mineral,"
                " description, created_at, updated_at) VALUES (:sample, :label,"
                " :mineral, :setting, :host, :description, NULL, NULL) RETURNING id"
            ),
            {
                "sample": sample_id,
                "label": label,
                "mineral": mineral,
                "setting": setting,
                "host": host,
                "description": f"Grouped from the legacy position {position!r}, "
                "not a single grain",
            },
        )
    return grains[key]


def copy_analyses() -> None:
    connection = op.get_bind()
    metadata = sa.MetaData()
    analyses = sa.Table("analyses", metadata, autoload_with=connection)
    for name in ("values", "below_dl", "overrides", "extra"):
        analyses.c[name].type = postgresql.JSONB(none_as_null=True)
    sources = {
        "spot": "SELECT * FROM legacy_spots ORDER BY id",
        "bulk": "SELECT * FROM legacy_bulks ORDER BY id",
        "profile": (
            "SELECT p.*, f.sample_id, f.legacy_mineral AS mineral,"
            " f.legacy_session_id AS session_id, f.label AS profile_label"
            " FROM legacy_profilespots p JOIN profiles f ON f.id = p.profile_id"
            " ORDER BY p.profile_id, p.index"
        ),
    }
    grains: dict = {}
    for kind, query in sources.items():
        rows = []
        for old in connection.execute(sa.text(query)).mappings():
            new = split_values(old["values"])
            position = new.pop("position")
            extra = new.pop("extra") | {"legacy": f"{kind}:{old['id']}"}
            grain_id = None
            if position:
                grain_id = grain_for(
                    connection, grains, old["sample_id"], old.get("mineral"), position
                )
            rows.append(
                {
                    "sample_id": old["sample_id"],
                    "kind": kind,
                    "label": old.get("label"),
                    "mineral": old.get("mineral"),
                    "grain_id": grain_id,
                    "profile_id": old.get("profile_id"),
                    "point_index": old.get("index"),
                    "distance": old.get("distance"),
                    "x": old.get("x"),
                    "y": old.get("y"),
                    "z": old.get("z"),
                    "session_id": old.get("session_id"),
                    "point_no": new.get("point_no"),
                    "comment": new["comment"],
                    "values": new["values"],
                    "below_dl": new["below_dl"] or None,
                    "reported_total": new.get("reported_total"),
                    "overrides": old.get("meta"),
                    "extra": extra,
                    "created_at": old.get("created_at"),
                    "updated_at": old.get("updated_at"),
                    "created_by_id": old.get("created_by_id"),
                }
            )
        if rows:
            connection.execute(analyses.insert(), rows)


def copy_sessions() -> None:
    connection = op.get_bind()
    old = connection.execute(
        sa.text(
            "SELECT id, method, legacy_units, legacy_detection_limits, legacy_methods"
            " FROM analytical_sessions"
        )
    ).all()
    for id_, method, units, limits, methods in old:
        units, limits, methods = units or {}, limits or {}, methods or {}
        for name in dict.fromkeys([*units, *limits, *methods]):
            connection.execute(
                sa.text(
                    "INSERT INTO session_channels"
                    " (session_id, name, unit, detection_limit, method)"
                    " VALUES (:session, :name, :unit, :limit, :method)"
                ),
                {
                    "session": id_,
                    "name": name,
                    "unit": units.get(name),
                    "limit": limits.get(name),
                    "method": methods.get(name),
                },
            )
        if method:
            known = METHODS.get(method.strip().lower(), "other")
            connection.execute(
                sa.text(
                    "UPDATE analytical_sessions SET method = :known,"
                    " conditions = :conditions WHERE id = :id"
                ).bindparams(sa.bindparam("conditions", type_=postgresql.JSONB)),
                {
                    "id": id_,
                    "known": known,
                    "conditions": {"method": method} if known == "other" else {},
                },
            )


def upgrade() -> None:
    """Upgrade schema."""
    for table in LEGACY_TABLES:
        op.rename_table(table, f"legacy_{table}")
    for table, columns in LEGACY_COLUMNS.items():
        for column in columns:
            op.alter_column(table, column, new_column_name=f"legacy_{column}")
    op.alter_column("profiles", "legacy_mineral", nullable=True)

    op.add_column("analytical_sessions", sa.Column("laboratory", sa.String()))
    op.add_column("analytical_sessions", json_column("conditions"))
    for column in (
        sa.Column("elevation_m", sa.Float()),
        sa.Column("unit", sa.String()),
        sa.Column("collected_on", sa.Date()),
        sa.Column("collector", sa.String()),
        sa.Column(
            "is_reference", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        json_column("extra"),
    ):
        op.add_column("samples", column)

    create_tables()
    op.add_column("profiles", sa.Column("grain_id", sa.Integer()))
    op.add_column("profiles", sa.Column("comment", sa.String()))
    op.create_foreign_key(
        "profiles_grain_id_fkey",
        "profiles",
        "grains",
        ["grain_id"],
        ["id"],
        ondelete="SET NULL",
    )

    connection = op.get_bind()
    for sample_id in connection.scalars(sa.text("SELECT id FROM samples ORDER BY id")):
        partitions.create(connection, sample_id)
    copy_analyses()
    copy_sessions()


def downgrade() -> None:
    """Downgrade schema."""
    newer = op.get_bind().scalar(
        sa.text(
            "SELECT count(*) FROM analyses"
            " WHERE extra IS NULL OR NOT jsonb_exists(extra, 'legacy')"
        )
    )
    if newer:
        raise RuntimeError(
            f"{newer} analyses were added after the upgrade and would be lost; "
            "restore a dump instead"
        )
    op.drop_table("analyses")  # with its partitions
    op.drop_constraint("profiles_grain_id_fkey", "profiles", type_="foreignkey")
    op.drop_column("profiles", "grain_id")
    op.drop_column("profiles", "comment")
    for table in ("grains", "imports", "session_channels"):
        op.drop_table(table)
    for column in (
        "elevation_m",
        "unit",
        "collected_on",
        "collector",
        "is_reference",
        "extra",
    ):
        op.drop_column("samples", column)
    op.drop_column("analytical_sessions", "laboratory")
    op.drop_column("analytical_sessions", "conditions")
    op.alter_column("profiles", "legacy_mineral", nullable=False)
    for table, columns in LEGACY_COLUMNS.items():
        for column in columns:
            op.alter_column(table, f"legacy_{column}", new_column_name=column)
    for table in LEGACY_TABLES:
        op.rename_table(f"legacy_{table}", table)
