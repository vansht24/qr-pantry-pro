"""Store a guest mobile on the bill without creating a customer."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    # Local bootstrap may already have created the current ORM schema.
    columns = sa.inspect(op.get_bind()).get_columns("bills")
    for column in columns:
        if column["name"] == "guest_phone":
            if not isinstance(column["type"], sa.Text) or not column["nullable"]:
                raise RuntimeError("Unexpected type for bills.guest_phone")
            return
    op.add_column("bills", sa.Column("guest_phone", sa.Text(), nullable=True))


def downgrade() -> None:
    # Older binaries ignore the column. Preserve guest details on rollback.
    pass
