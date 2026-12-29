import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select

from backend.db import DB, now, row
from backend.models import Role, Session, Store, User, UserRole
from backend.services.expiry import CUTOFF

ACCESS = os.environ["JWT_ACCESS_SECRET"]
REFRESH = os.environ["JWT_REFRESH_SECRET"]
if min(len(ACCESS), len(REFRESH)) < 32 or ACCESS == REFRESH:
    raise RuntimeError("Provide distinct signing secrets of at least 32 characters")
ENVIRONMENT = os.environ["APP_ENV"]
if ENVIRONMENT not in {"development", "test", "staging", "production"}:
    raise RuntimeError("Invalid APP_ENV")
SECURE = ENVIRONMENT in ("production", "staging")
COOKIE = os.getenv("REFRESH_COOKIE_NAME", "pp_rt")
if not COOKIE or not all(c.isalnum() or c in "_-" for c in COOKIE):
    raise RuntimeError("Invalid session cookie name")
TTL = 604800


def password_hash(password: str) -> str:
    if len(password.encode()) > 72:
        raise HTTPException(400, "Password exceeds bcrypt byte limit")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


def matches(password: str, stored: str) -> bool:
    if bcrypt.checkpw(password.encode()[:72], stored.encode()):
        return True
    pepper = os.getenv("PASSWORD_PEPPER")
    return bool(pepper and bcrypt.checkpw((password + pepper).encode()[:72], stored.encode()))


def digest(token: str) -> str:
    return hashlib.sha256((token + os.getenv("REFRESH_TOKEN_PEPPER", "")).encode()).hexdigest()


def sign(kind: str, subject: str, **fields: Any) -> str:
    refresh = kind == "refresh"
    return jwt.encode(
        dict(
            sub=subject,
            kind=kind,
            jti=secrets.token_hex(16),
            exp=now().replace(tzinfo=UTC) + timedelta(seconds=TTL if refresh else 900),
            **fields,
        ),
        REFRESH if refresh else ACCESS,
        algorithm="HS256",
    )


def decode(token: str, kind: str) -> dict[str, Any]:
    try:
        data = jwt.decode(
            token,
            REFRESH if kind == "refresh" else ACCESS,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "kind"]},
        )
        if data["kind"] == kind:
            return data
    except jwt.InvalidTokenError:
        pass
    raise HTTPException(401, "Invalid or expired token")


def issue(db: DB, response: Response, user: User, org_id: UUID | None) -> dict[str, str]:
    sid = uuid4()
    token = sign("refresh", str(user.id), sid=str(sid))
    db.add(
        Session(
            id=sid,
            user_id=user.id,
            org_id=org_id,
            refresh_token_hash=digest(token),
            expires_at=now() + timedelta(seconds=TTL),
        )
    )
    response.set_cookie(
        COOKIE, token, max_age=TTL, httponly=True, secure=SECURE, samesite="lax"
    )
    return {"access_token": sign("access", str(user.id), sid=str(sid)), "sessionId": str(sid)}


@dataclass
class Identity:
    user: User
    session: Session
    role: str
    store: UUID | None

    @property
    def org(self) -> UUID:
        if not self.session.org_id:
            raise HTTPException(403, "Organization required")
        return self.session.org_id

    def public(self) -> dict[str, Any]:
        return dict(
            row(self.user),
            expiryCutoff=CUTOFF,
            orgId=self.session.org_id,
            storeId=self.store,
            role=self.role,
        )

    def require(self, *roles: str) -> None:
        if self.role not in roles:
            raise HTTPException(403, "Insufficient permissions")


def authenticate(request: Request, db: DB) -> Identity:
    header = request.headers.get("authorization", "")
    rotate = request.url.path == "/api/auth/refresh"
    bearer = header.startswith("Bearer ") and not rotate
    token = header[7:] if bearer else request.cookies.get(COOKIE, "")
    claims = decode(token, "access" if bearer else "refresh")
    query = select(Session).where(
        Session.id == UUID(claims["sid"]),
        Session.revoked_at.is_(None),
        Session.expires_at > now(),
    )
    session = db.scalar(query.with_for_update() if rotate else query)
    if (
        not session
        or str(session.user_id) != claims["sub"]
        or (
            not bearer and not secrets.compare_digest(session.refresh_token_hash, digest(token))
        )
    ):
        raise HTTPException(401, "Authentication required")
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Authentication required")
    if not session.org_id:
        return Identity(user, session, "inventory_manager", None)
    assignment = db.execute(
        select(Role.name, UserRole.store_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id, UserRole.org_id == session.org_id)
        .order_by(UserRole.id)
    ).first()
    if not assignment:
        raise HTTPException(403, "Membership required")
    role, store = assignment
    store = db.scalar(
        select(Store.id)
        .where(Store.org_id == session.org_id)
        .order_by((Store.id == store).desc(), Store.created_at)
    )
    return Identity(user, session, "admin" if role in ("owner", "store_owner") else role, store)


Actor = Annotated[Identity, Depends(authenticate, scope="function")]
MANAGERS = ("admin", "store_manager")
INVENTORY = (*MANAGERS, "inventory_manager")
SALES = (*MANAGERS, "cashier")
STAFF_TARGETS = {
    "admin": ("store_manager", "inventory_manager", "cashier"),
    "store_manager": ("inventory_manager", "cashier"),
}
