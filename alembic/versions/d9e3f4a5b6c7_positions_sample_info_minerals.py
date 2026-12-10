"""positions and sample information

Revision ID: d9e3f4a5b6c7
Revises: c8d2e3f4a5b6
Create Date: 2026-12-10

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d9e3f4a5b6c7"
down_revision: Union[str, Sequence[str], None] = "c8d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_COLUMNS = {
    "spots": {"x": sa.Float(), "y": sa.Float(), "z": sa.Float()},
    "profilespots": {
        "x": sa.Float(),
        "y": sa.Float(),
        "z": sa.Float(),
        "distance": sa.Float(),
    },
    "samples": {
        "latitude": sa.Float(),
        "longitude": sa.Float(),
        "locality": sa.String(),
        "lithology": sa.String(),
        "igsn": sa.String(length=64),
    },
}


def upgrade() -> None:
    """Upgrade schema."""
    for table, columns in NEW_COLUMNS.items():
        for name, type_ in columns.items():
            op.add_column(table, sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for table, columns in NEW_COLUMNS.items():
        for name in columns:
            op.drop_column(table, name)
