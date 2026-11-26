"""Track owner ad deliveries per chat for the daily per-group cap."""

import sqlalchemy as sa
from alembic import op

revision = "c129a5aa0029"
down_revision = "c128a5aa0028"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ad_deliveries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ad_deliveries")),
    )
    op.create_index("ix_ad_deliveries_chat_sent", "ad_deliveries", ["chat_id", "sent_at"])


def downgrade():
    op.drop_index("ix_ad_deliveries_chat_sent", table_name="ad_deliveries")
    op.drop_table("ad_deliveries")
