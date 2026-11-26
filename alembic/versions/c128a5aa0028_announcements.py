"""Store the broadcast cooldown and index active chat pagination."""

import sqlalchemy as sa
from alembic import op

revision = "c128a5aa0028"
down_revision = "c126a5aa0026"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "announcement_limit",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_announcement_limit_singleton")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_announcement_limit")),
    )
    op.create_index("ix_chats_active_id", "chats", ["is_active", "id"])


def downgrade():
    op.drop_index("ix_chats_active_id", table_name="chats")
    op.drop_table("announcement_limit")
