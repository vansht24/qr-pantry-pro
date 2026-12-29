"""All transitions take the bill lock first, then product locks in UUID order."""

from collections import Counter
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db import now
from backend.models import Bill, Reservation
from backend.services import providers
from backend.services.billing import finalize, price
from backend.services.expiry import check_expiry
from backend.services.inventory import get_product, reserved


def reserve(db: Session, bill: Bill, uid: int) -> None:
    quantities = Counter[UUID]()
    for line in price(db, bill):
        quantities[line.product_id] += line.quantity
    if bill.final_amount <= 0:
        raise HTTPException(400, "Positive payment required")
    for pid in sorted(quantities):
        p = get_product(db, bill.org_id, pid, lock=True)
        check_expiry(p)
        if quantities[pid] > (p.quantity_in_stock or 0) - reserved(db, p):
            raise HTTPException(409, "Insufficient available stock")
    db.add(
        Reservation(
            bill_id=bill.id,
            cashier=uid,
            state="held",
            expires_at=now() + timedelta(minutes=15),
            provider="mock" if providers.mock_payments() else "razorpay",
        )
    )


def checkout(db: Session, bill: Bill) -> Reservation:
    r = db.get(Reservation, bill.id)
    if not r:
        raise HTTPException(409, "No reservation for this bill")
    return r


def start_order(db: Session, b: Bill) -> dict:
    r = checkout(db, b)
    if r.state != "held" or r.expires_at <= now():
        raise HTTPException(409, "Reservation unavailable")
    for line in price(db, b):
        check_expiry(get_product(db, b.org_id, line.product_id, lock=True))
    amount = int(b.final_amount * 100)
    if r.provider == "mock":
        if not providers.mock_payments():
            raise HTTPException(409, "Mock disabled")
        return dict(mock=True)
    if not r.order_id:
        order = providers.razorpay(
            "orders",
            dict(
                amount=amount, currency="INR", receipt=str(b.id), notes=dict(bill_id=str(b.id))
            ),
        )
        if (
            not order.get("id", "").startswith("order_")
            or order.get("amount") != amount
            or order.get("currency") != "INR"
        ):
            raise HTTPException(502, "Invalid provider order")
        r.order_id = order["id"]
    return dict(
        order_id=r.order_id,
        key=providers.required("RAZORPAY_KEY_ID"),
        amount=amount,
        currency="INR",
    )


def capture(db: Session, b: Bill, ref: str, entity: dict | None = None) -> Reservation:
    r = checkout(db, b)
    if r.payment_id:
        if r.payment_id != ref:
            raise HTTPException(409, "Payment already recorded")
        return r
    if r.provider == "mock":
        if (
            not providers.mock_payments()
            or ref != "pay_mock" + b.id.hex
            or r.state != "held"
            or now() >= r.expires_at
        ):
            raise HTTPException(409, "Mock payment unavailable")
    else:
        if not r.order_id:
            raise HTTPException(409, "Create a payment order first")
        result = entity or providers.razorpay("payments/" + ref)
        if (
            result.get("id") != ref
            or result.get("order_id") != r.order_id
            or result.get("status") != "captured"
            or result.get("amount") != b.final_amount * 100
            or result.get("currency") != "INR"
            or (result.get("notes") or {}).get("bill_id", str(b.id)) != str(b.id)
        ):
            raise HTTPException(400, "Payment not verified")
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("payment/" + ref))))
    if db.scalar(select(Reservation.bill_id).where(Reservation.payment_id == ref)):
        raise HTTPException(409, "Payment already applied")
    r.payment_id = ref
    r.state = "reconciliation"
    db.flush()
    try:
        with db.begin_nested():
            finalize(db, b, r.cashier, verified=True)
    except HTTPException as exc:
        if exc.status_code not in (400, 404, 409):
            raise
        # Commit verified capture even if fulfillment rolled back.
        return r
    r.state = "completed"
    return r


def refresh(db: Session, b: Bill) -> Reservation:
    r = checkout(db, b)
    if r.state != "held":
        return r
    expired = now() >= r.expires_at
    if r.provider == "mock" or not r.order_id:
        # No external checkout can start before an order ID has committed.
        if expired:
            r.state = "released"
        return r
    order = providers.razorpay("orders/" + r.order_id)
    payments = providers.razorpay("orders/" + r.order_id + "/payments")
    items = payments.get("items")
    if (
        order.get("id") != r.order_id
        or not isinstance(items, list)
        or payments.get("count") != len(items)
        or any(p.get("order_id") != r.order_id for p in items)
    ):
        raise HTTPException(502, "Inconclusive order status")
    for payment in items:
        if payment.get("status") == "captured":
            return capture(db, b, payment["id"], payment)
    # A failed attempt does not close a retryable order. Keep the hold until expiry.
    if (
        order.get("status") in ("created", "attempted")
        and order.get("amount_paid") == 0
        and order.get("attempts") == len(items)
        and all(p.get("status") == "failed" for p in items)
        and expired
    ):
        r.state = "released"
    return r


def payment_event(db: Session, payment: dict) -> None:
    order = payment.get("order_id")
    if not order:
        return
    b = db.scalar(
        select(Bill)
        .join(Reservation)
        .where(Reservation.order_id == order)
        .with_for_update(of=Bill)
    )
    if not b:
        return
    if payment["status"] == "captured":
        capture(db, b, payment["id"], payment)
    elif payment["status"] == "failed":
        refresh(db, b)


def sweep() -> None:
    from sqlalchemy.exc import SQLAlchemyError

    from backend.db import engine

    with Session(engine) as db:
        ids = list(
            db.scalars(
                select(Reservation.bill_id).where(
                    Reservation.state == "held", Reservation.expires_at <= now()
                )
            )
        )
    for bid in ids:
        try:
            with Session(engine) as db, db.begin():
                b = db.scalar(
                    select(Bill).where(Bill.id == bid).with_for_update(skip_locked=True)
                )
                if b:
                    refresh(db, b)
        except (HTTPException, SQLAlchemyError, KeyError, TypeError, ValueError):
            # Leave the hold intact for a later retry.
            continue
