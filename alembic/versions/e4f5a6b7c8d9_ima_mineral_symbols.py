"""store minerals as IMA symbols

Revision ID: e4f5a6b7c8d9
Revises: d9e3f4a5b6c7
Create Date: 2026-12-10

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op
from petroapi.minerals import stored_mineral

# revision identifiers, used by Alembic.
revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d9e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def rewrite_minerals(table: str, empty: str | None) -> None:
    connection = op.get_bind()
    column = sa.table(table, sa.column("mineral", sa.String))
    names = connection.scalars(sa.select(column.c.mineral).distinct()).all()
    for name in names:
        if name is None:
            continue
        new = stored_mineral(name) or empty
        if new != name:
            connection.execute(
                column.update().where(column.c.mineral == name).values(mineral=new)
            )


def upgrade() -> None:
    """Rewrite known mineral names; this cannot be undone."""
    rewrite_minerals("spots", empty=None)
    rewrite_minerals("profiles", empty="")


def downgrade() -> None:
    """The names typed before are not kept."""
