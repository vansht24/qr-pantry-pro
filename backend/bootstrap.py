"""Create an empty, local development schema. Never run against an existing app."""

import os

from sqlalchemy import insert, inspect

from backend.db import engine
from backend.models import Base, Role


def bootstrap() -> None:
    url = engine.url
    if (
        os.getenv("APP_ENV") not in {"development", "test"}
        or url.host not in {None, "localhost", "127.0.0.1", "db"}
        or url.database not in {"pantrypal_test", "pantrypal_dev"}
        or (url.query.get("host") and not str(url.query["host"]).startswith("/"))
    ):
        raise RuntimeError("Only a local PantryPal development/test database is supported")
    with engine.begin() as conn:
        if inspect(conn).get_table_names():
            raise RuntimeError("Database must be empty")
        Base.metadata.create_all(conn)
        conn.execute(
            insert(Role),
            [
                {"name": name}
                for name in ("admin", "store_manager", "inventory_manager", "cashier")
            ],
        )


if __name__ == "__main__":
    bootstrap()
