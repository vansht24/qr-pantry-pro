"""Retail reporting. PostgreSQL timestamps are stored as naive UTC."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import Date, and_, func, select, true
from sqlalchemy.orm import Session

from backend.db import now
from backend.models import (
    Bill,
    BillItem,
    Customer,
    InventoryTransaction,
    Product,
    Reservation,
    Store,
)
from backend.services.billing import cents

ZONE = ZoneInfo("Asia/Kolkata")
DAY = timedelta(days=1)


def local_today() -> date:
    return now().replace(tzinfo=UTC).astimezone(ZONE).date()


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, ZONE).astimezone(UTC).replace(tzinfo=None)


def reporting_dates(
    today: date, days: int, period: str | None, start: date | None, end: date | None
) -> tuple[date, date]:
    if period == "custom":
        if (
            not start
            or not end
            or start > end
            or (end - start).days >= 366
            or start.year < 2
            or end.year > 9998
        ):
            raise HTTPException(400, "Select a valid range of up to 366 days")
        return start, end
    if start or end:
        raise HTTPException(400, "Use custom for explicit dates")
    if period == "month":
        return today.replace(day=1), today
    if period == "last_month":
        last = today.replace(day=1) - DAY
        return last.replace(day=1), last
    return today - (days - 1) * DAY, today


def completed(org: UUID):
    # A reservation cannot multiply totals (bill_id is its primary key).
    # Legacy finalized sales without a reservation retain their original meaning.
    invalid = (
        select(Reservation.bill_id)
        .where(Reservation.bill_id == Bill.id, Reservation.state != "completed")
        .exists()
    )
    return and_(Bill.org_id == org, Bill.finalized_at.is_not(None), ~invalid)


def inventory(db: Session, org: UUID, today: date, lower: datetime, upper: datetime) -> dict:
    stock = Product.quantity_in_stock
    expiry = Product.expiry_date
    result = (
        db.execute(
            select(
                func.count().label("products"),
                func.coalesce(func.sum(stock), 0).label("units"),
                func.count().filter(stock == 0).label("out"),
                func.count().filter(stock > 0, stock <= Product.min_stock_level).label("low"),
                func.count()
                .filter(stock > 0, stock > Product.min_stock_level)
                .label("healthy"),
                func.count().filter(expiry < today).label("expired"),
                func.count().filter(expiry.between(today, today + 7 * DAY)).label("soon"),
                func.count().filter(expiry > today + 7 * DAY).label("later"),
                func.count().filter(expiry.is_(None)).label("undated"),
            ).where(Product.org_id == org, Product.is_active)
        )
        .mappings()
        .one()
    )
    movement = InventoryTransaction
    totals = {
        kind: amount
        for kind, amount in db.execute(
            select(movement.transaction_type, func.sum(movement.quantity))
            .where(
                movement.org_id == org,
                movement.reference_type.is_distinct_from("opening"),
                movement.created_at >= lower,
                movement.created_at < upper,
            )
            .group_by(movement.transaction_type)
        )
    }
    return dict(
        result,
        asOf=today,
        unknown=result["products"] - result["out"] - result["low"] - result["healthy"],
        received=totals.get("in", 0),
        issued=totals.get("out", 0),
        adjusted=totals.get("adjustment", 0),
    )


def report(
    db: Session,
    org: UUID,
    first: date,
    last: date,
    today: date,
    *,
    extended: bool = False,
    pos: bool = False,
    store: UUID | None = None,
) -> dict:
    days = (last - first).days + 1
    lower, upper = midnight(first), midnight(last + DAY)
    # Group in store time, but leave the indexed timestamp untouched in WHERE.
    day = func.timezone(ZONE.key, func.timezone("UTC", Bill.finalized_at)).cast(Date)
    valid = completed(org)
    if store is not None:
        valid = and_(valid, Bill.store_id == store)
    window = and_(valid, Bill.finalized_at >= lower, Bill.finalized_at < upper)
    amounts = {
        d: (float(a), n)
        for d, a, n in db.execute(
            select(day, func.sum(Bill.final_amount), func.count()).where(window).group_by(day)
        )
    }
    daily = []
    for i in range(days):
        d = first + i * DAY
        revenue, n = amounts.get(d, (0, 0))
        daily.append(dict(date=d, revenue=revenue, billCount=n))
    if pos:
        window = and_(window, Bill.finalized_at >= midnight(today))
    rows = db.execute(
        select(Bill.payment_method, func.sum(Bill.final_amount), func.count())
        .where(window)
        .group_by(Bill.payment_method)
        .order_by(func.sum(Bill.final_amount).desc(), Bill.payment_method)
    ).all()
    total = sum((a for _, a, _ in rows), Decimal(0))
    count = sum(n for _, _, n in rows)
    average = float(cents(total / count)) if count else 0
    methods = [dict(method=m or "unknown", amount=float(a), count=n) for m, a, n in rows]
    lines = (
        select(
            Product.name,
            Product.category,
            func.sum(BillItem.quantity),
            func.sum(BillItem.total_price),
        )
        .select_from(BillItem)
        .join(Bill)
        .join(Product, Product.id == BillItem.product_id)
        .where(window, BillItem.org_id == org, Product.org_id == org)
    )
    ranking = func.sum(BillItem.quantity if extended else BillItem.total_price)
    top = [
        dict(name=name, category=category, quantity=q, revenue=float(amount))
        for name, category, q, amount in db.execute(
            lines.group_by(Product.id)
            .order_by(ranking.desc(), Product.name, Product.id)
            .limit(5 if pos else 10)
        )
    ]
    if pos:
        return dict(
            todaySales=float(total),
            todayBills=count,
            averageBillValue=average,
            topSellingToday=top,
            paymentMethodBreakdown=methods,
            last7DaysSales=daily,
        )
    categories = [
        dict(name=name, value=float(amount))
        for name, amount in db.execute(
            lines.with_only_columns(Product.category, func.sum(BillItem.total_price))
            .group_by(Product.category)
            .order_by(func.sum(BillItem.total_price).desc(), Product.category)
        )
    ]
    buyers = (
        select(
            Customer.name.label("name"),
            func.sum(Bill.final_amount).label("spent"),
            func.count().label("visits"),
        )
        .join(Bill)
        .where(window, Customer.org_id == org)
        .group_by(Customer.id)
        .subquery()
    )
    unique, repeat = db.execute(
        select(func.count(), func.count().filter(buyers.c.visits >= 2)).select_from(buyers)
    ).one()
    best = [
        dict(name=name, spent=float(a), billCount=n)
        for name, a, n in db.execute(
            select(buyers).order_by(buyers.c.spent.desc(), buyers.c.name).limit(10)
        )
    ]
    customers, new = db.execute(
        select(
            func.count(),
            func.count().filter(Customer.created_at >= lower, Customer.created_at < upper),
        )
        .select_from(Customer)
        .where(Customer.org_id == org)
    ).one()
    stores = list(
        db.scalars(
            select(Store.name)
            .where(Store.org_id == org, Store.id == store if store else true())
            .order_by(Store.name)
        )
    )
    result = dict(
        period=f"Last {days} days",
        totalRevenue=float(total),
        totalBills=count,
        averageBillValue=average,
        uniqueCustomers=unique,
        newCustomers=new,
        repeatCustomers=repeat,
        topProducts=top,
        revenueByCategory=categories,
        dailySales=daily,
        revenueByPaymentMethod=[dict(name=m["method"], value=m["amount"]) for m in methods],
        topCustomers=best,
        totalStores=len(stores),
        storeNames=stores,
    )
    if extended:
        previous = first - days * DAY
        prior = db.scalar(
            select(func.sum(Bill.final_amount)).where(
                valid, Bill.finalized_at >= midnight(previous), Bill.finalized_at < lower
            )
        )
        result.update(
            period=f"{first} – {last}",
            start=first,
            end=last,
            timezone=ZONE.key,
            previousStart=previous,
            previousEnd=first - DAY,
            previousRevenue=float(prior or 0),
            totalCustomers=customers,
            inventory=inventory(db, org, today, lower, upper),
        )
    return result
