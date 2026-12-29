import os
import re
import secrets
from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update

from backend.db import DB, now, row
from backend.models import (
    AuditLog,
    Organization,
    Permission,
    Role,
    Session,
    Store,
    User,
    UserInvite,
    UserRole,
    role_permissions,
)
from backend.routes.subscriptions import limits
from backend.schemas import Name, RoleName
from backend.security import (
    MANAGERS,
    SECURE,
    STAFF_TARGETS,
    Actor,
    digest,
    matches,
    password_hash,
)
from backend.services.providers import required, send_mail, send_sms

router = APIRouter(prefix="/api")


class Staff(BaseModel):
    email: EmailStr
    full_name: Name
    phone: str | None = Field(None, pattern=r"^[+0-9() -]{6,20}$")
    store_id: UUID | Literal[""] | None = None


class CreateStaff(Staff):
    role: RoleName


class Invite(Staff):
    role_id: int = Field(gt=0)
    org_id: UUID | None = None
    expires_in_hours: int = Field(48, ge=1, le=168)


class Accept(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    password: str = Field(min_length=8, max_length=72)
    full_name: Name | None = None


class Change(BaseModel):
    role: RoleName


def targets(actor: Actor) -> list[str]:
    return list(STAFF_TARGETS.get(actor.role, ()))


def check_target(db: DB, actor: Actor, data: Staff, role: Role | None) -> Role:
    if not role or role.name not in targets(actor):
        raise HTTPException(403, "Role not allowed")
    if actor.role == "store_manager" and data.store_id and data.store_id != actor.store:
        raise HTTPException(403, "Store not allowed")
    if data.store_id and not db.scalar(
        select(Store.id).where(Store.id == data.store_id, Store.org_id == actor.org)
    ):
        raise HTTPException(404, "Store not found")
    return role


def capacity(db: DB, org_id: UUID, role: Role, pending: bool = True) -> None:
    org = db.get_one(Organization, org_id, with_for_update=True)
    maximum = limits(org.plan_name)["maxRoleUsers"].get(role.name)
    if maximum is None:
        return
    count = (
        db.scalar(
            select(func.count())
            .select_from(UserRole)
            .where(UserRole.org_id == org_id, UserRole.role_id == role.id)
        )
        or 0
    )
    if pending:
        count += (
            db.scalar(
                select(func.count())
                .select_from(UserInvite)
                .where(
                    UserInvite.org_id == org_id,
                    UserInvite.role_id == role.id,
                    UserInvite.accepted_at.is_(None),
                    UserInvite.expires_at > now(),
                )
            )
            or 0
        )
    if count >= maximum:
        raise HTTPException(403, "Plan role limit reached")


@router.get("/rbac/roles")
def roles(db: DB, actor: Actor) -> list:
    return [row(r) for r in db.scalars(select(Role).where(Role.name.in_(targets(actor))))]


@router.get("/auth/users")
def users(db: DB, actor: Actor) -> list:
    actor.require(*MANAGERS)
    q = (
        select(User, Role.name)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.org_id == actor.org)
    )
    if actor.role == "store_manager":
        q = q.where(Role.name.in_(targets(actor)), UserRole.store_id == actor.store)
    return [dict(row(u), role=name) for u, name in db.execute(q)]


@router.post("/auth/create-user", status_code=201)
def create(data: CreateStaff, db: DB, actor: Actor) -> dict:
    role = check_target(db, actor, data, db.scalar(select(Role).where(Role.name == data.role)))
    if not data.phone or len(data.phone) < 10:
        raise HTTPException(400, "Phone required")
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(409, "Account already exists. Use the invitation flow.")
    invitation = Invite(
        **data.model_dump(exclude={"role"}), role_id=role.id, expires_in_hours=1
    )
    return invite(invitation, db, actor)


def target(db: DB, actor: Actor, id: int) -> tuple[User, UserRole]:
    actor.require(*MANAGERS)
    if id == actor.user.id:
        raise HTTPException(403, "Cannot modify your own membership")
    user = db.get(User, id, with_for_update=True)
    assignments = list(db.scalars(select(UserRole).where(UserRole.user_id == id)))
    if not user or len(assignments) != 1 or assignments[0].org_id != actor.org:
        raise HTTPException(404, "User not found or shared across organizations")
    membership = assignments[0]
    if db.get_one(Role, membership.role_id).name not in targets(actor) or (
        actor.role == "store_manager" and membership.store_id != actor.store
    ):
        raise HTTPException(403, "Cannot manage this membership")
    db.execute(
        update(Session)
        .where(Session.user_id == id, Session.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    user.updated_at = now()
    db.add(
        AuditLog(
            user_id=actor.user.id, org_id=actor.org, action="staff:update", details=str(id)
        )
    )
    return user, assignments[0]


@router.patch("/auth/users/{id}/role")
def change(id: int, data: Change, db: DB, actor: Actor) -> dict:
    user, membership = target(db, actor, id)
    role = db.scalar(select(Role).where(Role.name == data.role))
    if not role or role.name not in targets(actor):
        raise HTTPException(403, "Role not allowed")
    if membership.role_id != role.id:
        capacity(db, actor.org, role)
    membership.role_id = role.id
    user.role = role.name
    return dict(message="User role updated successfully", user=row(user))


@router.patch("/auth/users/{id}/{action}")
def active(id: int, action: Literal["activate", "deactivate"], db: DB, actor: Actor) -> dict:
    user, _ = target(db, actor, id)
    user.is_active = action == "activate"
    return dict(message=f"User {action}d successfully")


@router.post("/org/invite", status_code=201)
def invite(data: Invite, db: DB, actor: Actor) -> dict:
    if data.org_id and data.org_id != actor.org:
        raise HTTPException(403, "Organization mismatch")
    role = check_target(db, actor, data, db.get(Role, data.role_id))
    capacity(db, actor.org, role)
    # One outstanding setup link per address and organization.
    if db.scalar(
        select(UserInvite.id).where(
            UserInvite.org_id == actor.org,
            UserInvite.email == data.email,
            UserInvite.accepted_at.is_(None),
            UserInvite.expires_at > now(),
        )
    ):
        raise HTTPException(409, "An invitation is already pending")
    token = secrets.token_hex(32)
    link = required("APP_BASE_URL").rstrip("/") + "/invite/accept?token=" + token
    entry = UserInvite(
        org_id=actor.org,
        store_id=data.store_id or actor.store,
        email=data.email,
        phone=data.phone,
        full_name=data.full_name,
        role_id=role.id,
        token_hash=digest(token),
        expires_at=now() + timedelta(hours=data.expires_in_hours),
    )
    db.add(entry)
    db.flush()
    if os.getenv("ENABLE_EMAIL_INVITES", "false") == "true":
        send_mail(entry.email, "PantryPal invitation", link)
    if entry.phone and os.getenv("ENABLE_SMS_INVITES") == "true":
        send_sms(entry.phone, "PantryPal invitation " + link)
    return dict(invite=row(entry), link=link, message="Invitation created")


@router.post("/invite/accept")
def accept(data: Accept, db: DB) -> dict:
    if not all(
        re.search(pattern, data.password)
        for pattern in ("[A-Z]", "[a-z]", "[0-9]", "[!@#$%^&*]")
    ):
        raise HTTPException(400, "Password does not meet complexity requirements")
    entry = db.scalar(
        select(UserInvite)
        .where(
            UserInvite.token_hash == digest(data.token),
            UserInvite.expires_at > now(),
            UserInvite.accepted_at.is_(None),
            UserInvite.responded_at.is_(None),
        )
        .with_for_update()
    )
    if not entry:
        raise HTTPException(400, "Invitation invalid or expired")
    role = db.get_one(Role, entry.role_id)
    capacity(db, entry.org_id, role, False)
    user = db.scalar(select(User).where(User.email == entry.email))
    if user:
        if not user.is_active or not matches(data.password, user.password):
            raise HTTPException(403, "Existing account password required")
    else:
        user = User(
            username=entry.email,
            email=entry.email,
            password=password_hash(data.password),
            role=role.name,
            full_name=data.full_name or entry.full_name,
            phone=entry.phone,
        )
        db.add(user)
        db.flush()
    db.add(
        UserRole(user_id=user.id, org_id=entry.org_id, role_id=role.id, store_id=entry.store_id)
    )
    entry.accepted_at = entry.responded_at = now()
    return dict(message="Invite accepted", user_id=user.id, org_id=entry.org_id)


@router.get("/org/invites/{status}")
def invites(
    status: Literal["pending", "accepted", "non-responded"],
    actor: Actor,
    db: DB,
    org_id: UUID | None = None,
) -> dict:
    actor.require(*MANAGERS)
    if org_id and org_id != actor.org:
        raise HTTPException(403, "Organization mismatch")
    q = select(UserInvite, Role.name).join(Role).where(UserInvite.org_id == actor.org)
    if actor.role == "store_manager":
        q = q.where(Role.name.in_(targets(actor)), UserInvite.store_id == actor.store)
    if status == "accepted":
        q = q.where(UserInvite.accepted_at.is_not(None))
    else:
        q = q.where(UserInvite.accepted_at.is_(None), UserInvite.expires_at > now())
        if status == "non-responded":
            q = q.where(UserInvite.responded_at.is_(None))
    return dict(
        invites=[
            dict(row(i), role_name=name)
            for i, name in db.execute(q.order_by(UserInvite.created_at.desc()))
        ]
    )


@router.delete("/org/invites/{id}")
def withdraw(id: UUID, db: DB, actor: Actor) -> dict:
    actor.require(*MANAGERS)
    entry = db.scalar(
        select(UserInvite)
        .where(UserInvite.id == id, UserInvite.org_id == actor.org)
        .with_for_update()
    )
    if not entry or entry.accepted_at:
        raise HTTPException(400, "Invite cannot be withdrawn")
    if actor.role == "store_manager" and (
        entry.store_id != actor.store
        or db.get_one(Role, entry.role_id).name not in targets(actor)
    ):
        raise HTTPException(403, "Cannot withdraw this invitation")
    db.delete(entry)
    return dict(message="Invite withdrawn successfully")


@router.get("/stores")
def stores(db: DB, actor: Actor) -> list:
    return [row(s) for s in db.scalars(select(Store).where(Store.org_id == actor.org))]


if not SECURE:

    @router.get("/debug/context")
    def context(db: DB, actor: Actor) -> dict:
        permissions = db.scalars(
            select(Permission.name)
            .join(role_permissions)
            .join(UserRole, UserRole.role_id == role_permissions.c.role_id)
            .where(UserRole.user_id == actor.user.id, UserRole.org_id == actor.org)
        )
        return dict(
            userId=actor.user.id,
            orgId=actor.org,
            roles=[actor.role],
            permissions=list(permissions),
            stores=[actor.store] if actor.store else [],
        )

    @router.get("/auth/debug-session")
    def session_info(actor: Actor) -> dict:
        return dict(isAuthenticated=True, sessionId=actor.session.id, user=actor.public())
