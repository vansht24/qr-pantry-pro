import json

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from backend.db import DB, now, row
from backend.models import AuditLog, Organization, Role, Store, User, UserRole
from backend.routes.subscriptions import cursor_id, limits
from backend.schemas import Login, OrganizationInput, Register, SessionResponse, Signup
from backend.security import COOKIE, Actor, decode, issue, matches, password_hash

router = APIRouter(prefix="/api")


def save_user(db: DB, data: Signup, role: str) -> User:
    user = User(
        **data.model_dump(exclude={"password"}),
        password=password_hash(data.password),
        role=role,
    )
    if not user.username:
        user.username = user.email
    db.add(user)
    db.flush()
    return user


def assign_owner(db: DB, user: User, org: Organization, store: Store | None = None) -> None:
    role = db.scalar(
        select(Role).where(Role.name.in_(["admin", "store_owner"])).order_by(Role.name.desc())
    )
    if not role:
        raise HTTPException(503, "Owner role is not configured")
    db.add(
        UserRole(
            user_id=user.id,
            org_id=org.id,
            role_id=role.id,
            store_id=store.id if store else None,
        )
    )
    db.add(AuditLog(user_id=user.id, org_id=org.id, action="auth:signup"))


@router.post("/auth/register", status_code=201)
def register(data: Register, db: DB) -> dict:
    return dict(
        message="User registered successfully",
        user=row(save_user(db, data, "inventory_manager")),
    )


@router.post("/auth/register-organization", status_code=201)
def organization(data: OrganizationInput, db: DB) -> dict:
    org = Organization(
        name=data.organization.name,
        **{k: v for k, v in data.vendorDetails.model_dump().items() if v},
    )
    if data.onboarding_token:
        token = decode(data.onboarding_token, "onboarding")
        sub = token["sub"]
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(sub))))
        if db.scalar(select(Organization.id).where(Organization.subscription_id == sub)):
            raise HTTPException(409, "Subscription already registered")
        org.plan_name = token["plan"]
        org.subscription_id = sub
        latest = db.get(AuditLog, cursor_id(sub))
        org.payment_status = json.loads(latest.details or "{}")["state"] if latest else "active"
    maximum = limits(org.plan_name)["maxStores"]
    if maximum is not None and len(data.stores) > maximum:
        raise HTTPException(400, "Plan limit exceeded")
    db.add(org)
    db.flush()
    stores = [Store(org_id=org.id, name=s.name) for s in data.stores]
    db.add_all(stores)
    admin = save_user(db, data.admin, "admin")
    assign_owner(db, admin, org, stores[0])
    return dict(
        message="Organization registered successfully",
        organization=dict(id=org.id, name=org.name),
        stores=[dict(id=s.id, name=s.name) for s in stores],
        admin=dict(id=admin.id, email=admin.email, username=admin.username),
    )


@router.post("/auth/signup")
def signup(data: Signup, db: DB, response: Response) -> dict:
    user = save_user(db, data, "admin")
    org = Organization(name=user.email.split("@")[0] + " Org")
    db.add(org)
    db.flush()
    assign_owner(db, user, org)
    return dict(**issue(db, response, user, org.id), org=row(org), user=row(user))


@router.post("/auth/login", response_model=SessionResponse, response_model_exclude_unset=True)
def login(data: Login, db: DB, response: Response) -> dict:
    if bool(data.username) == bool(data.email):
        raise HTTPException(400, "Supply username or email")
    user = db.scalar(
        select(User).where(
            User.username == data.username if data.username else User.email == data.email
        )
    )
    if not user or not user.is_active or not matches(data.password, user.password):
        raise HTTPException(401, "Invalid username or password")
    membership = db.scalar(
        select(UserRole).where(UserRole.user_id == user.id).order_by(UserRole.id)
    )
    session = issue(db, response, user, membership.org_id if membership else None)
    if data.username:
        session.pop("access_token")
    return dict(message="Login successful", user=row(user), **session)


@router.get("/auth/me", response_model=SessionResponse, response_model_exclude_unset=True)
def me(actor: Actor) -> dict:
    return dict(user=actor.public(), sessionId=actor.session.id)


@router.get("/org/current")
def current(actor: Actor) -> dict:
    return dict(orgId=actor.session.org_id)


@router.post("/auth/refresh")
def refresh(actor: Actor, db: DB, response: Response) -> dict:
    actor.session.revoked_at = now()
    return issue(db, response, actor.user, actor.session.org_id)


@router.post("/auth/logout")
def logout(actor: Actor, response: Response) -> dict:
    actor.session.revoked_at = now()
    response.delete_cookie(COOKIE)
    return dict(message="Logout successful")
