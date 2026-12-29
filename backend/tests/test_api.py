import base64
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient

from backend.db import now
from backend.main import app
from backend.security import ACCESS, COOKIE
from backend.services.billing import cents


def test_registration(client, credentials):
    assert client.get("/api/products").status_code == 401
    assert client.post("/api/auth/register", json={}).status_code == 400
    r = client.post("/api/auth/register", json=dict(credentials, role="admin"))
    assert (
        r.status_code == 201
        and "password" not in r.text
        and r.json()["user"]["role"] != "admin"
    )
    assert client.post("/api/auth/register", json=credentials).status_code == 409
    credentials.pop("email")
    assert (
        client.post("/api/auth/login", json=dict(credentials, password="incorrect")).status_code
        == 401
    )
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.get("/api/products").status_code == 403


def test_tokens(client, credentials):
    data = client.post("/api/auth/signup", json=credentials).json()
    token = data["access_token"]
    old = client.cookies[COOKIE]
    header = {"Authorization": "Bearer " + token}
    assert client.get("/api/auth/me", headers=header).status_code == 200
    expired = jwt.encode({"kind": "access", "sub": "1", "exp": 0}, ACCESS, algorithm="HS256")
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Bearer " + expired}).status_code
        == 401
    )
    assert client.post("/api/auth/refresh").status_code == 200
    assert client.get("/api/auth/me", headers=header).status_code == 401
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set(COOKIE, old)
    assert client.post("/api/auth/refresh").status_code == 401


def test_tenants(shop, product):
    with TestClient(app) as other:
        assert other.post(
            "/api/auth/signup",
            json={"email": uuid4().hex + "@example.com", "password": secrets.token_hex()},
        ).is_success
        assert other.get("/api/products").json() == []
        path = "/api/products/" + product["id"]
        assert other.get(path).status_code == 404
        assert other.post(path + "/generate-qr").status_code == 404
        assert (
            other.patch(path + "/stock", json={"operation": "add", "quantity": 1}).status_code
            == 404
        )
        assert (
            other.patch(
                "/api/auth/users/"
                + str(shop.get("/api/auth/me").json()["user"]["id"])
                + "/deactivate"
            ).status_code
            == 404
        )


def test_inventory(shop, product):
    path = "/api/products/" + product["id"]
    assert shop.get("/api/products?q=Pe").json() == [product]
    assert shop.post("/api/products", json=product).status_code == 409
    assert shop.put(path, json={"brand": "Farm"}).json()["brand"] == "Farm"
    for qty in [-1, 2.3, 11, 2**31]:
        assert (
            shop.patch(
                path + "/stock", json={"operation": "subtract", "quantity": qty}
            ).status_code
            == 400
        )
    for op, qty, expected in [("set", 5, 5), ("subtract", 1, 4), ("add", 2, 6)]:
        assert (
            shop.patch(
                path + "/stock",
                json={"operation": op, "quantity": qty, "expected_quantity": 10},
            ).json()["quantity_in_stock"]
            == expected
        )
    for kind in ["in", "out", "adjustment"]:
        assert (
            shop.post(
                "/api/inventory-transactions",
                json=dict(product_id=product["id"], transaction_type=kind, quantity=2),
            ).status_code
            == 201
        )
    assert len(shop.get("/api/inventory-transactions").json()) == 7
    assert shop.patch(path + "/archive").is_success
    assert shop.get(path).status_code == 404
    assert shop.patch(path + "/unarchive").is_success
    assert shop.delete(path).is_success


def test_concurrency(shop, product):
    path = "/api/products/" + product["id"]

    def sell(_):
        return shop.patch(
            path + "/stock", json=dict(operation="subtract", quantity=7)
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(sell, range(2))) == [200, 400]
    assert shop.get(path).json()["quantity_in_stock"] == 3


def test_batch_qr(shop, product):
    import png
    import zxingcpp

    ids = [product["id"]] + [
        shop.post("/api/products", json=dict(product, barcode=str(i))).json()["id"]
        for i in range(4)
    ]

    def generate(pid):
        result = shop.post("/api/products/" + pid + "/generate-qr").json()
        raw = base64.b64decode(result["qr_code_image"].split(",")[1])
        width, height, rows, _ = png.Reader(bytes=raw).asRGB8()
        pixels = memoryview(b"".join(bytes(r) for r in rows)).cast("B", (height, width, 3))
        return zxingcpp.read_barcode(pixels).text

    with ThreadPoolExecutor(5) as pool:
        assert list(pool.map(generate, ids)) == ids
    for code in (ids[0], json.dumps({"id": ids[0]}), "A001"):
        assert shop.get("/api/products/search/" + code).json()["id"] == ids[0]
    assert shop.get("/api/products/search/invalid").status_code == 404
    assert (
        shop.post("/api/products/" + ids[0] + "/generate-barcode").json()["barcode"] == "A001"
    )


def test_expiry(shop, product):
    for days in [-1, 0, 1, 7, 8]:
        date = (now().date() + timedelta(days=days)).isoformat()
        assert shop.post(
            "/api/products", json=dict(product, expiry_date=date, barcode=str(days))
        ).is_success
    stats = shop.get("/api/dashboard/stats").json()
    assert stats["totalProducts"] == 6 and stats["expiringProducts"] == 2


def test_sale(shop, product):
    customer = {"name": "Test", "phone": "1234567890"}
    cid = shop.post("/api/customers", json=customer).json()["id"]
    assert shop.post("/api/customers", json=customer).status_code == 409
    draft = dict(bill_number=uuid4().hex, customer_id=cid)
    bill = shop.post("/api/bills", json=draft).json()
    assert shop.post("/api/bills", json=draft).status_code == 409
    path = "/api/bills/" + bill["id"]
    assert shop.patch(path + "/finalize").status_code == 400
    item = dict(product_id=product["id"], quantity=2)
    assert shop.post(path + "/items", json=item).status_code == 201
    assert shop.patch(path + "/finalize").json()["final_amount"] == "10.90"
    assert shop.patch(path + "/finalize").status_code == 409
    assert shop.post(path + "/items", json=item).status_code == 409
    assert shop.post(path + "/payment", json={"method": "cash", "amount": 10.9}).is_success
    assert shop.get(path + "/payments").json()["amount"] == "10.90"
    for code in [201, 400]:
        assert (
            shop.post(
                path + "/credit-notes", json={"amount": 6, "reason": "Return"}
            ).status_code
            == code
        )
    assert len(shop.get(path + "/credit-notes").json()) == 1
    assert shop.get("/api/bills/page").json()["items"][0]["id"] == bill["id"]
    assert shop.get("/api/analytics").json()["topProducts"][0]["quantity"] == 2
    assert shop.get("/api/pos/metrics").json()["todayBills"] == 1
    assert shop.get("/api/profile/organization").json()["organization"]["totalStores"] == 1
    assert shop.get("/api/bills/today").is_success


def test_atomic_checkout(shop, product):
    line = dict(product_id=product["id"], quantity=6)
    assert (
        shop.post(
            "/api/bills", json={"guest_phone": "9000000001", "items": [line, line]}
        ).status_code
        == 400
    )
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 10
    assert shop.get("/api/bills").json() == []
    assert (
        shop.post("/api/bills", json={"guest_phone": "9000000001", "items": [line]}).status_code
        == 201
    )
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 4
    h = shop.post(
        "/api/held-bills", json=dict(hold_name="Table", items=[line], subtotal=32.70)
    ).json()
    path = "/api/held-bills/" + h["id"]
    assert shop.get(path).json() == shop.get("/api/held-bills").json()[0]
    assert shop.delete(path).is_success


def test_staff(shop):
    roles = shop.get("/api/rbac/roles").json()
    email = uuid4().hex + "@example.com"
    invite = dict(
        role_id=next(r["id"] for r in roles if r["name"] == "cashier"),
        email=email,
        full_name="Test Staff",
    )
    link = shop.post("/api/org/invite", json=invite).json()["link"]
    assert len(shop.get("/api/org/invites/pending").json()["invites"]) == 1
    password = secrets.token_hex(10) + "Aa!1"
    with TestClient(app) as staff:
        accept = dict(token=link.split("token=")[1], password=password)
        uid = staff.post("/api/invite/accept", json=accept).json()["user_id"]
        assert staff.post("/api/invite/accept", json=accept).status_code == 400
        assert staff.post(
            "/api/auth/login", json=dict(email=email, password=password)
        ).is_success
        assert (
            staff.post(
                "/api/products", json=dict(name="X", category="Y", mrp=3, buying_cost=2)
            ).status_code
            == 403
        )
        assert staff.get("/api/auth/users").status_code == 403
        assert staff.get("/api/payments/reconciliation").status_code == 403
        assert (
            staff.post(
                f"/api/payments/reconciliation/{uuid4()}", json={"note": "denied"}
            ).status_code
            == 403
        )
        path = f"/api/auth/users/{uid}"
        assert shop.patch(path + "/role", json={"role": "inventory_manager"}).is_success
        assert shop.patch(path + "/deactivate").is_success
        assert staff.get("/api/auth/me").status_code == 401
        assert shop.patch(path + "/activate").is_success


def test_security(client):
    assert client.get("/health/live").is_success and client.get("/health/ready").is_success
    assert (
        client.post(
            "/api/auth/login", headers={"origin": "https://untrusted.example"}
        ).status_code
        == 403
    )
    for _ in range(60):
        assert client.post("/api/auth/login", json={}).status_code == 400
    assert client.post("/api/auth/login", json={}).status_code == 429


def test_rounding():
    assert cents(Decimal("1.005")) == Decimal("1.01")


def test_offline_retry(shop, product):
    data = {
        "guest_phone": "9000000001",
        "local_id": str(uuid4()),
        "items": [{"product_id": product["id"], "quantity": 2}],
    }
    original = shop.post("/api/bills", json=data)
    assert original.status_code == 201
    assert shop.post("/api/bills", json=data).json() == original.json()
    assert shop.post("/api/bills", json=dict(data, tax_percent=10)).status_code == 409
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 8
