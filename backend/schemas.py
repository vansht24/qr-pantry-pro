from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Name = Annotated[str, Field(min_length=1, max_length=255)]
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Quantity = Annotated[int, Field(ge=0, le=2147483647)]
RoleName = Literal["admin", "store_manager", "inventory_manager", "cashier"]


class Login(BaseModel):
    username: str | None = Field(None, min_length=3, max_length=320)
    email: EmailStr | None = None
    password: str = Field(min_length=6, max_length=128)


class Signup(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: Name | None = None


class Register(Signup):
    username: str = Field(min_length=3, max_length=50)
    phone: str | None = Field(None, max_length=20)
    password: str = Field(min_length=6, max_length=72)


class Named(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class Vendor(BaseModel):
    model_config = ConfigDict(str_max_length=500)
    gst_number: str | None = Field(
        None, pattern=r"^([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9])?$"
    )
    owner_name: str | None = None
    owner_email: EmailStr | Literal[""] | None = None
    owner_phone: str | None = Field(None, pattern=r"^[+0-9() -]{7,20}$")
    msme_number: str | None = None
    business_address: str | None = None
    business_city: str | None = None
    business_state: str | None = None
    business_pin: str | None = Field(None, pattern=r"^\d{6}$")


class Admin(Register):
    full_name: str = Field(min_length=2, max_length=100)


class OrganizationInput(BaseModel):
    organization: Named
    stores: list[Named] = Field(min_length=1, max_length=10)
    admin: Admin
    vendorDetails: Vendor = Field(default_factory=lambda: Vendor.model_validate({}))
    onboarding_token: str | None = None


class ProductEdit(BaseModel):
    model_config = ConfigDict(str_max_length=4096)
    name: Name | None = None
    category: Name | None = None
    brand: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    qr_code_image: str | None = Field(
        None, max_length=262144, pattern="^data:image/png;base64,[A-Za-z0-9+/=]+$"
    )
    mrp: Money | None = None
    buying_cost: Money | None = None
    manufacturing_date: date | None = None
    expiry_date: date | None = None
    quantity_in_stock: Quantity | None = None
    min_stock_level: Quantity | None = None
    unit: Name | None = None
    description: str | None = None

    @field_validator("manufacturing_date", "expiry_date", "qr_code_image", mode="before")
    @classmethod
    def empty(cls, value: object) -> object:
        return None if value == "" else value


class ProductInput(ProductEdit):
    name: Name
    category: Name
    mrp: Money
    buying_cost: Money


class Stock(BaseModel):
    expected_quantity: Quantity | None = None
    operation: Literal["add", "subtract", "set"]
    quantity: Quantity


class Movement(BaseModel):
    product_id: UUID
    transaction_type: Literal["in", "out", "adjustment"]
    quantity: int = Field(ge=-2147483647, le=2147483647)
    reference_type: Name | None = None
    reference_id: Name | None = None
    notes: str | None = Field(None, max_length=2048)


class CustomerInput(BaseModel):
    name: Name
    email: EmailStr | Literal[""] | None = None
    phone: str | None = Field(None, max_length=30)
    address: str | None = Field(None, max_length=1024)


Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]


class Item(BaseModel):
    product_id: UUID
    quantity: int = Field(gt=0, le=2147483647)
    discount_percent: Percent = Decimal(0)


class QueueOwner(BaseModel):
    orgId: UUID
    userId: int


class Draft(BaseModel):
    queue_owner: QueueOwner | None = None
    local_id: UUID | None = None
    bill_number: Name | None = None
    customer_id: UUID | None = None
    guest_phone: str | None = Field(None, pattern=r"^(?:\+91 ?)?[6-9][0-9]{9}$")

    @field_validator("guest_phone")
    @classmethod
    def normalize_mobile(cls, value: str | None) -> str | None:
        return "+91" + value[-10:] if value else None

    total_amount: Money = Decimal(0)
    final_amount: Money = Decimal(0)
    discount_amount: Money = Decimal(0)
    tax_amount: Money = Decimal(0)
    payment_method: Literal[
        "cash", "card", "upi", "digital", "check", "razorpay", "split", "online", "credit"
    ] = "cash"
    new_customer_name: Name | None = None
    new_customer_phone: str | None = Field(None, max_length=30)
    items: list[Item] | None = Field(None, min_length=1, max_length=500)
    discount_percent: Percent = Decimal(0)
    tax_percent: Percent = Decimal(0)


class Credit(BaseModel):
    amount: Money
    reason: Name


class Payment(BaseModel):
    amount: Money
    method: Literal["cash", "card", "upi", "razorpay"]
    razorpay_payment_id: str | None = Field(None, pattern=r"^pay_[a-zA-Z0-9]+$")


class Hold(BaseModel):
    hold_name: Name
    customer_id: UUID | None = None
    terminal_id: UUID | None = None
    items: list[dict] = Field(min_length=1, max_length=500)
    subtotal: Money
    discount_percent: Percent = Decimal(0)
    tax_percent: Percent = Decimal(0)
    notes: str | None = Field(None, max_length=2048)


class PublicUser(BaseModel):
    id: int
    username: str
    email: str
    role: str
    full_name: str | None
    phone: str | None
    is_active: bool
    created_at: str
    updated_at: str
    orgId: UUID | None = None
    storeId: UUID | None = None
    expiryCutoff: str | None = None


class SessionResponse(BaseModel):
    user: PublicUser
    sessionId: UUID
    access_token: str | None = None
    message: str | None = None


class ProductResponse(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    category: str
    brand: str | None
    barcode: str | None
    qr_code: str | None
    qr_code_image: str | None
    mrp: str
    buying_cost: str | None
    manufacturing_date: date | None
    expiry_date: date | None
    quantity_in_stock: int | None
    min_stock_level: int | None
    unit: str | None
    is_active: bool
    description: str | None
    created_at: str
    updated_at: str
