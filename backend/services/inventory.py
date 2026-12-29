from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db import now
from backend.models import BillItem, InventoryTransaction, Organization, Product, Reservation


def get_product(
    db: Session, org: UUID, pid: UUID, *, lock: bool = False, archived: bool = False
) -> Product:
    q = select(Product).where(Product.org_id == org, Product.id == pid)
    if not archived:
        q = q.where(Product.is_active)
    product = db.scalar(
        q.with_for_update(key_share=True).execution_options(populate_existing=True)
        if lock
        else q
    )
    if not product:
        raise HTTPException(404, "Product not found")
    return product


def check_codes(db: Session, org: UUID, product: Product) -> None:
    # Serialize competing code assignments without changing existing indexes.
    db.execute(select(Organization.id).where(Organization.id == org).with_for_update())
    for column, value in (
        (Product.barcode, product.barcode),
        (Product.qr_code, product.qr_code),
    ):
        if value and db.scalar(
            select(Product.id).where(
                Product.org_id == org,
                Product.is_active,
                column == value,
                Product.id != product.id,
            )
        ):
            raise HTTPException(409, "Product code already registered")


def reserved(db: Session, product: Product) -> int:
    # Expiry only triggers a provider check. Uncertain payments still hold stock.
    return int(
        db.scalar(
            select(func.sum(BillItem.quantity))
            .join(Reservation, Reservation.bill_id == BillItem.bill_id)
            .where(
                BillItem.org_id == product.org_id,
                BillItem.product_id == product.id,
                Reservation.state == "held",
            )
        )
        or 0
    )


def protect_stock(db: Session, product: Product, quantity: int) -> None:
    if quantity < reserved(db, product):
        raise HTTPException(409, "Stock reserved for a pending payment")


def adjust(
    db: Session,
    product: Product,
    delta: int,
    kind: str = "adjustment",
    reference: str = "adjustment",
    reference_id: str | None = None,
    notes: str | None = None,
    *,
    actor_id: int,
) -> InventoryTransaction:
    if delta == 0:
        raise HTTPException(400, "Adjustment delta cannot be zero")
    new = (product.quantity_in_stock or 0) + delta
    if not 0 <= new <= 2147483647:
        raise HTTPException(400, "Invalid resulting stock")
    if delta < 0:
        protect_stock(db, product, new)
    product.quantity_in_stock = new
    product.updated_at = now()
    movement = InventoryTransaction(
        org_id=product.org_id,
        product_id=product.id,
        quantity=abs(delta),
        delta=delta,
        actor_id=actor_id,
        transaction_type=kind,
        reference_type=reference,
        reference_id=reference_id,
        notes=notes,
    )
    db.add(movement)
    db.flush()
    return movement
