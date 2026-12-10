"""analytical sessions, column metadata and provenance

Revision ID: c8d2e3f4a5b6
Revises: b7c1d2e3f4a5
Create Date: 2026-12-09

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "b7c1d2e3f4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_TABLES = ("projects", "samples", "spots", "areas", "profiles", "profilespots")
WITH_SESSION = ("spots", "areas", "profiles")
WITH_META = ("spots", "areas", "profilespots")


def provenance_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
    ]


def add_provenance_rules(table: str) -> None:
    # set only now, so that existing rows keep null instead of a made-up time
    for column in ("created_at", "updated_at"):
        op.alter_column(table, column, server_default=sa.func.now())
    op.create_foreign_key(
        f"{table}_created_by_id_fkey",
        table,
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "analytical_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("analysis_date", sa.Date(), nullable=True),
        sa.Column("method", sa.String(length=32), nullable=True),
        sa.Column("instrument", sa.String(), nullable=True),
        sa.Column("analyst", sa.String(), nullable=True),
        sa.Column("comment", sa.String(), nullable=True),
        sa.Column("units", postgresql.JSONB(), nullable=True),
        sa.Column("detection_limits", postgresql.JSONB(), nullable=True),
        sa.Column("methods", postgresql.JSONB(), nullable=True),
        *provenance_columns(),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name"),
    )
    add_provenance_rules("analytical_sessions")

    for table in OLD_TABLES:
        for column in provenance_columns():
            op.add_column(table, column)
        add_provenance_rules(table)

    for table in WITH_META:
        op.add_column(table, sa.Column("meta", postgresql.JSONB(), nullable=True))

    for table in WITH_SESSION:
        op.add_column(table, sa.Column("session_id", sa.Integer(), nullable=True))
        op.create_index(f"ix_{table}_session_id", table, ["session_id"])
        op.create_foreign_key(
            f"{table}_session_id_fkey",
            table,
            "analytical_sessions",
            ["session_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in WITH_SESSION:
        op.drop_column(table, "session_id")
    for table in WITH_META:
        op.drop_column(table, "meta")
    for table in OLD_TABLES:
        for column in ("created_at", "updated_at", "created_by_id"):
            op.drop_column(table, column)
    op.drop_table("analytical_sessions")
