import hmac
import json
import secrets
from unittest.mock import patch
from uuid import uuid4

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from backend.db import engine
from backend.models import Product
from backend.routes import subscriptions


def test_migration(shop, product):
    config = Config("alembic.ini")
    with engine.connect() as conn:
        snapshot = conn.execute(select(Product).where(Product.id == product["id"])).one()
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert (
            conn.execute(select(Product).where(Product.id == product["id"])).one() == snapshot
        )


def test_db_outage(client):
    with patch.object(
        engine,
        "connect",
        side_effect=OperationalError(None, None, Exception("private sentinel")),
    ):
        r = client.get("/health/ready")
        assert r.status_code == 503 and "sentinel" not in r.text
        assert client.get("/health/live").is_success


def test_provider_failure(client, monkeypatch):
    for k in ("RAZORPAY_KEY_SECRET", "RAZORPAY_KEY_ID", "RAZORPAY_PLAN_ID_STARTER_MONTHLY"):
        monkeypatch.setenv(k, secrets.token_hex())
    with patch.object(httpx, "request", side_effect=httpx.ConnectError("sentinel")):
        r = client.post("/api/payments/create-subscription", json={})
        assert r.status_code == 502 and "sentinel" not in r.text
    with patch.object(
        httpx,
        "request",
        return_value=httpx.Response(
            200, json=[], request=httpx.Request("GET", "https://example.com")
        ),
    ):
        assert client.post("/api/payments/create-subscription", json={}).status_code == 502


def test_onboarding(client, credentials, monkeypatch):
    secret = secrets.token_hex()
    sub = "sub_" + uuid4().hex
    for k in (
        "RAZORPAY_KEY_SECRET",
        "RAZORPAY_KEY_ID",
        "RAZORPAY_WEBHOOK_SECRET",
        "RAZORPAY_PLAN_ID_PREMIUM_MONTHLY",
    ):
        monkeypatch.setenv(k, secret)
    assert client.get("/api/plans").json()["plans"][1]["price"] == 999
    with patch.object(
        subscriptions,
        "razorpay",
        side_effect=lambda path, *args: (
            charge
            if path.startswith("payments/")
            else {"id": sub, "plan_id": secret, "status": "active"}
        ),
    ):
        assert (
            client.post(
                "/api/payments/create-subscription", json={"plan": "premium-monthly"}
            ).json()["subscription_id"]
            == sub
        )
        data = dict(
            plan="premium-monthly",
            razorpay_subscription_id=sub,
            razorpay_payment_id="pay_test",
            razorpay_signature="0" * 64,
        )
        assert client.post("/api/payments/verify", json=data).status_code == 400
        data["razorpay_signature"] = hmac.digest(
            secret.encode(), f"pay_test|{sub}".encode(), "sha256"
        ).hex()
        charge = dict(id="pay_test", status="captured", amount=99900, currency="USD")
        assert client.post("/api/payments/verify", json=data).status_code == 400
        charge.update(currency="INR", amount=39900)
        assert client.post("/api/payments/verify", json=data).status_code == 400
        charge.update(amount=99900)
        token = client.post("/api/payments/verify", json=data).json()["onboardingToken"]
    org = dict(
        organization={"name": "Testing"},
        stores=[{"name": "Store"}],
        admin=credentials,
        onboarding_token=token,
    )
    assert client.post("/api/auth/register-organization", json=org).status_code == 201
    assert client.post("/api/auth/register-organization", json=org).status_code == 409
    assert client.post(
        "/api/auth/login",
        json=dict(username=credentials["username"], password=credentials["password"]),
    ).is_success
    assert client.get("/api/subscription/status").json()["limits"]["tier"] == "premium"
    body = json.dumps(
        dict(
            created_at=200,
            event="subscription.paused",
            payload={"subscription": {"entity": {"id": sub}}},
        )
    ).encode()
    assert client.post("/api/payments/webhook", content=body).status_code == 400
    assert client.post(
        "/api/payments/webhook",
        content=body,
        headers={
            "X-Razorpay-Event-Id": sub + "pause",
            "X-Razorpay-Signature": hmac.digest(secret.encode(), body, "sha256").hex(),
        },
    ).is_success
    for event_id, stamp in [(sub + "pause", 300), (sub + "stale", 100)]:
        event = json.dumps(
            dict(
                created_at=stamp,
                event="subscription.resumed",
                payload={"subscription": {"entity": {"id": sub}}},
            )
        ).encode()
        assert client.post(
            "/api/payments/webhook",
            content=event,
            headers={
                "X-Razorpay-Event-Id": event_id,
                "X-Razorpay-Signature": hmac.digest(secret.encode(), event, "sha256").hex(),
            },
        ).is_success
    assert client.get("/api/subscription/status").json()["status"] == "paused"


def test_notifications(shop, monkeypatch):
    monkeypatch.setenv("ENABLE_EMAIL_INVITES", "true")
    monkeypatch.setenv("ENABLE_SMS_INVITES", "true")
    role = shop.get("/api/rbac/roles").json()[0]
    from backend.routes import staff

    with patch.object(staff, "send_mail") as mail, patch.object(staff, "send_sms") as sms:
        data = dict(
            email=uuid4().hex + "@example.com",
            phone="1234567890",
            full_name="Staff Member",
            role_id=role["id"],
        )
        r = shop.post("/api/org/invite", json=data)
        assert r.status_code == 201
        mail.assert_called_once()
        sms.assert_called_once()
        assert shop.delete("/api/org/invites/" + r.json()["invite"]["id"]).is_success
        assert shop.post("/api/auth/create-user", json=dict(data, role="cashier")).is_success
        assert mail.call_count == 2


def test_express_contracts(client, credentials):
    """Status and top-level keys captured from bec6b7a with local pg transport."""
    from pathlib import Path

    contracts = json.loads(Path(__file__).with_name("express_contracts.json").read_text())
    bodies = {
        "auth/register-organization": dict(
            organization={"name": "Shop"}, stores=[{"name": "Main"}], admin=credentials
        ),
        "auth/login": dict(username=credentials["username"], password=credentials["password"]),
        "products": dict(
            name="Pear",
            category="Fruit",
            barcode="A001",
            mrp="5.45",
            buying_cost="3",
            quantity_in_stock=10,
        ),
        "customers": dict(name="Test", phone="1234567890"),
    }
    for route, (status, expected) in contracts.items():
        method, path = route.split()
        response = client.request(
            method, "/api/" + path, json=bodies.get(path, {}) if method == "post" else None
        )
        assert response.status_code == status, route
        body = response.json()
        keys = sorted(body) if isinstance(body, dict) else [str(i) for i in range(len(body))]
        assert keys == expected, route


def test_walk_in_and_receipt(shop, product):
    data = dict(
        items=[dict(product_id=product["id"], quantity=2)],
        new_customer_name="Walk In",
        tax_percent=5,
    )
    bill = shop.post("/api/bills", json=data).json()
    receipt = shop.get("/api/bills/" + bill["id"]).json()
    assert receipt["total_amount"] == 11.45
    assert receipt["customer"]["name"] == "Walk In"
    assert receipt["items"][0]["product_name"] == "Pear"
    assert shop.post("/api/bills/" + bill["id"] + "/email-receipt").status_code == 501
    assert shop.post("/api/bills/send-ebill").status_code == 501
    assert shop.get("/api/debug/context").json()["roles"] == ["admin"]
    assert shop.get("/api/stores").json()[0]["name"] == "Main"


def test_schema_drift():
    from importlib import import_module

    import pytest
    from sqlalchemy import text

    baseline = import_module("backend.migrations.versions.0001_existing")
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE products RENAME COLUMN barcode TO unexpected_code"))
            with pytest.raises(RuntimeError, match="products.barcode"):
                baseline.validate(conn)
        finally:
            conn.rollback()
        baseline.validate(conn)


def test_store_and_role_limits(client, credentials):
    data = dict(
        admin=credentials,
        organization={"name": "Store Test"},
        stores=[{"name": "One"}, {"name": "Two"}],
    )
    assert client.post("/api/auth/register-organization", json=data).status_code == 400
    data["stores"].pop()
    assert client.post("/api/auth/register-organization", json=data).status_code == 201
    assert client.post(
        "/api/auth/login",
        json={"username": credentials["username"], "password": credentials["password"]},
    ).is_success
    role = next(
        r["id"] for r in client.get("/api/rbac/roles").json() if r["name"] == "store_manager"
    )
    for expected in (201, 201, 201, 403):
        assert (
            client.post(
                "/api/org/invite",
                json=dict(
                    full_name="Manager", role_id=role, email=uuid4().hex + "@example.com"
                ),
            ).status_code
            == expected
        )


def test_smtp_and_twilio_transports(monkeypatch):
    from backend.services import providers

    for key in (
        "SMTP_HOST",
        "SMTP_USER",
        "SMTP_PASS",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_PHONE_NUMBER",
    ):
        monkeypatch.setenv(key, secrets.token_hex())
    monkeypatch.setenv("SMTP_SECURE", "false")
    with patch.object(providers.smtplib, "SMTP") as smtp:
        providers.send_mail("test@example.com", "Invitation", "Example")
        server = smtp.return_value.__enter__.return_value
        server.starttls.assert_called_once()
        server.login.assert_called_once()
        server.send_message.assert_called_once()
    with patch.object(httpx, "post") as post:
        providers.send_sms("1234567890", "Example")
        post.return_value.raise_for_status.assert_called_once()


def test_razorpay_capture(shop, product):
    from fastapi import HTTPException

    from backend.services import providers

    cart = dict(
        local_id=str(uuid4()),
        guest_phone="9000000001",
        payment_method="razorpay",
        items=[dict(product_id=product["id"], quantity=1)],
    )
    b = shop.post("/api/bills", json=cart).json()
    assert shop.post("/api/bills", json=cart).json()["id"] == b["id"]
    data = dict(method="razorpay", amount="5.45", razorpay_payment_id="pay_" + uuid4().hex)
    path = "/api/bills/" + b["id"]
    assert shop.get(path + "/payments").json()["state"] == "pending_payment"
    assert shop.patch(path + "/finalize").status_code == 409
    assert (
        shop.post(path + "/payment", json=dict(method="cash", amount="5.45")).status_code == 409
    )
    assert shop.get("/api/pos/metrics").json()["todayBills"] == 0
    order_id = "order_" + uuid4().hex
    with (
        patch.object(providers, "required", return_value="fixture"),
        patch.object(
            providers, "razorpay", return_value=dict(id=order_id, amount=545, currency="INR")
        ),
    ):
        assert shop.post(path + "/order").is_success
    capture = dict(
        order_id=order_id,
        id=data["razorpay_payment_id"],
        status="captured",
        currency="INR",
        amount=545,
        notes=dict(bill_id=b["id"]),
    )
    for bad in [
        dict(status="failed"),
        dict(amount=546),
        dict(currency="USD"),
        dict(id="pay_wrong"),
        dict(notes={"bill_id": "wrong"}),
    ]:
        with patch.object(providers, "razorpay", return_value=capture | bad):
            assert shop.post(path + "/payment", json=data).status_code == 400
    with patch.object(providers, "razorpay", side_effect=HTTPException(502)):
        assert shop.post(path + "/payment", json=data).status_code == 502
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 10
    with patch.object(providers, "razorpay", return_value=capture) as provider:
        for _ in range(2):
            assert shop.post(path + "/payment", json=data).is_success
        assert provider.call_count == 1
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 9
    assert shop.get("/api/pos/metrics").json()["todayBills"] == 1
    assert (
        shop.post(
            path + "/payment", json=data | dict(razorpay_payment_id="pay_other")
        ).status_code
        == 409
    )


def test_safe_monitoring(client, monkeypatch):
    from backend import monitoring

    monkeypatch.setenv("SENTRY_DSN", "https://public@example.com/1")
    monkeypatch.setenv("APP_ENV", "development")
    with patch.object(monitoring.sentry_sdk, "capture_message") as capture:
        monitoring.report_failure(ValueError("sensitive sentinel"))
        capture.assert_called_once_with("ValueError", level="error")
    assert monitoring.safe_event(
        {"request": {"cookies": "sentinel"}, "level": "error", "extra": {"private": 1}}, {}
    ) == {"level": "error"}
    client.get("/health/live")
    assert "http_requests_total" in client.get("/metrics").text
