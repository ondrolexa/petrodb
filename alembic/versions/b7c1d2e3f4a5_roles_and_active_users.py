"""roles and active users

Revision ID: b7c1d2e3f4a5
Revises: e1a1fe0360b8
Create Date: 2026-12-09

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c1d2e3f4a5"
down_revision: Union[str, Sequence[str], None] = "e1a1fe0360b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users_projects",
        sa.Column("role", sa.String(16), nullable=False, server_default="viewer"),
    )
    # everybody could do everything so far, so nobody loses anything
    op.execute("UPDATE users_projects SET role = 'owner'")
    op.add_column(
        "users",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "is_active")
    op.drop_column("users_projects", "role")
