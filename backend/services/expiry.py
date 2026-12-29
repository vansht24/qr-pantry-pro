"""Store-local sale cutoff, checked again under the fulfillment locks."""

import os
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from backend.db import now
from backend.models import Product

ZONE = ZoneInfo("Asia/Kolkata")
CUTOFF = os.getenv("STORE_EXPIRY_CUTOFF", "24:00")
if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", CUTOFF):
    raise ValueError("STORE_EXPIRY_CUTOFF must be HH:MM or 24:00")


def check_expiry(product: Product, at: datetime | None = None) -> None:
    local = (at or now()).replace(tzinfo=UTC).astimezone(ZONE)
    expiry = product.expiry_date
    if expiry and (
        expiry < local.date() or (expiry == local.date() and local.strftime("%H:%M") >= CUTOFF)
    ):
        raise HTTPException(
            409,
            f"{product.name} has expired or passed the sale cutoff",
            headers={"X-Pantry-Error": "product-expired"},
        )
