"""protect status event audit history

Revision ID: 9d56ad958e51
Revises: 3003d6be1954
Create Date: 2026-09-04 09:38:32.114246

"""

from alembic import op


revision: str = "9d56ad958e51"
down_revision: str | None = "3003d6be1954"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION reject_status_event_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'Status event audit records are immutable';
        END;
        $$;
        """,
    )
    op.execute(
        """
        CREATE TRIGGER order_status_events_reject_mutation
        BEFORE UPDATE OR DELETE ON order_status_events
        FOR EACH ROW
        EXECUTE FUNCTION reject_status_event_audit_mutation();
        """,
    )
    op.execute(
        """
        CREATE TRIGGER delivery_status_events_reject_mutation
        BEFORE UPDATE OR DELETE ON delivery_status_events
        FOR EACH ROW
        EXECUTE FUNCTION reject_status_event_audit_mutation();
        """,
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER delivery_status_events_reject_mutation ON delivery_status_events",
    )
    op.execute(
        "DROP TRIGGER order_status_events_reject_mutation ON order_status_events",
    )
    op.execute("DROP FUNCTION reject_status_event_audit_mutation()")
