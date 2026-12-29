import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, literal, select, tuple_

from backend.db import DB, now, row
from backend.models import (
    Bill,
    BillItem,
    CreditNote,
    Customer,
    HeldBill,
    OfflineQueue,
    Organization,
    PosTerminal,
    Product,
    Reservation,
    Store,
)
from backend.schemas import Credit, Draft, Hold, Item, Payment
from backend.security import MANAGERS, SALES, Actor
from backend.services.billing import append_item, cents, finalize, find_bill, price, sales_scope
from backend.services.providers import mock_payments
from backend.services.reservations import capture, checkout, refresh, reserve, start_order

router = APIRouter(prefix="/api")


def check_customer(db: DB, org: UUID, cid: UUID | None) -> None:
    if cid and not db.scalar(
        select(Customer.id).where(Customer.org_id == org, Customer.id == cid)
    ):
        raise HTTPException(404, "Customer not found")


@router.get("/bills")
def bills(db: DB, actor: Actor) -> list:
    return [
        row(b)
        for b in db.scalars(
            select(Bill).where(sales_scope(actor)).order_by(Bill.created_at.desc())
        )
    ]


@router.get("/bills/today")
def today(db: DB, actor: Actor) -> list:
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return [
        row(b)
        for b in db.scalars(
            select(Bill)
            .where(
                sales_scope(actor),
                Bill.created_at >= start,
                Bill.created_at < start + timedelta(days=1),
            )
            .order_by(Bill.created_at.desc())
        )
    ]


@router.get("/bills/page")
def page(
    db: DB,
    actor: Actor,
    limit: int = Query(50, ge=1, le=200),
    cursorCreatedAt: datetime | None = None,
    cursorId: UUID | None = None,
) -> dict:
    q = select(Bill).where(sales_scope(actor))
    if cursorCreatedAt and cursorId:
        stamp = (
            cursorCreatedAt.astimezone(UTC).replace(tzinfo=None)
            if cursorCreatedAt.tzinfo
            else cursorCreatedAt
        )
        q = q.where(
            tuple_(Bill.created_at, Bill.id) < tuple_(literal(stamp), literal(cursorId))
        )
    records = list(db.scalars(q.order_by(Bill.created_at.desc(), Bill.id.desc()).limit(limit)))
    return dict(
        items=[row(b) for b in records],
        limit=limit,
        nextCursor=dict(createdAt=records[-1].created_at.isoformat() + "Z", id=records[-1].id)
        if records
        else None,
    )


@router.post("/bills", status_code=201)
def create(data: Draft, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    if data.queue_owner and (
        data.queue_owner.orgId != actor.org or data.queue_owner.userId != actor.user.id
    ):
        raise HTTPException(403, "Offline sale belongs to another account")
    check_customer(db, actor.org, data.customer_id)
    # Retry the same IndexedDB entry safely after a lost HTTP response.
    if data.local_id:
        local_id = str(data.local_id)
        # Keep the fingerprint of pre-migration requests stable on retry.
        excluded = {"queue_owner"}
        if data.guest_phone is None:
            excluded.add("guest_phone")
        fingerprint = hashlib.sha256(
            data.model_dump_json(exclude=excluded).encode()
        ).hexdigest()
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{actor.org}:{local_id}"))))
        saved = db.scalar(
            select(OfflineQueue).where(
                OfflineQueue.org_id == actor.org, OfflineQueue.local_id == local_id
            )
        )
        if saved:
            if saved.bill_data != fingerprint or saved.status != "synced":
                raise HTTPException(409, "Conflicting offline bill")
            return row(find_bill(db, actor, saved.id))
    if data.guest_phone and (
        data.customer_id or data.new_customer_name or data.new_customer_phone
    ):
        raise HTTPException(400, "Choose a guest or a customer, not both")
    if not (data.customer_id or data.guest_phone or (data.new_customer_name or "").strip()):
        raise HTTPException(400, "Select a customer or provide a guest mobile number")
    if data.payment_method == "razorpay" and not data.local_id:
        raise HTTPException(400, "Razorpay checkout requires a stable local_id")
    if data.payment_method == "razorpay" and not data.items:
        raise HTTPException(400, "Complete cart required for Razorpay")
    if not data.bill_number and not data.items:
        raise HTTPException(400, "Bill number required")
    if data.new_customer_name and not data.customer_id:
        customer = Customer(
            org_id=actor.org, name=data.new_customer_name, phone=data.new_customer_phone
        )
        db.add(customer)
        db.flush()
        data.customer_id = customer.id
    bill = Bill(
        created_by=actor.user.id,
        store_id=actor.store,
        organization_name=db.get_one(Organization, actor.org).name,
        store_name=db.scalar(
            select(Store.name).where(Store.id == actor.store, Store.org_id == actor.org)
        ),
        org_id=actor.org,
        bill_number=data.bill_number or f"BILL-{uuid4().hex}",
        **data.model_dump(
            exclude={
                "queue_owner",
                "local_id",
                "new_customer_name",
                "new_customer_phone",
                "bill_number",
                "items",
                "tax_percent",
                "discount_percent",
            }
        ),
    )
    db.add(bill)
    db.flush()
    if data.items:
        subtotal = sum((append_item(db, bill, i).total_price for i in data.items), Decimal(0))
        if (data.discount_amount and data.discount_percent) or (
            data.tax_amount and data.tax_percent
        ):
            raise HTTPException(400, "Specify amounts or percentages, not both")
        bill.discount_amount = data.discount_amount or cents(
            subtotal * data.discount_percent / 100
        )
        bill.tax_amount = data.tax_amount or cents(
            (subtotal - bill.discount_amount) * data.tax_percent / 100
        )
        if bill.payment_method == "razorpay":
            reserve(db, bill, actor.user.id)
        else:
            finalize(db, bill, actor.user.id)
    if data.local_id:
        db.add(
            OfflineQueue(
                id=bill.id,
                org_id=actor.org,
                local_id=local_id,
                bill_data=fingerprint,
                status="synced",
                synced_at=now(),
                attempts=1,
            )
        )
    return row(bill)


@router.get("/bills/{bid}/items")
def items(bid: UUID, db: DB, actor: Actor) -> list:
    find_bill(db, actor, bid)
    return [
        dict(row(i), product_name=i.product_name or name)
        for i, name in db.execute(
            select(BillItem, Product.name)
            .join(Product)
            .where(
                BillItem.bill_id == bid,
                BillItem.org_id == actor.org,
                Product.org_id == actor.org,
            )
        )
    ]


@router.post("/bills/{bid}/items", status_code=201)
def add(bid: UUID, data: Item, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    bill = find_bill(db, actor, bid, True)
    if bill.payment_method == "razorpay":
        raise HTTPException(409, "Submit the complete Razorpay cart")
    return row(append_item(db, bill, data))


@router.patch("/bills/{bid}/finalize")
def finish(bid: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    bill = find_bill(db, actor, bid, True)
    finalize(db, bill, actor.user.id)
    return row(bill)


@router.get("/bills/{bid}/credit-notes")
def credits(bid: UUID, db: DB, actor: Actor) -> list:
    actor.require(*MANAGERS)
    find_bill(db, actor, bid)
    return [
        row(c)
        for c in db.scalars(
            select(CreditNote).where(CreditNote.org_id == actor.org, CreditNote.bill_id == bid)
        )
    ]


@router.post("/bills/{bid}/credit-notes", status_code=201)
def credit(bid: UUID, data: Credit, db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    bill = find_bill(db, actor, bid, True)
    issued = (
        db.scalar(
            select(func.sum(CreditNote.amount)).where(
                CreditNote.org_id == actor.org, CreditNote.bill_id == bid
            )
        )
        or 0
    )
    if not bill.finalized_at or not 0 < data.amount <= bill.final_amount - issued:
        raise HTTPException(400, "Invalid credit for bill")
    note = CreditNote(
        approved_by=actor.user.id, bill_id=bid, org_id=actor.org, **data.model_dump()
    )
    db.add(note)
    db.flush()
    return row(note)


@router.get("/bills/{bid}/payments")
def payments(bid: UUID, db: DB, actor: Actor) -> dict:
    b = find_bill(db, actor, bid)
    reservation = db.get(Reservation, bid)
    return dict(
        expires_at=reservation.expires_at if reservation else None,
        bill_id=b.id,
        bill_number=b.bill_number,
        amount=str(b.final_amount),
        payment_method=b.payment_method,
        finalized_at=b.finalized_at,
        state="finalized"
        if b.finalized_at
        else (
            reservation.state
            if reservation and reservation.state != "held"
            else "pending_payment"
        )
        if b.payment_method == "razorpay"
        else "draft",
    )


@router.post("/bills/{bid}/payment")
def pay(bid: UUID, data: Payment, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    b = find_bill(db, actor, bid, True)
    if b.payment_method != data.method and (
        b.finalized_at or "razorpay" in (data.method, b.payment_method)
    ):
        raise HTTPException(409, "Payment method cannot be changed")
    if not b.finalized_at:
        price(db, b)
    if data.amount <= 0 or data.amount != b.final_amount:
        raise HTTPException(400, "Payment amount mismatch")
    if data.method == "razorpay":
        if mock_payments():
            data.razorpay_payment_id = "pay_mock" + bid.hex
        if not data.razorpay_payment_id:
            raise HTTPException(400, "Payment reference required")
        result = capture(db, b, data.razorpay_payment_id)
        if result.state != "completed":
            return dict(success=False, state=result.state, bill=row(b))
    elif not b.finalized_at:
        b.payment_method = data.method
        finalize(db, b, actor.user.id)
    return dict(
        success=True,
        bill=row(b),
        message=f"Payment of ₹{data.amount} processed via {data.method}",
    )


@router.post("/held-bills", status_code=201)
def hold(data: Hold, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    check_customer(db, actor.org, data.customer_id)
    if data.terminal_id and not db.scalar(
        select(PosTerminal.id).where(
            PosTerminal.id == data.terminal_id, PosTerminal.org_id == actor.org
        )
    ):
        raise HTTPException(404, "Terminal not found")
    h = HeldBill(
        **data.model_dump(exclude={"items"}),
        items=json.dumps(data.items, allow_nan=False),
        org_id=actor.org,
        cashier_id=actor.user.id,
        expires_at=now() + timedelta(days=1),
    )
    db.add(h)
    db.flush()
    return row(h)


def hold_scope(actor: Actor):
    actor.require(*SALES)
    scope = HeldBill.org_id == actor.org
    return scope & (HeldBill.cashier_id == actor.user.id) if actor.role == "cashier" else scope


@router.get("/held-bills")
def held(db: DB, actor: Actor) -> list:
    return [
        row(h)
        for h in db.scalars(
            select(HeldBill)
            .where(hold_scope(actor), HeldBill.expires_at > now())
            .order_by(HeldBill.created_at)
        )
    ]


@router.get("/held-bills/{id}")
def get_hold(id: UUID, db: DB, actor: Actor) -> dict:
    h = db.scalar(select(HeldBill).where(hold_scope(actor), HeldBill.id == id))
    if not h:
        raise HTTPException(404, "Held bill not found")
    return row(h)


@router.delete("/held-bills/{id}")
def delete_hold(id: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    h = db.scalar(
        select(HeldBill).where(hold_scope(actor), HeldBill.id == id).with_for_update()
    )
    if not h:
        raise HTTPException(404, "Held bill not found")
    db.delete(h)
    return dict(message="Held bill deleted", id=id)


@router.post("/bills/send-ebill")
@router.post("/bills/{bid}/email-receipt")
def receipt(actor: Actor) -> None:
    raise HTTPException(501, "Receipt delivery is not configured")


@router.get("/bills/{bid}")
def receipt_detail(bid: UUID, db: DB, actor: Actor) -> dict:
    bill = find_bill(db, actor, bid)
    customer = db.scalar(
        select(Customer).where(Customer.id == bill.customer_id, Customer.org_id == actor.org)
    )
    lines = db.execute(
        select(BillItem, Product.name)
        .join(Product)
        .where(
            BillItem.org_id == actor.org, BillItem.bill_id == bid, Product.org_id == actor.org
        )
    )
    discount = bill.discount_amount or Decimal(0)
    taxable = bill.total_amount - discount
    tax = bill.tax_amount or Decimal(0)
    return dict(
        row(bill),
        items=[
            dict(
                row(i),
                product_name=i.product_name or name,
                unit_price=float(i.total_price / i.quantity),
            )
            for i, name in lines
        ],
        organization_name=bill.organization_name or db.get_one(Organization, actor.org).name,
        store_name=bill.store_name,
        subtotal=float(bill.total_amount),
        customer=(
            dict(id=customer.id, name=customer.name)
            if actor.role == "cashier"
            else row(customer)
        )
        if customer
        else None,
        total_amount=float(bill.final_amount),
        tax_amount=float(tax),
        discount_percent=round(float(discount * 100 / bill.total_amount), 2)
        if bill.total_amount
        else 0,
        tax_percent=round(float(tax * 100 / taxable), 2) if taxable else 0,
    )


@router.post("/bills/{bid}/order")
def order(bid: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    return start_order(db, find_bill(db, actor, bid, True))


@router.post("/bills/{bid}/refresh")
def recover(bid: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*SALES)
    return row(refresh(db, find_bill(db, actor, bid, True)))


@router.get("/payments/reconciliation")
def exceptions(db: DB, actor: Actor) -> list:
    actor.require(*MANAGERS)
    return [
        dict(row(r), bill_number=b.bill_number, amount=str(b.final_amount))
        for r, b in db.execute(
            select(Reservation, Bill)
            .join(Bill)
            .where(sales_scope(actor), Reservation.state.in_(["reconciliation", "held"]))
        )
    ]


class Resolution(BaseModel):
    note: str = Field(min_length=1, max_length=500, pattern=r"\S")


@router.post("/payments/reconciliation/{bid}")
def resolve(bid: UUID, data: Resolution, db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    r = checkout(db, find_bill(db, actor, bid, True))
    if r.state == "resolved" and r.resolution == data.note:
        return row(r)
    if r.state != "reconciliation":
        raise HTTPException(409, "No unresolved capture")
    r.state = "resolved"
    r.resolution = data.note
    r.resolved_at = now()
    r.resolved_by = actor.user.id
    return row(r)
