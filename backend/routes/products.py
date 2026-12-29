import base64
import io
import json
from uuid import UUID

import qrcode
from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import or_, select

from backend.db import DB, now, row
from backend.models import Customer, InventoryTransaction, Organization, Product
from backend.schemas import (
    CustomerInput,
    Movement,
    ProductEdit,
    ProductInput,
    ProductResponse,
    Stock,
)
from backend.security import INVENTORY, MANAGERS, SALES, Actor
from backend.services.inventory import adjust, check_codes, get_product, protect_stock

router = APIRouter(prefix="/api")


@router.get("/customers/selection")
def selection(db: DB, actor: Actor) -> list:
    actor.require(*SALES)
    return [
        dict(id=c.id, name=c.name)
        for c in db.scalars(select(Customer).where(Customer.org_id == actor.org))
    ]


def visible(product: Product, actor: Actor) -> dict:
    data = row(product)
    if actor.role == "cashier":
        data["buying_cost"] = None
    return data


@router.get("/products", response_model=list[ProductResponse])
def products(db: DB, actor: Actor, q: str = Query("", max_length=256)) -> list:
    query = select(Product).where(Product.org_id == actor.org, Product.is_active)
    if q:
        query = query.where(
            or_(*(c.ilike(f"%{q}%") for c in (Product.name, Product.barcode, Product.qr_code)))
        ).limit(20)
    return [visible(p, actor) for p in db.scalars(query)]


@router.get("/products/search/{code:path}", response_model=ProductResponse)
def search(code: str, db: DB, actor: Actor) -> dict:
    code = code.strip()
    if code.startswith("{"):
        try:
            data = json.loads(code)
            code = data.get("id") or data.get("qr_code") or code
        except ValueError:
            pass
    if not isinstance(code, str) or not 0 < len(code) <= 4096:
        raise HTTPException(400, "Invalid code")
    conditions = [Product.barcode == code, Product.qr_code == code]
    try:
        conditions.append(Product.id == UUID(code))
    except ValueError:
        pass
    p = db.scalar(
        select(Product)
        .where(Product.org_id == actor.org, Product.is_active, or_(*conditions))
        .order_by((Product.barcode == code).desc().nulls_last())
    )
    if not p:
        raise HTTPException(404, "Product not found")
    return visible(p, actor)


@router.get("/products/{id}", response_model=ProductResponse)
def detail(id: UUID, db: DB, actor: Actor) -> dict:
    return visible(get_product(db, actor.org, id), actor)


@router.post("/products", status_code=201, response_model=ProductResponse)
def create(data: ProductInput, db: DB, actor: Actor) -> dict:
    actor.require(*INVENTORY)
    p = Product(
        org_id=actor.org,
        quantity_in_stock=0,
        **data.model_dump(exclude_none=True, exclude={"quantity_in_stock"}),
    )
    check_codes(db, actor.org, p)
    db.add(p)
    db.flush()
    if data.quantity_in_stock:
        adjust(db, p, data.quantity_in_stock, "in", "opening", actor_id=actor.user.id)
    return visible(p, actor)


@router.put("/products/{id}", response_model=ProductResponse)
def edit(id: UUID, data: ProductEdit, db: DB, actor: Actor) -> dict:
    actor.require(*INVENTORY)
    p = get_product(db, actor.org, id, lock=True)
    if "quantity_in_stock" in data.model_fields_set:
        raise HTTPException(409, "Use the stock adjustment endpoint to change quantity")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is None and key in (
            "name",
            "category",
            "mrp",
            "buying_cost",
            "quantity_in_stock",
        ):
            raise HTTPException(400, "Required field cannot be null")
        setattr(p, key, value)
    with db.no_autoflush:
        check_codes(db, actor.org, p)
    p.updated_at = now()
    db.flush()
    return visible(p, actor)


@router.delete("/products/{id}")
@router.patch("/products/{id}/archive")
def archive(id: UUID, db: DB, actor: Actor, request: Request) -> dict:
    actor.require(*INVENTORY)
    p = get_product(db, actor.org, id, lock=True)
    protect_stock(db, p, 0)
    p.is_active = False
    p.updated_at = now()
    if request.method == "DELETE":
        return {"message": "Product deleted successfully"}
    return dict(message="Product archived", product=row(p))


@router.patch("/products/{id}/unarchive")
def restore(id: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*INVENTORY)
    p = get_product(db, actor.org, id, lock=True, archived=True)
    check_codes(db, actor.org, p)
    p.is_active = True
    p.updated_at = now()
    return dict(message="Product restored", product=row(p))


@router.post("/products/{id}/generate-qr")
def generate_qr(id: UUID, db: DB, actor: Actor) -> dict:
    p = get_product(db, actor.org, id, lock=True)
    actor.require(*INVENTORY)
    buffer = io.BytesIO()
    qrcode.make(str(id)).save(buffer)
    p.qr_code = str(id)
    p.qr_code_image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    p.updated_at = now()
    check_codes(db, actor.org, p)
    return dict(success=True, qr_code=p.qr_code, qr_code_image=p.qr_code_image, product=row(p))


@router.post("/products/{id}/generate-barcode")
def barcode(id: UUID, db: DB, actor: Actor) -> dict:
    p = get_product(db, actor.org, id, lock=True)
    actor.require(*INVENTORY)
    p.barcode = p.barcode or str(id)
    p.updated_at = now()
    check_codes(db, actor.org, p)
    return dict(success=True, barcode=p.barcode, product=row(p))


@router.patch("/products/{id}/stock", response_model=ProductResponse)
def stock(id: UUID, data: Stock, db: DB, actor: Actor) -> dict:
    actor.require(*INVENTORY)
    p = get_product(db, actor.org, id, lock=True)
    if data.operation == "set" and data.expected_quantity != (p.quantity_in_stock or 0):
        raise HTTPException(409, "Stock changed. Refresh and confirm the current quantity.")
    delta = {
        "add": data.quantity,
        "subtract": -data.quantity,
        "set": data.quantity - (p.quantity_in_stock or 0),
    }[data.operation]
    adjust(
        db,
        p,
        delta,
        actor_id=actor.user.id,
        notes=f"Stock {data.operation} via barcode scanner",
    )
    return visible(p, actor)


@router.get("/inventory-transactions")
def history(db: DB, actor: Actor, product_id: UUID | None = None) -> list:
    actor.require(*INVENTORY)
    q = select(InventoryTransaction).where(InventoryTransaction.org_id == actor.org)
    if product_id:
        q = q.where(InventoryTransaction.product_id == product_id)
    return [row(t) for t in db.scalars(q.order_by(InventoryTransaction.created_at.desc()))]


@router.post("/inventory-transactions", status_code=201)
def movement(data: Movement, db: DB, actor: Actor) -> dict:
    actor.require(*INVENTORY)
    p = get_product(db, actor.org, data.product_id, lock=True)
    if data.transaction_type != "adjustment" and data.quantity <= 0:
        raise HTTPException(400, "Quantity must be positive")
    delta = -data.quantity if data.transaction_type == "out" else data.quantity
    return row(
        adjust(
            db,
            p,
            delta,
            data.transaction_type,
            data.reference_type or "adjustment",
            data.reference_id,
            data.notes,
            actor_id=actor.user.id,
        )
    )


@router.get("/customers")
def customers(db: DB, actor: Actor) -> list:
    actor.require(*MANAGERS)
    return [row(c) for c in db.scalars(select(Customer).where(Customer.org_id == actor.org))]


@router.post("/customers", status_code=201)
def customer(data: CustomerInput, db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    db.execute(select(Organization.id).where(Organization.id == actor.org).with_for_update())
    for col, value in ((Customer.phone, data.phone), (Customer.email, data.email)):
        if value and db.scalar(
            select(Customer.id).where(Customer.org_id == actor.org, col == value)
        ):
            raise HTTPException(409, "Customer already exists")
    c = Customer(org_id=actor.org, **data.model_dump())
    db.add(c)
    db.flush()
    return row(c)
