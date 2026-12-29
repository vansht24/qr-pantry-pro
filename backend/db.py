import os
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from backend.models import Base


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def database_url() -> URL:
    url = make_url(os.environ["DATABASE_URL"])
    if url.get_backend_name() not in ("postgresql", "postgres"):
        raise RuntimeError("PostgreSQL required")
    if os.getenv("APP_ENV", "development") in ("staging", "production") and url.query.get(
        "sslmode"
    ) not in ("require", "verify-ca", "verify-full"):
        raise RuntimeError("TLS required for PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=3,
    pool_timeout=5,
    hide_parameters=True,
    connect_args={"connect_timeout": 5, "prepare_threshold": None},
)


def transaction() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db, db.begin():
        db.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        yield db


DB = Annotated[Session, Depends(transaction, scope="function")]


def row(obj: Base) -> dict[str, Any]:
    """Match pg's numeric strings and Express UTC timestamp responses."""
    data = {}
    for column in inspect(type(obj)).columns:
        if column.key in {"password", "token_hash", "refresh_token_hash"}:
            continue
        value = getattr(obj, column.key)
        if isinstance(value, Decimal):
            value = format(value, ".2f")
        if isinstance(value, datetime):
            value = value.isoformat(timespec="milliseconds") + "Z"
        data[column.key] = value
    return data
