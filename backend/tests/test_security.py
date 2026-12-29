import secrets
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from backend.db import engine, now
from backend.main import validate_origins
from backend.models import UserInvite


def test_setup_invitation(shop):
    response = shop.post(
        "/api/auth/create-user",
        json=dict(
            email=uuid4().hex + "@example.com",
            full_name="New Staff",
            phone="1234567890",
            role="cashier",
        ),
    )
    assert response.status_code == 201 and "password" not in response.text
    entry = response.json()["invite"]
    assert "token_hash" not in entry
    with engine.begin() as conn:
        conn.execute(
            update(UserInvite)
            .where(UserInvite.id == entry["id"])
            .values(expires_at=now() - timedelta(seconds=1))
        )
    assert (
        shop.post(
            "/api/invite/accept",
            json=dict(
                token=response.json()["link"].split("token=")[1],
                password=secrets.token_hex(12) + "Aa1!",
            ),
        ).status_code
        == 400
    )


def test_queue_scope(shop, product):
    me = shop.get("/api/auth/me").json()["user"]
    for org, user in [(me["orgId"], me["id"] + 1), (str(uuid4()), me["id"])]:
        sale = dict(
            local_id=str(uuid4()),
            queue_owner=dict(orgId=org, userId=user),
            items=[dict(product_id=product["id"], quantity=1)],
        )
        assert shop.post("/api/bills", json=sale).status_code == 403
    assert shop.get("/api/bills").json() == []


@pytest.mark.parametrize(
    "origin",
    [
        "http://test.invalid",
        "https://*.invalid",
        "https://user@test.invalid",
        "https://test.invalid/path",
    ],
)
def test_secure_config(origin):
    with pytest.raises(RuntimeError):
        validate_origins([origin], origin, True)
