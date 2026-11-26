"""Remember explicit opt-outs so playing a game never re-enrolls those members."""

import sqlalchemy as sa
from alembic import op

revision = "c130a5aa0030"
down_revision = "c129a5aa0029"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("memberships") as batch:
        batch.add_column(sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("memberships") as batch:
        batch.drop_column("opted_out_at")
