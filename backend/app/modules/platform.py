"""Super Admin: companies (tenants), company admins, subscriptions, limits, usage, platform reports."""
import re
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func, or_

from app.core.audit import audit
from app.core.deps import Ctx, require_super
from app.core.permissions import DEFAULT_ROLES
from app.core.security import hash_password, validate_password_strength
from app.models import (Tenant, Subscription, User, Role, Product, Camera, StockTransaction, ObjectDetection, AuditLog,
                        StockRuleSet)

router = APIRouter(prefix="/platform", tags=["super-admin"])


class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    timezone: str = "UTC"


class SubscriptionIn(BaseModel):
    plan: str = Field(default="standard", max_length=50)
    status: str = Field(default="active", pattern="^(active|trial|past_due|cancelled)$")
    max_products: int = Field(default=1000, ge=0, le=10_000_000)
    max_cameras: int = Field(default=10, ge=0, le=100_000)
    max_users: int = Field(default=10, ge=0, le=100_000)
    starts_on: date | None = None
    ends_on: date | None = None


class CreateTenantIn(TenantIn):
    subscription: SubscriptionIn = SubscriptionIn()
    admin_full_name: str = Field(min_length=1, max_length=200)
    admin_email: EmailStr
    admin_username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    admin_password: str = Field(min_length=8, max_length=200)


class AdminIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    password: str = Field(min_length=8, max_length=200)


class ResetPwIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "company"


def _tenant_out(db, t: Tenant) -> dict:
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == t.id))
    usage = {
        "products": db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == t.id, Product.deleted_at.is_(None))),
        "cameras": db.scalar(select(func.count()).select_from(Camera).where(Camera.tenant_id == t.id, Camera.deleted_at.is_(None))),
        "users": db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id, User.deleted_at.is_(None))),
        "transactions": db.scalar(select(func.count()).select_from(StockTransaction).where(StockTransaction.tenant_id == t.id)),
        "detections": db.scalar(select(func.count()).select_from(ObjectDetection).where(ObjectDetection.tenant_id == t.id)),
    }
    admins = db.scalars(select(User).where(User.tenant_id == t.id, User.is_company_admin.is_(True), User.deleted_at.is_(None))).all()
    return {"id": str(t.id), "name": t.name, "slug": t.slug, "status": t.status, "contact_email": t.contact_email,
            "contact_phone": t.contact_phone, "address": t.address, "timezone": t.timezone, "created_at": t.created_at,
            "subscription": {k: getattr(sub, k) for k in ("plan", "status", "max_products", "max_cameras", "max_users",
                                                           "starts_on", "ends_on")} if sub else None,
            "usage": usage,
            "admins": [{"id": str(a.id), "full_name": a.full_name, "email": a.email, "username": a.username,
                        "is_active": a.is_active} for a in admins]}


def create_user_checked(db, *, tenant_id, full_name, email, username, password, is_company_admin=False) -> User:
    try:
        validate_password_strength(password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    from app.db.session import system_session
    with system_session() as sdb:  # global uniqueness check across tenants
        clash = sdb.scalar(select(User).where(or_(func.lower(User.email) == email.lower(),
                                                  func.lower(User.username) == username.lower())))
    if clash:
        raise HTTPException(409, "A user with this e-mail or username already exists")
    u = User(tenant_id=tenant_id, full_name=full_name, email=email.lower(), username=username,
             password_hash=hash_password(password), is_company_admin=is_company_admin)
    db.add(u)
    db.flush()
    return u


@router.get("/tenants")
def list_tenants(q: str | None = None, ctx: Ctx = Depends(require_super())):
    stmt = select(Tenant).where(Tenant.deleted_at.is_(None)).order_by(Tenant.created_at.desc())
    if q:
        stmt = stmt.where(Tenant.name.ilike(f"%{q}%"))
    return [_tenant_out(ctx.db, t) for t in ctx.db.scalars(stmt)]


@router.post("/tenants", status_code=201)
def create_tenant(body: CreateTenantIn, ctx: Ctx = Depends(require_super())):
    db = ctx.db
    slug = base = _slug(body.name)
    i = 2
    while db.scalar(select(Tenant).where(Tenant.slug == slug)):
        slug, i = f"{base}-{i}", i + 1
    t = Tenant(name=body.name, slug=slug, contact_email=body.contact_email, contact_phone=body.contact_phone,
               address=body.address, timezone=body.timezone)
    db.add(t)
    db.flush()
    db.add(Subscription(tenant_id=t.id, **body.subscription.model_dump()))
    for name, perms in DEFAULT_ROLES.items():
        db.add(Role(tenant_id=t.id, name=name, permissions=perms, is_system=True, description=f"Default {name} role"))
    db.add(StockRuleSet(tenant_id=t.id, rules={}))
    admin = create_user_checked(db, tenant_id=t.id, full_name=body.admin_full_name, email=body.admin_email,
                                username=body.admin_username, password=body.admin_password, is_company_admin=True)
    audit(db, ctx, "tenant.created", "tenant", t.id, name=t.name, admin=admin.username, tenant_id=t.id)
    db.commit()
    return _tenant_out(db, t)


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: uuid.UUID, ctx: Ctx = Depends(require_super())):
    t = ctx.db.get(Tenant, tenant_id)
    if not t or t.deleted_at:
        raise HTTPException(404, "Company not found")
    return _tenant_out(ctx.db, t)


@router.put("/tenants/{tenant_id}")
def update_tenant(tenant_id: uuid.UUID, body: TenantIn, ctx: Ctx = Depends(require_super())):
    t = ctx.db.get(Tenant, tenant_id)
    if not t or t.deleted_at:
        raise HTTPException(404, "Company not found")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    audit(ctx.db, ctx, "tenant.updated", "tenant", t.id, tenant_id=t.id)
    ctx.db.commit()
    return _tenant_out(ctx.db, t)


@router.post("/tenants/{tenant_id}/status")
def set_tenant_status(tenant_id: uuid.UUID, status: str, ctx: Ctx = Depends(require_super())):
    if status not in ("active", "suspended"):
        raise HTTPException(400, "Status must be active or suspended")
    t = ctx.db.get(Tenant, tenant_id)
    if not t or t.deleted_at:
        raise HTTPException(404, "Company not found")
    t.status = status
    audit(ctx.db, ctx, f"tenant.{status}", "tenant", t.id, tenant_id=t.id)
    ctx.db.commit()
    return _tenant_out(ctx.db, t)


@router.delete("/tenants/{tenant_id}")
def delete_tenant(tenant_id: uuid.UUID, confirm_name: str, ctx: Ctx = Depends(require_super())):
    """Soft delete (data retained; company can no longer sign in). Requires typing the company name."""
    t = ctx.db.get(Tenant, tenant_id)
    if not t or t.deleted_at:
        raise HTTPException(404, "Company not found")
    if confirm_name.strip() != t.name:
        raise HTTPException(400, "Confirmation name does not match the company name")
    t.deleted_at, t.status = datetime.now(timezone.utc), "suspended"
    audit(ctx.db, ctx, "tenant.deleted", "tenant", t.id, tenant_id=t.id)
    ctx.db.commit()
    return {"message": "Company deleted (data retained, access disabled)"}


@router.put("/tenants/{tenant_id}/subscription")
def update_subscription(tenant_id: uuid.UUID, body: SubscriptionIn, ctx: Ctx = Depends(require_super())):
    sub = ctx.db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if not sub:
        sub = Subscription(tenant_id=tenant_id)
        ctx.db.add(sub)
    for k, v in body.model_dump().items():
        setattr(sub, k, v)
    audit(ctx.db, ctx, "subscription.updated", "tenant", tenant_id, tenant_id=tenant_id, **body.model_dump(mode="json"))
    ctx.db.commit()
    return _tenant_out(ctx.db, ctx.db.get(Tenant, tenant_id))


@router.post("/tenants/{tenant_id}/admins", status_code=201)
def create_admin(tenant_id: uuid.UUID, body: AdminIn, ctx: Ctx = Depends(require_super())):
    if not ctx.db.get(Tenant, tenant_id):
        raise HTTPException(404, "Company not found")
    u = create_user_checked(ctx.db, tenant_id=tenant_id, full_name=body.full_name, email=body.email,
                            username=body.username, password=body.password, is_company_admin=True)
    audit(ctx.db, ctx, "user.created", "user", u.id, tenant_id=tenant_id, company_admin=True)
    ctx.db.commit()
    return {"id": str(u.id), "username": u.username}


@router.post("/users/{user_id}/reset-password")
def platform_reset_password(user_id: uuid.UUID, body: ResetPwIn, ctx: Ctx = Depends(require_super())):
    u = ctx.db.get(User, user_id)
    if not u or u.deleted_at:
        raise HTTPException(404, "User not found")
    try:
        validate_password_strength(body.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    u.password_hash, u.token_version = hash_password(body.new_password), u.token_version + 1
    audit(ctx.db, ctx, "user.password_reset_by_admin", "user", u.id, tenant_id=u.tenant_id)
    ctx.db.commit()
    return {"message": "Password reset"}


@router.post("/users/{user_id}/active")
def platform_set_active(user_id: uuid.UUID, active: bool, ctx: Ctx = Depends(require_super())):
    u = ctx.db.get(User, user_id)
    if not u or u.deleted_at:
        raise HTTPException(404, "User not found")
    if u.id == ctx.user.id:
        raise HTTPException(400, "You cannot deactivate yourself")
    u.is_active = active
    u.token_version += 1
    audit(ctx.db, ctx, "user.activated" if active else "user.deactivated", "user", u.id, tenant_id=u.tenant_id)
    ctx.db.commit()
    return {"message": "Updated"}


@router.get("/overview")
def platform_overview(ctx: Ctx = Depends(require_super())):
    db = ctx.db
    return {
        "companies": db.scalar(select(func.count()).select_from(Tenant).where(Tenant.deleted_at.is_(None))),
        "active_companies": db.scalar(select(func.count()).select_from(Tenant).where(Tenant.deleted_at.is_(None), Tenant.status == "active")),
        "users": db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None))),
        "products": db.scalar(select(func.count()).select_from(Product).where(Product.deleted_at.is_(None))),
        "cameras": db.scalar(select(func.count()).select_from(Camera).where(Camera.deleted_at.is_(None))),
        "transactions": db.scalar(select(func.count()).select_from(StockTransaction)),
        "detections": db.scalar(select(func.count()).select_from(ObjectDetection)),
    }


@router.get("/audit-logs")
def platform_audit(page: int = 1, page_size: int = 50, tenant_id: uuid.UUID | None = None, ctx: Ctx = Depends(require_super())):
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if tenant_id:
        stmt = stmt.where(AuditLog.tenant_id == tenant_id)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.offset((page - 1) * page_size).limit(min(page_size, 200))).all()
    return {"items": [{"id": str(a.id), "tenant_id": str(a.tenant_id) if a.tenant_id else None, "user_id": str(a.user_id) if a.user_id else None,
                       "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "details": a.details,
                       "ip": a.ip_address, "created_at": a.created_at} for a in rows], "total": total, "page": page, "page_size": page_size}
