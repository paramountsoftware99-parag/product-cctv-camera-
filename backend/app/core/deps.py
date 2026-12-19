"""Request dependencies: DB session bound to the caller's tenant, current user, permission checks."""
import uuid
from dataclasses import dataclass, field
from typing import Iterator

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.session import SessionLocal, set_tenant_context
from app.core.security import decode_access_token
from app.core.permissions import ALL_COMPANY_PERMISSIONS
from app.models import User

COOKIE_NAME = "ss_session"


@dataclass
class Principal:
    user: User
    tenant_id: uuid.UUID | None
    is_super: bool
    permissions: set[str] = field(default_factory=set)
    ip: str | None = None

    def can(self, perm: str) -> bool:
        return self.is_super or perm in self.permissions


def _token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:]
    return request.cookies.get(COOKIE_NAME)


def get_db(request: Request) -> Iterator[Session]:
    """Unauthenticated session: default-deny RLS context (sees no tenant rows)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_principal(request: Request) -> Iterator[tuple[Principal, Session]]:
    token = _token_from_request(request)
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired or invalid. Please sign in again.")
    db = SessionLocal()
    try:
        # Look up the user under super context, then drop to the user's tenant context.
        set_tenant_context(db, None, True)
        user = db.get(User, uuid.UUID(payload["sub"]))
        if not user or user.deleted_at or not user.is_active or user.token_version != payload.get("tv"):
            raise HTTPException(401, "Session is no longer valid. Please sign in again.")
        perms: set[str] = set()
        if user.is_super_admin:
            perms = set(ALL_COMPANY_PERMISSIONS) | {"platform.manage"}
        else:
            from app.models import Tenant
            tenant = db.get(Tenant, user.tenant_id)
            if not tenant or tenant.deleted_at or tenant.status != "active":
                raise HTTPException(403, "Your company account is suspended. Contact the platform administrator.")
            if user.is_company_admin:
                perms = set(ALL_COMPANY_PERMISSIONS)
            else:
                for r in user.roles:
                    perms.update(r.permissions or [])
        db.commit()
        set_tenant_context(db, str(user.tenant_id) if user.tenant_id else None, user.is_super_admin)
        ip = request.client.host if request.client else None
        yield Principal(user=user, tenant_id=user.tenant_id, is_super=user.is_super_admin, permissions=perms, ip=ip), db
    finally:
        db.close()


class Ctx:
    """Convenience bundle passed to route handlers."""
    def __init__(self, principal: Principal, db: Session):
        self.p = principal
        self.db = db
        self.user = principal.user

    @property
    def tenant_id(self) -> uuid.UUID:
        if self.p.tenant_id is None:
            raise HTTPException(400, "This action needs a company context. Super admins should use a company admin account or the platform APIs.")
        return self.p.tenant_id


def require(*perms: str):
    def dep(pd=Depends(get_principal)) -> Ctx:
        principal, db = pd
        for p in perms:
            if not principal.can(p):
                raise HTTPException(403, f"Missing permission: {p}")
        return Ctx(principal, db)
    return dep


def require_super():
    def dep(pd=Depends(get_principal)) -> Ctx:
        principal, db = pd
        if not principal.is_super:
            raise HTTPException(403, "Super admin only")
        return Ctx(principal, db)
    return dep


def authenticated():
    def dep(pd=Depends(get_principal)) -> Ctx:
        return Ctx(*pd)
    return dep
