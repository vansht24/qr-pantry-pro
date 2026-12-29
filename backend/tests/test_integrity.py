from datetime import datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import expiry


def cart(product, **values):
    if "customer_id" not in values:
        values["guest_phone"] = "9000000001"
    return dict(
        local_id=str(uuid4()), items=[dict(product_id=product["id"], quantity=1)], **values
    )


def test_audit_and_stale_writes(shop, product):
    uid = shop.get("/api/auth/me").json()["user"]["id"]
    path = "/api/products/" + product["id"]
    sale = shop.post("/api/bills", json=cart(product)).json()
    assert shop.put(path, json={"quantity_in_stock": 10}).status_code == 409
    assert shop.put(path, json={"brand": "Farm"}).json()["quantity_in_stock"] == 9
    assert (
        shop.patch(
            path + "/stock", json=dict(operation="set", quantity=13, expected_quantity=10)
        ).status_code
        == 409
    )
    for op, qty in [("set", 12), ("subtract", 2), ("add", 1)]:
        assert shop.patch(
            path + "/stock", json=dict(operation=op, quantity=qty, expected_quantity=9)
        ).is_success
    assert shop.post(
        "/api/inventory-transactions",
        json=dict(
            product_id=product["id"], quantity=-2, transaction_type="adjustment", notes="damage"
        ),
    ).is_success
    moves = shop.get("/api/inventory-transactions").json()
    assert sorted(m["delta"] for m in moves) == [-2, -2, -1, 1, 3, 10]
    assert all(m["actor_id"] == uid and m["created_at"] and m["reference_type"] for m in moves)
    assert sum(m["delta"] for m in moves) == shop.get(path).json()["quantity_in_stock"] == 9
    bid = "/api/bills/" + sale["id"]
    assert shop.put(path, json=dict(name="New pear")).is_success
    assert shop.get(bid + "/items").json()[0]["product_name"] == "Pear"
    note = shop.post(bid + "/credit-notes", json=dict(reason="damaged", amount=1))
    assert note.json()["approved_by"] == uid
    assert shop.get(path).json()["quantity_in_stock"] == 9


def test_cutoff_and_late_capture(shop, product, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    monkeypatch.setattr(expiry, "CUTOFF", "18:00")
    monkeypatch.setattr(expiry, "now", lambda: datetime(2028, 1, 2, 12, 29))
    path = "/api/products/" + product["id"]
    assert shop.put(path, json=dict(expiry_date="2028-01-02")).is_success
    assert shop.post("/api/bills", json=cart(product)).is_success
    pending = shop.post("/api/bills", json=cart(product, payment_method="razorpay")).json()
    bid = "/api/bills/" + pending["id"]
    assert shop.post(bid + "/order").is_success
    draft = shop.post(
        "/api/bills", json=dict(bill_number=uuid4().hex, guest_phone="9000000001")
    ).json()
    url = "/api/bills/" + draft["id"]
    assert shop.post(url + "/items", json=cart(product)["items"][0]).is_success
    monkeypatch.setattr(expiry, "now", lambda: datetime(2028, 1, 2, 12, 30))
    assert shop.patch(url + "/finalize").status_code == 409
    assert (
        shop.post(url + "/payment", json=dict(method="cash", amount="5.45")).status_code == 409
    )
    assert shop.post(bid + "/order").status_code == 409
    for _ in range(2):
        assert (
            shop.post(bid + "/payment", json=dict(method="razorpay", amount="5.45")).json()[
                "state"
            ]
            == "reconciliation"
        )
    user = shop.get("/api/auth/me").json()["user"]
    for stamp in [datetime(2028, 1, 2, 12, 30), datetime(2028, 1, 3)]:
        monkeypatch.setattr(expiry, "now", lambda stamp=stamp: stamp)
        for method in ["cash", "upi", "card", "razorpay"]:
            assert (
                shop.post("/api/bills", json=cart(product, payment_method=method)).status_code
                == 409
            )
        assert (
            shop.post(
                "/api/bills",
                json=cart(product, queue_owner=dict(userId=user["id"], orgId=user["orgId"])),
            ).status_code
            == 409
        )
    assert shop.get(path).json()["quantity_in_stock"] == 9
    assert len(shop.get("/api/payments/reconciliation").json()) == 1


def invite(owner, client, role):
    email = uuid4().hex + "@example.com"
    password = "Qa1!" + uuid4().hex
    link = owner.post(
        "/api/auth/create-user",
        json=dict(full_name="Test Staff", role=role, phone="9999999999", email=email),
    ).json()["link"]
    uid = client.post(
        "/api/invite/accept", json=dict(token=link.split("token=")[1], password=password)
    ).json()["user_id"]
    credentials = dict(email=email, password=password)
    assert client.post("/api/auth/login", json=credentials).is_success
    return f"/api/auth/users/{uid}", credentials


def test_staff_scopes(shop, product):
    with TestClient(app) as manager, TestClient(app) as staff:
        manager_path, _ = invite(shop, manager, "store_manager")
        path, login = invite(manager, staff, "cashier")
        assert [u["role"] for u in manager.get("/api/auth/users").json()] == ["cashier"]
        assert manager.patch(manager_path + "/deactivate").status_code == 403
        for role in ["admin", "store_manager"]:
            assert manager.patch(path + "/role", json=dict(role=role)).status_code == 403
        assert shop.patch(path + "/role", json=dict(role="admin")).status_code == 403
        buyer = shop.post("/api/customers", json=dict(name="Buyer", phone="9999999999")).json()
        assert staff.get("/api/customers/selection").json() == [
            dict(id=buyer["id"], name="Buyer")
        ]
        assert staff.get("/api/products/search/A001").json()["buying_cost"] is None
        for endpoint in [
            "analytics",
            "dashboard/stats",
            "pos/metrics",
            "auth/users",
            "customers",
            "inventory-transactions",
            "payments/reconciliation",
        ]:
            assert staff.get("/api/" + endpoint).status_code == 403
        other = cart(product)
        hidden = shop.post("/api/bills", json=other).json()
        assert staff.post("/api/bills", json=other).status_code == 404
        for suffix in ["", "/items", "/payments"]:
            assert staff.get("/api/bills/" + hidden["id"] + suffix).status_code == 404
        own = staff.post("/api/bills", json=cart(product, customer_id=buyer["id"])).json()
        for endpoint in ["bills", "bills/today", "bills/page"]:
            rows = staff.get("/api/" + endpoint).json()
            assert [r["id"] for r in (rows["items"] if isinstance(rows, dict) else rows)] == [
                own["id"]
            ]
        assert "phone" not in staff.get("/api/bills/" + own["id"]).json()["customer"]
        assert (
            staff.post(
                "/api/bills/" + own["id"] + "/credit-notes",
                json=dict(reason="damage", amount=1),
            ).status_code
            == 403
        )
        assert manager.patch(path + "/deactivate").is_success
        assert staff.get("/api/auth/me").status_code == 401
        assert staff.post("/api/auth/login", json=login).status_code == 401
        assert manager.patch(path + "/activate").is_success
        assert staff.post("/api/auth/login", json=login).is_success
        assert manager.patch(path + "/role", json=dict(role="inventory_manager")).is_success
        assert staff.get("/api/auth/me").status_code == 401
        assert staff.post("/api/auth/login", json=login).is_success
        assert staff.put(
            "/api/products/" + product["id"], json=dict(brand="Inventory")
        ).is_success
        assert staff.get("/api/inventory-transactions").is_success
        assert set(staff.get("/api/reports/inventory").json()) == {"start", "end", "inventory"}
        assert staff.get("/api/analytics").status_code == 403
        assert staff.get("/api/bills").status_code == 403


def test_expiry_change_during_checkout(shop, product, monkeypatch):
    """An editor commits between initial cart validation and the fulfillment lock."""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    from threading import Event
    from uuid import UUID

    from sqlalchemy import update

    from backend.db import engine
    from backend.models import Product
    from backend.services import billing

    waiting = Event()
    lookup = billing.get_product

    def signal_lock(*args, **kwargs):
        if kwargs.get("lock"):
            waiting.set()
        return lookup(*args, **kwargs)

    monkeypatch.setattr(billing, "get_product", signal_lock)
    with ThreadPoolExecutor(1) as pool:
        with engine.begin() as editor:
            editor.execute(
                update(Product)
                .where(Product.id == UUID(product["id"]))
                .values(expiry_date=date(2000, 1, 1))
            )
            sale = pool.submit(shop.post, "/api/bills", json=cart(product))
            assert waiting.wait(5)
        assert sale.result(timeout=5).status_code == 409
    assert shop.get("/api/bills").json() == []
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 10
    assert [m["reference_type"] for m in shop.get("/api/inventory-transactions").json()] == [
        "opening"
    ]
