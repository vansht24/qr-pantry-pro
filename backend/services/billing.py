from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Bill, BillItem
from backend.schemas import Item
from backend.security import SALES, Identity
from backend.services import expiry
from backend.services.expiry import check_expiry
from backend.services.inventory import adjust, get_product


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def sales_scope(actor: Identity):
    actor.require(*SALES)
    scope = Bill.org_id == actor.org
    if actor.role == "cashier":
        return scope & (Bill.created_by == actor.user.id)
    if actor.role == "store_manager":
        return scope & (Bill.store_id == actor.store)
    return scope


def find_bill(db: Session, actor: Identity, bid: UUID, lock: bool = False) -> Bill:
    q = select(Bill).where(sales_scope(actor), Bill.id == bid)
    bill = db.scalar(q.with_for_update() if lock else q)
    if not bill:
        raise HTTPException(404, "Bill not found")
    return bill


def append_item(db: Session, bill: Bill, item: Item) -> BillItem:
    if bill.finalized_at:
        raise HTTPException(409, "Bill already finalized")
    product = get_product(db, bill.org_id, item.product_id)
    check_expiry(product)
    if item.quantity > (product.quantity_in_stock or 0):
        raise HTTPException(400, "Insufficient stock")
    line = BillItem(
        org_id=bill.org_id,
        bill_id=bill.id,
        product_id=product.id,
        quantity=item.quantity,
        product_name=product.name,
        unit_price=product.mrp,
        total_price=cents(product.mrp * item.quantity * (100 - item.discount_percent) / 100),
    )
    db.add(line)
    db.flush()
    return line


def price(db: Session, bill: Bill) -> list[BillItem]:
    if bill.finalized_at:
        raise HTTPException(409, "Bill already finalized")
    # Lock products in a stable order for simultaneous checkouts.
    lines = list(
        db.scalars(
            select(BillItem)
            .where(BillItem.org_id == bill.org_id, BillItem.bill_id == bill.id)
            .order_by(BillItem.product_id)
        )
    )
    if not lines:
        raise HTTPException(400, "Cannot finalize empty bill")
    bill.total_amount = sum((line.total_price for line in lines), Decimal(0))
    bill.final_amount = bill.total_amount - (bill.discount_amount or 0) + (bill.tax_amount or 0)
    if bill.final_amount < 0:
        raise HTTPException(400, "Invalid total")
    return lines


def finalize(db: Session, bill: Bill, user_id: int, *, verified: bool = False) -> None:
    if bill.payment_method == "razorpay" and not verified:
        raise HTTPException(409, "Payment verification required")
    lines = price(db, bill)
    products = {
        line.product_id: get_product(db, bill.org_id, line.product_id, lock=True)
        for line in lines
    }
    for line in lines:
        product = products[line.product_id]
        check_expiry(product)
        adjust(db, product, -line.quantity, "out", "sale", str(bill.id), actor_id=user_id)
    bill.finalized_at = expiry.now()
    for product in products.values():
        check_expiry(product, bill.finalized_at)
    bill.finalized_by = str(user_id)
    db.flush()
