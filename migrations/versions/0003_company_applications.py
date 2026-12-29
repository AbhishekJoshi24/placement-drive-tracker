"""Add per-user company application tracking."""

from alembic import op
import sqlalchemy as sa

revision = "0003_company_applications"
down_revision = "0002_reminder_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("company", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=160), nullable=True),
        sa.Column("current_stage", sa.String(length=40), nullable=False),
        sa.Column("note", sa.String(length=240), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_user_applications_user_id", "user_applications", ["user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_user_applications_user_id", table_name="user_applications")
    op.drop_table("user_applications")
