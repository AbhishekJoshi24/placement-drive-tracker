"""Create users, drives, and reminders."""

from datetime import date

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("batch", sa.Integer(), nullable=False),
        sa.Column("cgpa", sa.Float(), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table(
        "drives",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("min_cgpa", sa.Float(), nullable=False),
        sa.Column("eligible_batches", sa.JSON(), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("package_lpa", sa.Float(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_drives_company", "drives", ["company"])
    op.create_index("ix_drives_deadline", "drives", ["deadline"])
    op.create_table(
        "reminders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("drive_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=100), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["drive_id"], ["drives.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("job_id"),
        sa.UniqueConstraint("user_id", "drive_id", name="uq_reminders_user_drive"),
    )
    drives = sa.table(
        "drives",
        sa.column("company", sa.String),
        sa.column("role", sa.String),
        sa.column("description", sa.String),
        sa.column("min_cgpa", sa.Float),
        sa.column("eligible_batches", sa.JSON),
        sa.column("deadline", sa.Date),
        sa.column("package_lpa", sa.Float),
        sa.column("active", sa.Boolean),
    )
    op.bulk_insert(
        drives,
        [
            {
                "company": "Northstar Analytics",
                "role": "Data Analyst",
                "description": "Work with product and operations teams to turn data into decisions.",
                "min_cgpa": 7.0,
                "eligible_batches": [2027, 2028],
                "deadline": date(2027, 2, 15),
                "package_lpa": 8.5,
                "active": True,
            },
            {
                "company": "Cedar Labs",
                "role": "Software Engineer",
                "description": "Build reliable backend services with a collaborative engineering team.",
                "min_cgpa": 7.5,
                "eligible_batches": [2027],
                "deadline": date(2027, 3, 10),
                "package_lpa": 12.0,
                "active": True,
            },
            {
                "company": "Orbit Fintech",
                "role": "Associate Product Analyst",
                "description": "Help shape digital banking experiences using customer insights.",
                "min_cgpa": 6.5,
                "eligible_batches": [],
                "deadline": date(2027, 4, 5),
                "package_lpa": 7.0,
                "active": True,
            },
        ],
    )


def downgrade() -> None:
    op.drop_table("reminders")
    op.drop_index("ix_drives_deadline", table_name="drives")
    op.drop_index("ix_drives_company", table_name="drives")
    op.drop_table("drives")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
