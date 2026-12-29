"""Adopt an existing schema without changing PantryPal objects."""

import json
from pathlib import Path

from alembic import op
from sqlalchemy import inspect
from sqlalchemy.engine import Connection

revision = "0001"
down_revision = None


def validate(connection: Connection) -> None:
    # Keep this revision independent of future ORM changes.
    expected = json.loads(Path(__file__).with_name("0001_schema.json").read_text())
    inspector = inspect(connection)
    missing = []
    for name, table in expected.items():
        if not inspector.has_table(name):
            missing.append(name)
            continue
        columns = {
            c["name"]: c["type"].compile(dialect=connection.dialect)
            + ("?" if c["nullable"] else "")
            for c in inspector.get_columns(name)
        }
        for key, value in table["columns"].items():
            if columns.get(key) != value:
                missing.append(f"{name}.{key}")
        if inspector.get_pk_constraint(name)["constrained_columns"] != table["pk"]:
            missing.append(name + " primary key")
        unique = [u["column_names"] for u in inspector.get_unique_constraints(name)]
        if any(keys not in unique for keys in table["unique"]):
            missing.append(name + " unique constraints")
        foreign = {
            fk["constrained_columns"][0]: [
                fk["referred_table"] + "." + fk["referred_columns"][0],
                fk.get("options", {}).get("ondelete", "NO ACTION"),
            ]
            for fk in inspector.get_foreign_keys(name)
            if len(fk["constrained_columns"]) == 1
        }
        for key, ref in table["fk"].items():
            if foreign.get(key) != ref:
                missing.append(f"{name}.{key} foreign key")
    if missing:
        raise RuntimeError("Schema mismatch. Review before adoption: " + ", ".join(missing))


def upgrade() -> None:
    validate(op.get_bind())


def downgrade() -> None:
    # No application tables were created by this revision.
    return None
