"""Add checkout state without rewriting historical sales."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    conn = op.get_bind()
    if sa.inspect(conn).has_table("checkout_reservations"):
        cols = {c["name"] for c in sa.inspect(conn).get_columns("checkout_reservations")}
        if cols != {
            "bill_id",
            "cashier",
            "expires_at",
            "state",
            "provider",
            "order_id",
            "payment_id",
            "resolution",
            "resolved_by",
            "resolved_at",
        }:
            raise RuntimeError("Unexpected reservation schema")
        return
    op.create_table(
        "checkout_reservations",
        sa.Column("bill_id", sa.Uuid, sa.ForeignKey("bills.id"), primary_key=True),
        sa.Column("cashier", sa.Integer, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("order_id", sa.Text, unique=True),
        sa.Column("payment_id", sa.Text, unique=True),
        sa.Column("resolution", sa.Text),
        sa.Column("resolved_by", sa.Integer),
        sa.Column("resolved_at", sa.DateTime),
    )
    op.create_index(
        "ix_checkout_reservations_expires_at", "checkout_reservations", ["expires_at"]
    )


def downgrade() -> None:
    # Keep financial evidence, including reservations awaiting provider confirmation.
    pass
