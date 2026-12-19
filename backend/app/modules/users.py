"""Company user, role and permission management (Company Admin / users.manage)."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, delete

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.limits import enforce_limit
from app.core.permissions import PERMISSIONS
from app.core.security import hash_password, validate_password_strength
from app.models import User, Role, UserRole
from app.modules.platform import create_user_checked

router = APIRouter(tags=["users"])


class UserIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    phone: str | None = Field(default=None, max_length=50)
    password: str | None = Field(default=None, min_length=8, max_length=200)
    is_company_admin: bool = False
    role_ids: list[uuid.UUID] = []


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    is_company_admin: bool = False
    is_active: bool = True
    role_ids: list[uuid.UUID] = []


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] = []


def _user_out(u: User) -> dict:
    return {"id": str(u.id), "full_name": u.full_name, "email": u.email, "username": u.username, "phone": u.phone,
            "is_company_admin": u.is_company_admin, "is_active": u.is_active, "last_login_at": u.last_login_at,
            "created_at": u.created_at, "roles": [{"id": str(r.id), "name": r.name} for r in u.roles]}


def _set_roles(ctx: Ctx, u: User, role_ids):
    roles = ctx.db.scalars(select(Role).where(Role.id.in_(role_ids), Role.tenant_id == ctx.tenant_id)).all() if role_ids else []
    if len(roles) != len(set(role_ids)):
        raise HTTPException(400, "One or more roles are invalid")
    ctx.db.execute(delete(UserRole).where(UserRole.user_id == u.id))
    for r in roles:
        ctx.db.add(UserRole(user_id=u.id, role_id=r.id, tenant_id=ctx.tenant_id))


def _get_user(ctx: Ctx, user_id) -> User:
    u = ctx.db.get(User, user_id)
    if not u or u.deleted_at or u.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "User not found")
    return u


@router.get("/permissions")
def list_permissions(ctx: Ctx = Depends(require("users.view"))):
    return [{"code": c, "module": m, "description": d} for c, (m, d) in PERMISSIONS.items()]


@router.get("/users")
def list_users(ctx: Ctx = Depends(require("users.view"))):
    us = ctx.db.scalars(select(User).where(User.tenant_id == ctx.tenant_id, User.deleted_at.is_(None)).order_by(User.full_name)).all()
    return [_user_out(u) for u in us]


@router.post("/users", status_code=201)
def create_user(body: UserIn, ctx: Ctx = Depends(require("users.manage"))):
    if body.is_company_admin and not (ctx.user.is_company_admin or ctx.p.is_super):
        raise HTTPException(403, "Only company admins can create other admins")
    if not body.password:
        raise HTTPException(400, "Password is required")
    enforce_limit(ctx.db, ctx.tenant_id, "users")
    u = create_user_checked(ctx.db, tenant_id=ctx.tenant_id, full_name=body.full_name, email=body.email,
                            username=body.username, password=body.password, is_company_admin=body.is_company_admin)
    u.phone = body.phone
    _set_roles(ctx, u, body.role_ids)
    audit(ctx.db, ctx, "user.created", "user", u.id, username=u.username)
    ctx.db.commit()
    ctx.db.refresh(u)
    return _user_out(u)


@router.put("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserUpdate, ctx: Ctx = Depends(require("users.manage"))):
    u = _get_user(ctx, user_id)
    if body.is_company_admin != u.is_company_admin and not (ctx.user.is_company_admin or ctx.p.is_super):
        raise HTTPException(403, "Only company admins can change admin status")
    if u.id == ctx.user.id and (not body.is_active or not body.is_company_admin and u.is_company_admin):
        raise HTTPException(400, "You cannot deactivate or demote yourself")
    if body.is_active != u.is_active or body.is_company_admin != u.is_company_admin:
        u.token_version += 1
    u.full_name, u.phone, u.is_company_admin, u.is_active = body.full_name, body.phone, body.is_company_admin, body.is_active
    _set_roles(ctx, u, body.role_ids)
    audit(ctx.db, ctx, "user.updated", "user", u.id)
    ctx.db.commit()
    ctx.db.refresh(u)
    return _user_out(u)


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: uuid.UUID, body: dict, ctx: Ctx = Depends(require("users.manage"))):
    u = _get_user(ctx, user_id)
    pw = str(body.get("new_password", ""))
    try:
        validate_password_strength(pw)
    except ValueError as e:
        raise HTTPException(400, str(e))
    u.password_hash, u.token_version = hash_password(pw), u.token_version + 1
    audit(ctx.db, ctx, "user.password_reset_by_admin", "user", u.id)
    ctx.db.commit()
    return {"message": "Password reset"}


@router.delete("/users/{user_id}")
def delete_user(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage"))):
    u = _get_user(ctx, user_id)
    if u.id == ctx.user.id:
        raise HTTPException(400, "You cannot delete yourself")
    u.deleted_at, u.is_active = datetime.now(timezone.utc), False
    u.token_version += 1
    # free the e-mail/username for reuse while keeping history linked to the user id
    u.email = f"deleted+{u.id}@invalid"
    u.username = f"deleted-{u.id}"
    audit(ctx.db, ctx, "user.deleted", "user", u.id)
    ctx.db.commit()
    return {"message": "User deleted"}


@router.get("/roles")
def list_roles(ctx: Ctx = Depends(require("users.view"))):
    rs = ctx.db.scalars(select(Role).where(Role.tenant_id == ctx.tenant_id).order_by(Role.name)).all()
    return [{"id": str(r.id), "name": r.name, "description": r.description, "is_system": r.is_system,
             "permissions": r.permissions} for r in rs]


def _check_perms(perms):
    bad = [p for p in perms if p not in PERMISSIONS]
    if bad:
        raise HTTPException(400, f"Unknown permissions: {', '.join(bad)}")


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, ctx: Ctx = Depends(require("users.manage"))):
    _check_perms(body.permissions)
    if ctx.db.scalar(select(Role).where(Role.tenant_id == ctx.tenant_id, Role.name == body.name)):
        raise HTTPException(409, "A role with this name already exists")
    r = Role(tenant_id=ctx.tenant_id, name=body.name, description=body.description, permissions=sorted(set(body.permissions)))
    ctx.db.add(r)
    audit(ctx.db, ctx, "role.created", "role", None, name=body.name, permissions=body.permissions)
    ctx.db.commit()
    return {"id": str(r.id)}


@router.put("/roles/{role_id}")
def update_role(role_id: uuid.UUID, body: RoleIn, ctx: Ctx = Depends(require("users.manage"))):
    _check_perms(body.permissions)
    r = ctx.db.get(Role, role_id)
    if not r or r.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Role not found")
    r.name, r.description, r.permissions = body.name, body.description, sorted(set(body.permissions))
    audit(ctx.db, ctx, "role.updated", "role", r.id, permissions=body.permissions)
    ctx.db.commit()
    return {"id": str(r.id)}


@router.delete("/roles/{role_id}")
def delete_role(role_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage"))):
    r = ctx.db.get(Role, role_id)
    if not r or r.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Role not found")
    if ctx.db.scalar(select(UserRole).where(UserRole.role_id == r.id)):
        raise HTTPException(409, "Role is assigned to users. Remove it from users first.")
    ctx.db.delete(r)
    audit(ctx.db, ctx, "role.deleted", "role", role_id, name=r.name)
    ctx.db.commit()
    return {"message": "Role deleted"}
