"""second look at replies where the reviewer and the judge disagree"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("judge_reviews", sa.Column("final_broken", sa.Boolean(), nullable=True))
    op.add_column(
        "judge_reviews",
        sa.Column("settled", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute(
        "UPDATE judge_reviews SET settled = true, final_broken = broken "
        "WHERE broken = judge_said_broken"
    )


def downgrade() -> None:
    op.drop_column("judge_reviews", "settled")
    op.drop_column("judge_reviews", "final_broken")
