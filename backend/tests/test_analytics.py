from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.db import engine
from backend.main import app
from backend.models import Bill, Reservation
from backend.services.analytics import local_today, reporting_dates

URL = "/api/analytics?period=rolling&days=7"


def test_empty_and_access(shop):
    with TestClient(app) as guest:
        assert guest.get(URL).status_code == 401
    data = shop.get(URL).json()
    assert data["totalRevenue"] == data["totalBills"] == data["previousRevenue"] == 0
    assert data["topCustomers"] == data["topProducts"] == []
    assert data["inventory"]["products"] == 0
    assert len(data["dailySales"]) == 7 and all(not d["billCount"] for d in data["dailySales"])


def test_analytics_capture_and_isolation(shop, product, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    customer = shop.post("/api/customers", json={"name": "Buyer"}).json()["id"]
    cart = dict(
        local_id=str(uuid4()),
        customer_id=customer,
        items=[dict(product_id=product["id"], quantity=1)],
        payment_method="razorpay",
    )
    pending = shop.post("/api/bills", json=cart).json()["id"]
    assert shop.get(URL).json()["totalBills"] == 0
    path = f"/api/bills/{pending}/payment"
    for _ in range(2):
        assert shop.post("/api/bills", json=cart).json()["id"] == pending
        assert shop.post(path, json=dict(method="razorpay", amount="5.45")).json()["success"]
    assert shop.post(
        "/api/bills",
        json=cart | dict(payment_method="cash", local_id=str(uuid4()), tax_percent=5),
    ).is_success
    data = shop.get(URL).json()
    assert (data["totalRevenue"], data["totalBills"], data["averageBillValue"]) == (
        11.17,
        2,
        5.59,
    )
    assert data["repeatCustomers"] == data["newCustomers"] == data["uniqueCustomers"] == 1
    assert data["topCustomers"] == [dict(name="Buyer", spent=11.17, billCount=2)]
    assert data["topProducts"][0]["quantity"] == 2
    assert data["dailySales"][-1]["revenue"] == 11.17
    assert data["inventory"]["issued"] == 2
    assert data["revenueByPaymentMethod"] == [
        dict(name="cash", value=5.72),
        dict(name="razorpay", value=5.45),
    ]
    with TestClient(app) as other:
        assert other.post(
            "/api/auth/signup",
            json=dict(email=uuid4().hex + "@example.com", password=uuid4().hex),
        ).is_success
        isolated = other.get(URL + "&org_id=" + product["org_id"]).json()
        assert (
            isolated["totalBills"]
            == isolated["totalCustomers"]
            == isolated["inventory"]["units"]
            == isolated["inventory"]["issued"]
            == 0
        )
    # Inconsistent historical data must not recognize unfulfilled payments.
    for state in ["held", "released", "reconciliation", "resolved", "failed", "cancelled"]:
        with engine.begin() as db:
            db.execute(
                update(Reservation).where(Reservation.bill_id == pending).values(state=state)
            )
        assert shop.get(URL).json()["totalRevenue"] == 5.72


def test_range_finalization_in_store_time(shop, product):
    for stamp in [
        datetime(2024, 2, 28, 18, 29),
        datetime(2024, 2, 28, 18, 30),
        datetime(2024, 2, 29, 18, 29),
        datetime(2024, 2, 29, 18, 30),
    ]:
        bid = shop.post(
            "/api/bills",
            json=dict(
                guest_phone="9000000001", items=[dict(product_id=product["id"], quantity=1)]
            ),
        ).json()["id"]
        with engine.begin() as db:
            db.execute(update(Bill).where(Bill.id == bid).values(finalized_at=stamp))
    data = shop.get("/api/analytics?period=custom&start=2024-02-29&end=2024-02-29").json()
    assert data["dailySales"] == [dict(date="2024-02-29", revenue=10.90, billCount=2)]
    assert data["totalRevenue"] == 10.90 and data["previousRevenue"] == 5.45
    assert data["previousStart"] == data["previousEnd"] == "2024-02-28"
    assert data["inventory"]["issued"] == 0
    assert reporting_dates(date(2024, 3, 12), 30, "last_month", None, None) == (
        date(2024, 2, 1),
        date(2024, 2, 29),
    )
    assert reporting_dates(date(2024, 3, 12), 30, "month", None, None) == (
        date(2024, 3, 1),
        date(2024, 3, 12),
    )


@pytest.mark.parametrize(
    "params",
    [
        "period=custom",
        "period=custom&start=2025-01-01&end=2024-01-01",
        "period=custom&start=2020-01-01&end=2024-01-01",
        "period=rolling&days=0",
    ],
)
def test_invalid_ranges(shop, params):
    assert shop.get("/api/analytics?" + params).status_code == 400


def test_stock_and_expiry(shop, product):
    for qty, offset in [(0, -1), (1, 0), (5, 7), (8, 8)]:
        assert shop.post(
            "/api/products",
            json=product
            | dict(
                barcode=uuid4().hex,
                quantity_in_stock=qty,
                min_stock_level=5,
                expiry_date=str(local_today() + timedelta(days=offset)),
            ),
        ).is_success
    for kind, qty in [("in", 4), ("out", 2), ("adjustment", -1)]:
        assert shop.post(
            "/api/inventory-transactions",
            json=dict(product_id=product["id"], transaction_type=kind, quantity=qty),
        ).is_success
    stock = shop.get(URL).json()["inventory"]
    assert stock == dict(
        asOf=str(local_today()),
        products=5,
        units=25,
        out=1,
        healthy=2,
        low=2,
        unknown=0,
        expired=1,
        soon=2,
        later=1,
        undated=1,
        received=4,
        issued=2,
        adjusted=1,
    )
