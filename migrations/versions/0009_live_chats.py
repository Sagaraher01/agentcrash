"""live chats of a person with a bot"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_chats",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("bot", sa.String(50), nullable=False),
        sa.Column("own_bot_id", sa.Integer(), sa.ForeignKey("own_bots.id"), nullable=True),
        sa.Column("state", sa.String(10), server_default="idle", nullable=False),
        sa.Column("job", sa.String(10), nullable=True),
        sa.Column("job_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pending", sa.Text(), nullable=True),
        sa.Column("worker", sa.String(36), nullable=True),
        sa.Column("turns", JSONB(), server_default="[]", nullable=False),
        sa.Column("problems", JSONB(), server_default="[]", nullable=False),
        sa.Column("verdict", JSONB(none_as_null=True), nullable=True),
        sa.Column("usage", JSONB(), server_default="{}", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_live_chats_user_id", "live_chats", ["user_id", "created_at"])
    # The worker looks here every second, and almost every chat is finished.
    op.create_index("ix_live_chats_waiting", "live_chats", ["job_at"],
                    postgresql_where=sa.text("state = 'waiting'"))


def downgrade() -> None:
    op.drop_table("live_chats")
