"""Track immediate reminder confirmation emails."""

from alembic import op
import sqlalchemy as sa

revision = "0002_reminder_confirmation"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reminders",
        sa.Column("confirmation_job_id", sa.String(length=100), nullable=True),
    )
    op.create_index(
        "ix_reminders_confirmation_job_id",
        "reminders",
        ["confirmation_job_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_reminders_confirmation_job_id", table_name="reminders")
    op.drop_column("reminders", "confirmation_job_id")
