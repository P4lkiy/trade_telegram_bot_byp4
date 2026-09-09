"""add user preferred language

Revision ID: 36c1bcaa2b0a
Revises: 9d56ad958e51
Create Date: 2026-09-05 10:23:29.529342

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "36c1bcaa2b0a"
down_revision: str | None = "9d56ad958e51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


preferred_language = postgresql.ENUM(
    "ru",
    "uk",
    "en",
    "de",
    name="preferred_language",
    create_type=False,
)


def upgrade() -> None:
    preferred_language.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "users",
        sa.Column(
            "preferred_language",
            preferred_language,
            server_default="ru",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "preferred_language")
    preferred_language.drop(op.get_bind(), checkfirst=True)
