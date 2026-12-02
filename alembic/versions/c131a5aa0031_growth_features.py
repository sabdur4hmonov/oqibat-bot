"""Phase 31 growth: birthdays, ambassador/source tracking, league consent, Kun so'zi."""

import sqlalchemy as sa
from alembic import op

revision = "c131a5aa0031"
down_revision = "c130a5aa0030"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("chats") as batch:
        batch.add_column(sa.Column("added_by", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("added_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("next_birthday_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column(
                "league_visible", sa.Boolean(), nullable=False, server_default=sa.text("false")
            )
        )
        batch.create_index("ix_chats_added_by", ["added_by"])
        batch.create_index("ix_chats_next_birthday_at", ["next_birthday_at"])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("birthday_day", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("birthday_month", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("source", sa.String(length=32), nullable=True))
        batch.create_index("ix_users_birthday_month", ["birthday_month"])
        batch.create_index("ix_users_source", ["source"])
    op.create_table(
        "word_games",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("guesses", sa.JSON(), nullable=False),
        sa.Column("solved", sa.Boolean(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shared_chat_id", sa.BigInteger(), nullable=True),
        sa.Column("shared_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_word_games_user_id_users"),
        sa.PrimaryKeyConstraint("user_id", "local_date", name="pk_word_games"),
    )
    op.create_index("ix_word_games_shared", "word_games", ["shared_chat_id", "local_date"])


def downgrade():
    op.drop_index("ix_word_games_shared", table_name="word_games")
    op.drop_table("word_games")
    with op.batch_alter_table("users") as batch:
        batch.drop_index("ix_users_source")
        batch.drop_index("ix_users_birthday_month")
        batch.drop_column("source")
        batch.drop_column("birthday_month")
        batch.drop_column("birthday_day")
    with op.batch_alter_table("chats") as batch:
        batch.drop_index("ix_chats_next_birthday_at")
        batch.drop_index("ix_chats_added_by")
        batch.drop_column("league_visible")
        batch.drop_column("next_birthday_at")
        batch.drop_column("added_at")
        batch.drop_column("added_by")
