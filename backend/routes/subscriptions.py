import hmac
import json
import os
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from starlette.concurrency import run_in_threadpool

from backend.db import DB
from backend.models import AuditLog, Organization
from backend.security import SECURE, Actor, sign
from backend.services.providers import mock_payments, razorpay, required
from backend.services.reservations import payment_event

router = APIRouter(prefix="/api")


def limits(plan: str | None) -> dict:
    name = (plan or "").lower()
    tier = (
        "developer"
        if "dev" in name
        else "premium"
        if "premium" in name or "999" in name
        else "starter"
    )
    starter = tier == "starter"
    return dict(
        tier=tier,
        maxStores=1 if starter else None,
        maxRoleUsers=dict(
            adminOrOwner=1 if starter else None,
            store_manager=3 if starter else None,
            inventory_manager=3 if starter else None,
        ),
    )


@router.get("/plans")
def plans() -> dict:
    result = []
    for name, price in [("Starter", 399), ("Premium", 999)]:
        starter = name == "Starter"
        maximum = 3 if starter else "Unlimited"
        item = dict(
            id=name.lower() + "-monthly",
            name=name,
            price=price,
            currency="INR",
            interval="month",
            tagline="Built for MSMEs starting out" if starter else "Scale without limits",
            highlights=["Up to 1 store", "Inventory + billing", "Role-based access"]
            if starter
            else ["Unlimited stores", "All features", "Unlimited users"],
            limits=dict(
                stores=1 if starter else "Unlimited",
                roles=dict(
                    admin_or_owner=1 if starter else "Unlimited",
                    store_manager=maximum,
                    inventory_manager=maximum,
                ),
            ),
            includes=[
                "GST-ready billing & invoices",
                "Inventory, barcode/QR workflow",
                "Email invites for staff",
                "Audit-friendly activity history",
            ]
            if starter
            else [
                "Everything in Starter",
                "Unlimited stores & users",
                "Best for multi-branch MSMEs",
            ],
        )
        if not starter:
            item["badge"] = "Most Popular"
        result.append(item)
    return dict(ok=True, plans=result, **({"mock": True} if mock_payments() else {}))


@router.get("/subscription/status")
def status(db: DB, actor: Actor) -> dict:
    org = db.get_one(Organization, actor.org)
    return dict(
        status=org.payment_status or "pending",
        plan=org.plan_name or "starter",
        subscriptionId=org.subscription_id,
        limits=limits(org.plan_name),
        isDeveloper=org.is_developer,
    )


class Developer(BaseModel):
    enabled: bool
    secretKey: str


@router.post("/subscription/developer-mode")
def developer(data: Developer, db: DB, actor: Actor) -> dict:
    actor.require("admin")
    if SECURE or not hmac.compare_digest(
        required("DEVELOPER_MODE_SECRET").encode(), data.secretKey.encode()
    ):
        raise HTTPException(403, "Forbidden")
    org = db.get_one(Organization, actor.org)
    org.is_developer = data.enabled
    org.payment_status = "active" if data.enabled else "pending"
    return dict(
        success=True,
        isDeveloper=data.enabled,
        message="Developer mode " + ("enabled" if data.enabled else "disabled"),
    )


class Buyer(BaseModel):
    name: str = ""
    email: EmailStr | Literal[""] = ""
    phone: str = ""
    company: str = ""
    gst: str = ""


class Subscription(BaseModel):
    plan: Literal[
        "starter-monthly", "premium-monthly", "professional-monthly", "enterprise-monthly"
    ] = "starter-monthly"
    customerData: Buyer = Field(default_factory=Buyer)
    metadata: dict = Field(default_factory=dict)


def plan_id(plan: str) -> str:
    key = "RAZORPAY_PLAN_ID_" + plan.upper().replace("-", "_")
    if plan == "professional-monthly" and not os.getenv(key):
        key = "RAZORPAY_PLAN_ID_PREMIUM_MONTHLY"
    return required(key)


@router.post("/payments/create-subscription")
def subscribe(data: Subscription) -> dict:
    if mock_payments():
        return dict(
            ok=True,
            provider="mock",
            onboardingToken=sign("onboarding", "sub_mock" + uuid4().hex, plan=data.plan),
        )
    buyer = data.customerData
    result = razorpay(
        "subscriptions",
        dict(
            plan_id=plan_id(data.plan),
            customer_notify=1,
            total_count=12,
            notes=dict(
                customer_name=buyer.name,
                customer_email=buyer.email,
                customer_phone=buyer.phone,
                company_name=buyer.company,
                gst_number=buyer.gst,
            ),
        ),
    )
    return dict(
        ok=True,
        provider="razorpay",
        key_id=required("RAZORPAY_KEY_ID"),
        plan=data.plan,
        subscription_id=result["id"],
        metadata=data.metadata,
    )


class Verification(BaseModel):
    razorpay_payment_id: str = Field(pattern=r"^pay_[a-zA-Z0-9]+$")
    razorpay_subscription_id: str | None = Field(None, pattern=r"^sub_[a-zA-Z0-9]+$")
    razorpay_order_id: str | None = Field(None, pattern=r"^order_[a-zA-Z0-9]+$")
    razorpay_signature: str = Field(pattern="^[a-fA-F0-9]{64}$")
    plan: Literal[
        "starter-monthly", "premium-monthly", "professional-monthly", "enterprise-monthly"
    ] = "starter-monthly"


def verify_signature(key: str, body: bytes, signature: str) -> None:
    expected = hmac.digest(required(key).encode(), body, "sha256").hex()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise HTTPException(400, "Invalid signature")


@router.post("/payments/verify")
def verify(data: Verification) -> dict:
    sub, order, payment = (
        data.razorpay_subscription_id,
        data.razorpay_order_id,
        data.razorpay_payment_id,
    )
    if bool(sub) == bool(order):
        raise HTTPException(400, "One payment reference required")
    verify_signature(
        "RAZORPAY_KEY_SECRET",
        (f"{payment}|{sub}" if sub else f"{order}|{payment}").encode(),
        data.razorpay_signature,
    )
    if sub:
        result = razorpay("subscriptions/" + sub)
        if (
            result.get("id") != sub
            or result.get("plan_id") != plan_id(data.plan)
            or result.get("status")
            not in (
                "active",
                "authenticated",
            )
        ):
            raise HTTPException(400, "Subscription not verified")
    else:
        result = razorpay("payments/" + payment)
        if (
            result.get("id") != payment
            or result.get("order_id") != order
            or result.get("status") != "captured"
            or (result.get("notes") or {}).get("plan") != data.plan
        ):
            raise HTTPException(400, "Order not verified")
    charge = razorpay("payments/" + payment) if sub else result
    expected = next((p["price"] * 100 for p in plans()["plans"] if p["id"] == data.plan), None)
    if expected is None:
        expected = razorpay("plans/" + plan_id(data.plan)).get("item", {}).get("amount")
    if (
        charge.get("id") != payment
        or charge.get("status") != "captured"
        or charge.get("currency") != "INR"
        or not expected
        or charge.get("amount") != expected
    ):
        raise HTTPException(400, "Plan payment not verified")
    return dict(ok=True, onboardingToken=sign("onboarding", str(sub or order), plan=data.plan))


def cursor_id(sub: str) -> UUID:
    return uuid5(NAMESPACE_URL, "razorpay/subscription/" + sub)


def record_event(db: DB, event_id: str, payload: dict) -> None:
    state = {
        "subscription.activated": "active",
        "subscription.resumed": "active",
        "subscription.cancelled": "inactive",
        "subscription.completed": "inactive",
        "subscription.paused": "paused",
        "subscription.halted": "paused",
    }.get(payload["event"])
    timestamp = payload["created_at"]
    if type(timestamp) is not int or timestamp <= 0 or not event_id or len(event_id) > 256:
        raise ValueError
    key = uuid5(NAMESPACE_URL, "razorpay/event/" + event_id)
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(key)))))
    if db.get(AuditLog, key):
        return
    event = AuditLog(
        id=key,
        action="razorpay.received",
        details=json.dumps(
            dict(event_id=event_id, created_at=timestamp, event=payload["event"])
        ),
    )
    db.add(event)
    if payload["event"] in ("payment.captured", "payment.failed"):
        payment_event(db, payload["payload"]["payment"]["entity"])
    if not state:
        return
    sub = payload["payload"]["subscription"]["entity"]["id"]
    if not isinstance(sub, str) or not sub.startswith("sub_"):
        raise ValueError
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(sub))))
    cursor = db.get(AuditLog, cursor_id(sub))
    if cursor:
        last = json.loads(cursor.details or "{}")
        if timestamp < last["timestamp"] or last["state"] == "inactive":
            event.action = "razorpay.stale"
            return
        if timestamp == last["timestamp"] and state != last["state"]:
            # No ordering within one second. Ask for a retry until reconciled.
            raise HTTPException(409, "Conflicting events require reconciliation")
    else:
        cursor = AuditLog(id=cursor_id(sub), action="razorpay.subscription")
        db.add(cursor)
    cursor.details = json.dumps(dict(timestamp=timestamp, state=state, event_id=event_id))
    db.execute(
        update(Organization)
        .where(Organization.subscription_id == sub)
        .values(payment_status=state)
    )


@router.post("/payments/webhook")
async def webhook(request: Request, db: DB) -> dict:
    raw = await request.body()
    verify_signature(
        "RAZORPAY_WEBHOOK_SECRET", raw, request.headers.get("x-razorpay-signature", "")
    )
    try:
        await run_in_threadpool(
            record_event, db, request.headers.get("x-razorpay-event-id", ""), json.loads(raw)
        )
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, "Invalid event") from None
    return {"ok": True}
