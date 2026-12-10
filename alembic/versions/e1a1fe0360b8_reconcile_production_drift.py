"""reconcile production drift

Revision ID: e1a1fe0360b8
Revises: a2a17f918abd
Create Date: 2026-07-19 14:06:47.980023

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1a1fe0360b8"
down_revision: Union[str, Sequence[str], None] = "a2a17f918abd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# unique constraints missing from databases that predate Alembic
UNIQUE_CONSTRAINTS = {
    "areas": ["sample_id", "label"],
    "profiles": ["sample_id", "label"],
    "profilespots": ["profile_id", "index"],
    "samples": ["project_id", "name"],
    "spots": ["sample_id", "label"],
}


def upgrade() -> None:
    """Upgrade schema."""
    # A fresh database already has all of this from the initial schema, so add
    # only what is missing.
    inspector = sa.inspect(op.get_bind())

    for table, columns in UNIQUE_CONSTRAINTS.items():
        existing = inspector.get_unique_constraints(table)
        if not any(c["column_names"] == columns for c in existing):
            name = f"{table}_{'_'.join(columns)}_key"
            op.create_unique_constraint(name, table, columns)

    if not any(c["name"] == "is_admin" for c in inspector.get_columns("users")):
        op.add_column(
            "users",
            sa.Column(
                "is_admin", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        )
        op.alter_column("users", "is_admin", server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "is_admin")
    op.drop_constraint("spots_sample_id_label_key", "spots", type_="unique")
    op.drop_constraint("samples_project_id_name_key", "samples", type_="unique")
    op.drop_constraint(
        "profilespots_profile_id_index_key", "profilespots", type_="unique"
    )
    op.drop_constraint("profiles_sample_id_label_key", "profiles", type_="unique")
    op.drop_constraint("areas_sample_id_label_key", "areas", type_="unique")
