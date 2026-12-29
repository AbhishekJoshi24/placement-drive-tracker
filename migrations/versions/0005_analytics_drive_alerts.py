"""Add application analytics fields, stage history, drive ownership, and alerts."""

from alembic import op
import sqlalchemy as sa

revision = "0005_analytics_drive_alerts"
down_revision = "0004_login_history"
branch_labels = None
depends_on = None

FUNNEL_STAGES = (
    "Resume submitted",
    "Resume shortlisted",
    "Online assessment",
    "Technical round",
    "HR round",
    "Offer",
)


def upgrade() -> None:
    op.add_column(
        "user_applications",
        sa.Column("expected_ctc_lpa", sa.Float(), nullable=True),
    )
    op.add_column(
        "user_applications",
        sa.Column("source_url", sa.String(length=2048), nullable=True),
    )
    with op.batch_alter_table("drives") as batch_op:
        batch_op.add_column(
            sa.Column(
                "created_by_user_id",
                sa.Integer(),
                sa.ForeignKey(
                    "users.id",
                    name="fk_drives_created_by_user_id_users",
                    ondelete="SET NULL",
                ),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
    op.create_table(
        "application_stage_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(length=40), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id"], ["user_applications.id"], ondelete="CASCADE"
        ),
    )
    op.create_index(
        "ix_application_stage_events_application_id",
        "application_stage_events",
        ["application_id"],
    )
    op.create_table(
        "drive_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("drive_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["drive_id"], ["drives.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "drive_id", name="uq_drive_notifications_user_drive"),
    )
    op.create_index(
        "ix_drive_notifications_user_id", "drive_notifications", ["user_id"]
    )
    op.create_index(
        "ix_drive_notifications_drive_id", "drive_notifications", ["drive_id"]
    )

    connection = op.get_bind()
    applications = sa.table(
        "user_applications",
        sa.column("id", sa.Integer()),
        sa.column("current_stage", sa.String(length=40)),
    )
    stage_events = sa.table(
        "application_stage_events",
        sa.column("application_id", sa.Integer()),
        sa.column("stage", sa.String(length=40)),
    )
    for application_id, current_stage in connection.execute(
        sa.select(applications.c.id, applications.c.current_stage)
    ):
        if current_stage == "Rejected":
            reached_stages = (FUNNEL_STAGES[0], "Rejected")
        else:
            try:
                stage_index = FUNNEL_STAGES.index(current_stage)
            except ValueError:
                reached_stages = (FUNNEL_STAGES[0],)
            else:
                reached_stages = FUNNEL_STAGES[: stage_index + 1]
        connection.execute(
            sa.insert(stage_events),
            [
                {"application_id": application_id, "stage": stage}
                for stage in reached_stages
            ],
        )


def downgrade() -> None:
    op.drop_index("ix_drive_notifications_drive_id", table_name="drive_notifications")
    op.drop_index("ix_drive_notifications_user_id", table_name="drive_notifications")
    op.drop_table("drive_notifications")
    op.drop_index(
        "ix_application_stage_events_application_id",
        table_name="application_stage_events",
    )
    op.drop_table("application_stage_events")
    with op.batch_alter_table("drives") as batch_op:
        batch_op.drop_column("updated_at")
        batch_op.drop_column("created_at")
        batch_op.drop_column("created_by_user_id")
    op.drop_column("user_applications", "source_url")
    op.drop_column("user_applications", "expected_ctc_lpa")
