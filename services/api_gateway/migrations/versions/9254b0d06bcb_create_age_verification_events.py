"""create age verification events

Revision ID: 9254b0d06bcb
Revises: dc1e8ba2b546
Create Date: 2026-09-04 09:10:00.192317

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "9254b0d06bcb"
down_revision: str | None = "dc1e8ba2b546"
branch_labels: str | None = None
depends_on: str | None = None

age_status = postgresql.ENUM(
    "pending",
    "verified",
    "rejected",
    name="age_status",
    create_type=False,
)


def upgrade() -> None:
    op.create_table(
        "age_verification_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", age_status, nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'pending'",
            name="age_verification_event_status_is_decision",
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR reason_code IS NOT NULL",
            name="age_verification_event_rejection_requires_reason_code",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="age_verification_event_reason_code_not_empty",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "age_verification_event_user_created_at_index",
        "age_verification_events",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_age_verification_events_actor_user_id"),
        "age_verification_events",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_age_verification_events_user_id"),
        "age_verification_events",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_age_verification_events_user_id"),
        table_name="age_verification_events",
    )
    op.drop_index(
        op.f("ix_age_verification_events_actor_user_id"),
        table_name="age_verification_events",
    )
    op.drop_index(
        "age_verification_event_user_created_at_index",
        table_name="age_verification_events",
    )
    op.drop_table("age_verification_events")
