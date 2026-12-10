"""rename areas to bulks

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-10

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, Sequence[str], None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def rename(old: str, new: str) -> None:
    """Rename a table with its constraints, indexes and id sequence.

    The current names are read from the database, as one that predates Alembic
    may not have the expected ones.
    """
    op.rename_table(old, new)
    connection = op.get_bind()
    inspector = sa.inspect(connection)

    constraints = [(inspector.get_pk_constraint(new)["name"], f"{new}_pkey")]
    constraints += [
        (fk["name"], f"{new}_{'_'.join(fk['constrained_columns'])}_fkey")
        for fk in inspector.get_foreign_keys(new)
    ]
    constraints += [
        (unique["name"], f"{new}_{'_'.join(unique['column_names'])}_key")
        for unique in inspector.get_unique_constraints(new)
    ]
    for name, wanted in constraints:
        if name != wanted:
            op.execute(f'ALTER TABLE {new} RENAME CONSTRAINT "{name}" TO "{wanted}"')

    for index in inspector.get_indexes(new):
        # indexes of unique constraints were renamed with them
        if "duplicates_constraint" in index:
            continue
        wanted = f"ix_{new}_{'_'.join(index['column_names'])}"
        op.execute(f'ALTER INDEX "{index["name"]}" RENAME TO "{wanted}"')

    sequence = connection.scalar(
        sa.text("SELECT pg_get_serial_sequence(:table, 'id')"), {"table": new}
    )
    if sequence:
        op.execute(f"ALTER SEQUENCE {sequence} RENAME TO {new}_id_seq")


def upgrade() -> None:
    """Upgrade schema."""
    rename("areas", "bulks")


def downgrade() -> None:
    """Downgrade schema."""
    rename("bulks", "areas")
