from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.db import DB, row
from backend.models import Bill, Customer, Organization, Product, Store
from backend.security import INVENTORY, MANAGERS, Actor
from backend.services.analytics import (
    completed,
    inventory,
    local_today,
    midnight,
    report,
    reporting_dates,
)
from backend.services.billing import sales_scope

router = APIRouter(prefix="/api")


@router.get("/profile/organization")
def profile(db: DB, actor: Actor) -> dict:
    org = db.get_one(Organization, actor.org)
    stores = [
        dict(id=s.id, name=s.name, createdAt=s.created_at)
        for s in db.scalars(select(Store).where(Store.org_id == actor.org))
    ]
    if actor.role not in MANAGERS:
        stores = [s for s in stores if s["id"] == actor.store]
        return dict(
            organization=dict(
                id=org.id, name=org.name, createdAt=org.created_at, totalStores=len(stores)
            ),
            currentStore=next(iter(stores), None),
            allStores=stores,
            role=actor.role,
        )
    return dict(
        organization=dict(
            id=org.id,
            name=org.name,
            createdAt=org.created_at,
            totalStores=len(stores),
            planName=org.plan_name,
            paymentStatus=org.payment_status,
            kycStatus=org.kyc_status,
            gstNumber=org.gst_number,
            ownerName=org.owner_name,
            ownerEmail=org.owner_email,
            ownerPhone=org.owner_phone,
            businessCity=org.business_city,
            businessState=org.business_state,
        ),
        currentStore=next((s for s in stores if s["id"] == actor.store), None),
        allStores=stores,
        role=actor.role,
    )


@router.get("/dashboard/stats")
def stats(db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    today = local_today()
    products = select(Product).where(Product.org_id == actor.org, Product.is_active)
    low = [
        row(p)
        for p in db.scalars(
            products.where(Product.quantity_in_stock < Product.min_stock_level).order_by(
                Product.quantity_in_stock
            )
        )
    ]
    expiring = [
        row(p)
        for p in db.scalars(
            products.where(
                Product.expiry_date > today, Product.expiry_date <= today + timedelta(days=7)
            ).order_by(Product.expiry_date)
        )
    ]
    count, revenue = db.execute(
        select(
            func.count().filter(Bill.finalized_at >= midnight(today)),
            func.sum(Bill.final_amount),
        ).where(completed(actor.org), sales_scope(actor))
    ).one()
    return dict(
        totalProducts=db.scalar(products.with_only_columns(func.count(Product.id))),
        lowStock=len(low),
        todaySales=count,
        totalRevenue=float(revenue or 0),
        expiringProducts=len(expiring),
        totalCustomers=db.scalar(
            select(func.count(Customer.id)).where(Customer.org_id == actor.org)
        ),
        lowStockProducts=low,
        expiringProductsList=expiring,
    )


@router.get("/analytics")
def analytics(
    db: DB,
    actor: Actor,
    days: int = Query(30, ge=1, le=366),
    period: Literal["rolling", "month", "last_month", "custom"] | None = None,
    start: date | None = None,
    end: date | None = None,
) -> dict:
    actor.require(*MANAGERS)
    today = local_today()
    first, last = reporting_dates(today, days, period, start, end)
    return report(
        db,
        actor.org,
        first,
        last,
        today,
        store=actor.store if actor.role == "store_manager" else None,
        extended=period is not None,
    )


@router.get("/pos/metrics")
def metrics(db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    today = local_today()
    return report(
        db,
        actor.org,
        today - timedelta(days=6),
        today,
        today,
        store=actor.store if actor.role == "store_manager" else None,
        pos=True,
    )


@router.get("/reports/inventory")
def inventory_report(
    db: DB,
    actor: Actor,
    days: int = Query(30, ge=1, le=366),
    period: Literal["rolling", "month", "last_month", "custom"] | None = None,
    start: date | None = None,
    end: date | None = None,
) -> dict:
    actor.require(*INVENTORY)
    today = local_today()
    first, last = reporting_dates(today, days, period, start, end)
    return dict(
        start=first,
        end=last,
        inventory=inventory(
            db, actor.org, today, midnight(first), midnight(last + timedelta(days=1))
        ),
    )
