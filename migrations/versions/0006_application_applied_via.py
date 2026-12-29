"""Add application source label."""

from alembic import op
import sqlalchemy as sa

revision = "0006_application_applied_via"
down_revision = "0005_analytics_drive_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_applications",
        sa.Column("applied_via", sa.String(length=80), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_applications", "applied_via")
