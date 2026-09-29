"""add access code revoker

Revision ID: 84e5b1c3d7f0
Revises: 6fa8c2d7e190
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "84e5b1c3d7f0"
down_revision: str | None = "6fa8c2d7e190"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "access_codes", sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        "fk_access_codes_revoked_by_user_id_users",
        "access_codes",
        "users",
        ["revoked_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_access_codes_revoked_by_user_id", "access_codes", ["revoked_by_user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_access_codes_revoked_by_user_id", table_name="access_codes")
    op.drop_constraint(
        "fk_access_codes_revoked_by_user_id_users", "access_codes", type_="foreignkey"
    )
    op.drop_column("access_codes", "revoked_by_user_id")
