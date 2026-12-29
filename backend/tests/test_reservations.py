import hmac
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.db import engine, now
from backend.models import Reservation
from backend.services import providers
from backend.services.reservations import sweep


def cart(product):
    return dict(
        items=[dict(product_id=product["id"], quantity=10)],
        local_id=str(uuid4()),
        guest_phone="9000000001",
        payment_method="razorpay",
    )


def expire(bid):
    with Session(engine) as db, db.begin():
        db.get_one(Reservation, UUID(bid)).expires_at = now() - timedelta(seconds=1)


def test_simultaneous(shop, product, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: shop.post("/api/bills", json=cart(product)), range(2))
        )
    assert sorted(x.status_code for x in results) == [201, 409]
    bid = next(x.json()["id"] for x in results if x.is_success)
    path = "/api/bills/" + bid
    assert (
        shop.post("/api/bills", json=cart(product) | dict(payment_method="cash")).status_code
        == 409
    )
    assert shop.delete("/api/products/" + product["id"]).status_code == 409
    assert (
        shop.patch(
            "/api/products/" + product["id"] + "/stock",
            json=dict(operation="subtract", quantity=1),
        ).status_code
        == 409
    )
    with ThreadPoolExecutor(2) as pool:
        assert all(
            pool.map(
                lambda _: (
                    shop.post(
                        path + "/payment", json=dict(method="razorpay", amount="54.50")
                    ).is_success
                ),
                range(2),
            )
        )
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 0
    assert (
        sum(
            m["reference_type"] == "sale"
            for m in shop.get("/api/inventory-transactions").json()
        )
        == 1
    )


def test_expiry_restart(shop, product, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    data = cart(product)
    with ThreadPoolExecutor(2) as pool:
        ids = list(
            pool.map(lambda _: shop.post("/api/bills", json=data).json()["id"], range(2))
        )
    assert ids[0] == ids[1]
    with Session(engine) as db:
        r = db.get_one(Reservation, UUID(ids[0]))
        assert 895 < (r.expires_at - now()).total_seconds() <= 900
    expire(ids[0])
    sweep()
    sweep()
    assert shop.post("/api/bills", json=cart(product) | dict(payment_method="cash")).is_success


def test_provider_recovery(shop, product, monkeypatch):
    bid = shop.post("/api/bills", json=cart(product)).json()["id"]
    path = "/api/bills/" + bid
    order = "order_" + uuid4().hex
    with (
        patch.object(providers, "required", return_value="fixture"),
        patch.object(
            providers, "razorpay", return_value=dict(id=order, amount=5450, currency="INR")
        ) as create,
    ):
        for _ in range(2):
            assert shop.post(path + "/order").is_success
        assert create.call_count == 1
    failed = dict(order_id=order, status="failed")
    with patch.object(
        providers,
        "razorpay",
        side_effect=[
            dict(id=order, status="attempted", amount_paid=0, attempts=1),
            dict(count=1, items=[failed]),
        ],
    ):
        assert shop.post(path + "/refresh").json()["state"] == "held"
    expire(bid)
    with patch.object(providers, "razorpay", side_effect=HTTPException(502)):
        sweep()
    assert shop.get(path + "/payments").json()["state"] == "pending_payment"
    status = dict(id=order, status="attempted", amount_paid=0, attempts=1)
    for state, expected in [("authorized", "held"), ("failed", "released")]:
        with patch.object(
            providers,
            "razorpay",
            side_effect=[status, dict(count=1, items=[dict(order_id=order, status=state)])],
        ):
            assert shop.post(path + "/refresh").json()["state"] == expected
    assert shop.post("/api/bills", json=cart(product) | dict(payment_method="cash")).is_success
    secret = secrets.token_hex()
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", secret)
    payment = dict(
        id="pay_" + uuid4().hex, status="captured", order_id=order, amount=5450, currency="INR"
    )
    body = json.dumps(
        dict(
            event="payment.captured", created_at=300, payload=dict(payment=dict(entity=payment))
        )
    ).encode()
    for event in [order, order, order + "retry"]:
        assert shop.post(
            "/api/payments/webhook",
            content=body,
            headers={
                "X-Razorpay-Signature": hmac.digest(secret.encode(), body, "sha256").hex(),
                "X-Razorpay-Event-Id": event,
            },
        ).is_success
    queue = "/api/payments/reconciliation"
    assert shop.get(queue).json()[0]["state"] == "reconciliation"
    assert shop.get("/api/pos/metrics").json()["todayBills"] == 1
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 0
    for _ in range(2):
        assert (
            shop.post(queue + "/" + bid, json=dict(note="Reviewed offline")).json()["state"]
            == "resolved"
        )


def test_lost_capture_callback(shop, product):
    bid = shop.post("/api/bills", json=cart(product)).json()["id"]
    order = "order_" + uuid4().hex
    path = "/api/bills/" + bid
    with (
        patch.object(providers, "required", return_value="fixture"),
        patch.object(
            providers, "razorpay", return_value=dict(id=order, amount=5450, currency="INR")
        ),
    ):
        assert shop.post(path + "/order").is_success
    expire(bid)
    payment = dict(
        id="pay_" + uuid4().hex, status="captured", order_id=order, amount=5450, currency="INR"
    )

    def provider(route):
        if route.endswith("/payments"):
            return dict(count=1, items=[payment])
        return dict(id=order, status="paid", amount_paid=5450, attempts=1)

    with patch.object(providers, "razorpay", side_effect=provider):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: sweep(), range(2)))
    assert shop.get(path + "/payments").json()["state"] == "finalized"
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 0
    assert (
        sum(
            m["reference_type"] == "sale"
            for m in shop.get("/api/inventory-transactions").json()
        )
        == 1
    )


def test_reservation_requires_retry_key(shop, product):
    data = cart(product)
    del data["local_id"]
    assert shop.post("/api/bills", json=data).status_code == 400
    assert shop.get("/api/bills").json() == []
