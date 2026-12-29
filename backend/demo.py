"""Initialize a private demo, leaving existing sales and modified stock untouched."""

import os
from datetime import date, timedelta

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from backend.bootstrap import bootstrap
from backend.db import engine
from backend.models import Customer, Product, User
from backend.routes.auth import organization
from backend.schemas import OrganizationInput
from backend.services.inventory import adjust

PRODUCTS = [
    ("Basmati Rice", "Rice & Grains", 120, 40, 180),
    ("Fresh Milk", "Dairy", 58, 22, 1),
    ("Plain Curd", "Dairy", 45, 14, 3),
    ("Paneer", "Dairy", 96, 4, 2),
    ("Chana Dal", "Pulses", 95, 36, 120),
    ("Turmeric Powder", "Spices", 65, 23, 240),
    ("Sunflower Oil", "Oil & Ghee", 155, 18, 90),
    ("Masala Chips", "Snacks", 20, 52, 30),
    ("Mango Juice", "Beverages", 35, 28, 12),
    ("Instant Noodles", "Instant Food", 15, 80, 60),
    ("Salted Butter", "Dairy", 60, 9, 6),
    ("Roasted Peanuts", "Snacks", 50, 3, 15),
]


def main() -> None:
    url = engine.url
    if (
        os.getenv("APP_ENV") != "development"
        or os.getenv("PAYMENT_MODE") != "mock"
        or url.database != "pantrypal_dev"
        or not (
            (url.host == "db" and not url.query)
            or (
                url.host is None
                and str(url.query.get("host", "")).startswith("/")
                and set(url.query) <= {"host", "port"}
            )
        )
    ):
        raise RuntimeError("Demo requires isolated local PostgreSQL with mock payments")
    if not inspect(engine).get_table_names():
        bootstrap()
    command.upgrade(Config("alembic.ini"), "head")
    with Session(engine) as db, db.begin():
        if db.scalar(select(User.id).where(User.username == "demo")):
            return
        data = OrganizationInput.model_validate(
            dict(
                organization=dict(name="Fresh Basket Market"),
                stores=[dict(name="Lake Road Store")],
                admin=dict(
                    username="demo",
                    email="retailer@example.com",
                    password=os.environ["DEMO_PASSWORD"],
                    full_name="Demo Retailer",
                ),
            )
        )
        org = organization(data, db)["organization"]["id"]
        uid = db.scalars(select(User.id).where(User.username == "demo")).one()
        for i, (name, category, mrp, stock, days) in enumerate(PRODUCTS, 1):
            product = Product(
                org_id=org,
                name=name,
                category=category,
                mrp=mrp,
                buying_cost=mrp * 3 // 4,
                barcode=f"PP{i:04d}",
                quantity_in_stock=0,
                min_stock_level=5,
                expiry_date=date.today() + timedelta(days=days),
            )
            db.add(product)
            db.flush()
            adjust(db, product, stock, "in", "opening", actor_id=uid)
        for i, name in enumerate(["Asha Rao", "Neel Shah", "Mira Das"], 1):
            db.add(
                Customer(
                    org_id=org,
                    name=name,
                    phone=f"000000000{i}",
                    email=f"customer{i}@example.com",
                )
            )


if __name__ == "__main__":
    main()
