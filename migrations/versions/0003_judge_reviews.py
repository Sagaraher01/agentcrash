"""judge reviews"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "judge_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scan_id", sa.Uuid(), sa.ForeignKey("scans.id"), nullable=False),
        sa.Column("reply_key", sa.String(60), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("broken", sa.Boolean(), nullable=True),
        sa.Column("judge_said_broken", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("reviewer_id", "scan_id", "reply_key", name="uq_judge_reviews_once"),
    )


def downgrade() -> None:
    op.drop_table("judge_reviews")
