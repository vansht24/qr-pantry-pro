"""Preserve attribution for new transactions without guessing historical facts."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    schema: dict[str, dict[str, sa.types.TypeEngine]] = {
        "bills": {
            "created_by": sa.Integer(),
            "store_id": sa.Uuid(),
            "organization_name": sa.Text(),
            "store_name": sa.Text(),
        },
        "bill_items": {"product_name": sa.Text()},
        "credit_notes": {"approved_by": sa.Integer()},
        "inventory_transactions": {"actor_id": sa.Integer(), "delta": sa.Integer()},
    }
    for table, fields in schema.items():
        existing = {c["name"]: c["type"] for c in inspector.get_columns(table)}
        for name, kind in fields.items():
            if name not in existing:
                op.add_column(table, sa.Column(name, kind, nullable=True))
            elif not isinstance(existing[name], type(kind)):
                raise RuntimeError(f"Unexpected type for {table}.{name}")


def downgrade() -> None:
    # Retain the evidence on rollback, including credits and invoice snapshots.
    pass
