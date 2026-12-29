from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from backend.db import engine, now
from backend.models import Bill, Customer, Organization


def test_identity_required_and_scoped(shop, product):
    line = dict(product_id=product["id"], quantity=1)
    for fields in [
        {},
        {"new_customer_name": " "},
        {"new_customer_phone": "9000000001"},
        *[
            dict(guest_phone=v)
            for v in [
                None,
                "",
                "1234567890",
                "900000000",
                "90000000011",
                "+449000000001",
                "900000000x",
                "9000000001\n",
            ]
        ],
        dict(guest_phone="9000000001", new_customer_name="Conflict"),
    ]:
        assert shop.post("/api/bills", json=dict(items=[line], **fields)).status_code == 400
    assert shop.post("/api/bills", json=dict(bill_number=uuid4().hex)).status_code == 400
    with Session(engine) as db, db.begin():
        org = Organization(name="Other shop")
        db.add(org)
        db.flush()
        other = Customer(name="Other buyer", org_id=org.id)
        db.add(other)
        db.flush()
        cid = str(other.id)
    data = dict(items=[line], customer_id=cid)
    assert shop.post("/api/bills", json=data).status_code == 404
    assert shop.get("/api/bills").json() == []
    assert shop.get("/api/products").json()[0]["quantity_in_stock"] == 10


def test_bill_only_mobile_and_saved_customer(shop, product):
    saved = shop.post("/api/customers", json=dict(name="Buyer", phone="9000000002")).json()
    line = dict(product_id=product["id"], quantity=1)
    cart = dict(items=[line], customer_id=saved["id"])
    assert shop.post("/api/bills", json=dict(cart, guest_phone="9000000001")).status_code == 400
    with (
        patch("backend.services.providers.send_mail") as mail,
        patch("backend.services.providers.send_sms") as sms,
    ):
        bill = shop.post("/api/bills", json=cart).json()
        assert (
            shop.get("/api/bills/" + bill["id"]).json()["customer"]["phone"] == saved["phone"]
        )
        for phone in ["9000000001", "+919000000001", "+91 9000000001"]:
            data = dict(local_id=str(uuid4()), guest_phone=phone, items=[line])
            created = shop.post("/api/bills", json=data)
            assert created.status_code == 201
            bid = created.json()["id"]
            assert shop.post("/api/bills", json=data).json()["id"] == bid
            changed = dict(data, guest_phone="9000000003")
            assert shop.post("/api/bills", json=changed).status_code == 409
            receipt = shop.get("/api/bills/" + bid).json()
            assert receipt["customer"] is None and receipt["customer_id"] is None
            assert receipt["guest_phone"] == "+919000000001"
        assert (
            sum(b["guest_phone"] == "+919000000001" for b in shop.get("/api/bills").json()) == 3
        )
        assert len(shop.get("/api/customers").json()) == 1
        mail.assert_not_called()
        sms.assert_not_called()


def test_historical_walk_in_still_readable(shop):
    org = UUID(shop.get("/api/auth/me").json()["user"]["orgId"])
    with Session(engine) as db, db.begin():
        old = Bill(
            org_id=org,
            bill_number=uuid4().hex,
            total_amount=0,
            final_amount=0,
            finalized_at=now(),
        )
        db.add(old)
        db.flush()
        bid = str(old.id)
    assert shop.get("/api/bills").json()[0]["id"] == bid
    detail = shop.get("/api/bills/" + bid).json()
    assert detail["customer"] is None and detail["guest_phone"] is None


def test_guest_column_upgrade_preserves_existing_bills():
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    migration = import_module("backend.migrations.versions.0004_guest_phone")
    with engine.connect() as conn:
        # A transaction-local schema keeps this upgrade exercise separate from ORM tables.
        conn.execute(text("CREATE SCHEMA guest_upgrade_test"))
        conn.execute(text("SET LOCAL search_path TO guest_upgrade_test"))
        conn.execute(text("CREATE TABLE bills (bill_number text PRIMARY KEY)"))
        conn.execute(text("INSERT INTO bills VALUES ('historical')"))
        ops = Operations(MigrationContext.configure(conn))
        with patch.object(migration, "op", ops):
            migration.upgrade()
            assert conn.execute(text("SELECT * FROM bills")).one() == ("historical", None)
            conn.execute(text("INSERT INTO bills VALUES ('guest', '+919000000001')"))
            migration.downgrade()
            migration.upgrade()
            assert (
                conn.execute(
                    text("SELECT guest_phone FROM bills WHERE bill_number = 'guest'")
                ).scalar_one()
                == "+919000000001"
            )
        conn.rollback()
