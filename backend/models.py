from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """PantryPal's existing PostgreSQL schema."""


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, server_default="inventory_manager")
    full_name: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Product(Base):
    __tablename__ = "products"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    barcode: Mapped[str | None] = mapped_column(Text)
    qr_code: Mapped[str | None] = mapped_column(Text)
    qr_code_image: Mapped[str | None] = mapped_column(Text)
    mrp: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    buying_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    manufacturing_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    quantity_in_stock: Mapped[int | None] = mapped_column(Integer, server_default="0")
    min_stock_level: Mapped[int | None] = mapped_column(Integer, server_default="5")
    unit: Mapped[str | None] = mapped_column(Text, server_default="piece")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Bill(Base):
    created_by: Mapped[int | None] = mapped_column(Integer)
    store_id: Mapped[UUID | None] = mapped_column(Uuid)
    organization_name: Mapped[str | None] = mapped_column(Text)
    store_name: Mapped[str | None] = mapped_column(Text)

    __tablename__ = "bills"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    bill_number: Mapped[str] = mapped_column(Text, unique=True)
    guest_phone: Mapped[str | None] = mapped_column(Text)
    customer_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("customers.id"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    discount_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), server_default="0")
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), server_default="0")
    final_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    payment_method: Mapped[str | None] = mapped_column(Text, server_default="cash")
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime)
    finalized_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class BillItem(Base):
    product_name: Mapped[str | None] = mapped_column(Text)

    __tablename__ = "bill_items"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    bill_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("bills.id", ondelete="CASCADE"))
    product_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="CASCADE")
    )
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    total_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class CreditNote(Base):
    approved_by: Mapped[int | None] = mapped_column(Integer)

    __tablename__ = "credit_notes"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    bill_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("bills.id", ondelete="CASCADE"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class InventoryTransaction(Base):
    actor_id: Mapped[int | None] = mapped_column(Integer)
    delta: Mapped[int | None] = mapped_column(Integer)

    __tablename__ = "inventory_transactions"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    product_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="CASCADE")
    )
    transaction_type: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    reference_type: Mapped[str | None] = mapped_column(Text)
    reference_id: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text)
    gst_number: Mapped[str | None] = mapped_column(Text)
    owner_name: Mapped[str | None] = mapped_column(Text)
    owner_phone: Mapped[str | None] = mapped_column(Text)
    owner_email: Mapped[str | None] = mapped_column(Text)
    msme_number: Mapped[str | None] = mapped_column(Text)
    business_address: Mapped[str | None] = mapped_column(Text)
    business_city: Mapped[str | None] = mapped_column(Text)
    business_state: Mapped[str | None] = mapped_column(Text)
    business_pin: Mapped[str | None] = mapped_column(Text)
    kyc_status: Mapped[str | None] = mapped_column(Text, server_default="pending")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    verified_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    verification_notes: Mapped[str | None] = mapped_column(Text)
    payment_status: Mapped[str | None] = mapped_column(Text, server_default="pending")
    subscription_id: Mapped[str | None] = mapped_column(Text)
    plan_name: Mapped[str | None] = mapped_column(Text, server_default="starter")
    is_developer: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Store(Base):
    __tablename__ = "stores"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str | None] = mapped_column(Text)


role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
    Column(
        "permission_id",
        Integer,
        ForeignKey("permissions.id", ondelete="CASCADE"),
        nullable=False,
    ),
)


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "org_id", "role_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    store_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="CASCADE")
    )
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    org_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="SET NULL")
    )
    refresh_token_hash: Mapped[str] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    org_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(128))
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class UserInvite(Base):
    __tablename__ = "user_invites"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    email: Mapped[str] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id", ondelete="CASCADE"))
    store_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class PosTerminal(Base):
    __tablename__ = "pos_terminals"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    store_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("stores.id", ondelete="CASCADE"))
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    terminal_number: Mapped[str] = mapped_column(Text)
    terminal_name: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class PosShift(Base):
    __tablename__ = "pos_shifts"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    terminal_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("pos_terminals.id", ondelete="CASCADE")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    cashier_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    shift_start: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))
    shift_end: Mapped[datetime | None] = mapped_column(DateTime)
    opening_cash: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), server_default="0")
    closing_cash: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    expected_cash: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    cash_variance: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total_sales: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), server_default="0")
    total_bills: Mapped[int | None] = mapped_column(Integer, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class HeldBill(Base):
    __tablename__ = "held_bills"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    terminal_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("pos_terminals.id"))
    cashier_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    hold_name: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("customers.id"))
    items: Mapped[str] = mapped_column(Text)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), server_default="0")
    tax_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)


class SplitPayment(Base):
    __tablename__ = "split_payments"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    bill_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("bills.id", ondelete="CASCADE"))
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    payment_method: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    transaction_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))


class OfflineQueue(Base):
    __tablename__ = "offline_queue"
    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE")
    )
    local_id: Mapped[str] = mapped_column(Text)
    bill_data: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int | None] = mapped_column(Integer, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("now()"))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime)


Index("bills_org_created_idx", Bill.org_id, Bill.created_at.desc(), Bill.id)
Index("products_org_active_idx", Product.org_id, Product.is_active)
Index("bill_items_org_bill_idx", BillItem.org_id, BillItem.bill_id)
Index("bills_org_finalized_idx", Bill.org_id, Bill.finalized_at)
Index(
    "credit_notes_org_bill_idx",
    CreditNote.org_id,
    CreditNote.bill_id,
    CreditNote.created_at.desc(),
)
Index("products_org_id_idx", Product.org_id)
Index("customers_org_id_idx", Customer.org_id)
Index("bills_org_id_idx", Bill.org_id)
Index("bill_items_org_id_idx", BillItem.org_id)
Index("bill_items_org_idx", BillItem.org_id)
Index("inventory_transactions_org_id_idx", InventoryTransaction.org_id)
Index("idx_pos_terminals_store", PosTerminal.store_id)
Index("idx_pos_terminals_org", PosTerminal.org_id)
Index("idx_pos_shifts_terminal", PosShift.terminal_id)
Index("idx_pos_shifts_cashier", PosShift.cashier_id)
Index("idx_pos_shifts_org", PosShift.org_id)
Index("idx_held_bills_org", HeldBill.org_id)
Index("idx_held_bills_terminal", HeldBill.terminal_id)
Index("idx_held_bills_cashier", HeldBill.cashier_id)
Index("idx_split_payments_bill", SplitPayment.bill_id)
Index("idx_split_payments_org", SplitPayment.org_id)
Index("idx_offline_queue_org", OfflineQueue.org_id)
Index("idx_offline_queue_status", OfflineQueue.status)
Index("idx_offline_queue_local_id", OfflineQueue.local_id)


class Reservation(Base):
    __tablename__ = "checkout_reservations"
    bill_id: Mapped[UUID] = mapped_column(ForeignKey("bills.id"), primary_key=True)
    cashier: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    state: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(16))
    order_id: Mapped[str | None] = mapped_column(Text, unique=True)
    payment_id: Mapped[str | None] = mapped_column(Text, unique=True)
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[int | None] = mapped_column(Integer)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
