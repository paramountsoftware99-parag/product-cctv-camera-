import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func, or_

from app.adapters.notifications.base import get_notifier
from app.core.audit import audit
from app.core.config import get_settings
from app.core.deps import COOKIE_NAME, authenticated, Ctx
from app.core.ratelimit import limit, check
from app.core.security import (create_access_token, hash_password, verify_password, new_reset_token, hash_token,
                               validate_password_strength)
from app.db.session import system_session
from app.models import User, PasswordResetToken, Tenant

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=255)  # email or username
    password: str = Field(min_length=1, max_length=200)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class ChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)


def me_payload(ctx: Ctx) -> dict:
    u = ctx.user
    tenant = None
    if u.tenant_id:
        t = ctx.db.get(Tenant, u.tenant_id)
        tenant = {"id": str(t.id), "name": t.name, "slug": t.slug} if t else None
    return {"id": str(u.id), "email": u.email, "username": u.username, "full_name": u.full_name, "phone": u.phone,
            "is_super_admin": u.is_super_admin, "is_company_admin": u.is_company_admin,
            "role": "super_admin" if u.is_super_admin else ("company_admin" if u.is_company_admin else "company_user"),
            "tenant": tenant, "permissions": sorted(ctx.p.permissions),
            "roles": [r.name for r in u.roles]}


@router.post("/login", dependencies=[Depends(limit("login", 10, 60))])
def login(body: LoginIn, response: Response, request: Request):
    check(f"login-user:{body.login.lower()}", 8, 300)
    with system_session() as db:
        u = db.scalar(select(User).where(or_(func.lower(User.email) == body.login.lower(),
                                             func.lower(User.username) == body.login.lower()), User.deleted_at.is_(None)))
        now = datetime.now(timezone.utc)
        if u and u.locked_until and u.locked_until > now:
            raise HTTPException(423, "Account temporarily locked after repeated failed sign-ins. Try again in 15 minutes.")
        if not u or not verify_password(body.password, u.password_hash):
            if u:
                u.failed_logins += 1
                if u.failed_logins >= 5:
                    u.locked_until, u.failed_logins = now + timedelta(minutes=15), 0
                audit(db, None, "auth.login_failed", "user", u.id, tenant_id=u.tenant_id,
                      ip=request.client.host if request.client else None)
                db.commit()
            raise HTTPException(401, "Incorrect email/username or password")
        if not u.is_active:
            raise HTTPException(403, "This account is deactivated")
        if u.tenant_id:
            t = db.get(Tenant, u.tenant_id)
            if not t or t.status != "active" or t.deleted_at:
                raise HTTPException(403, "Your company account is suspended. Contact the platform administrator.")
        u.failed_logins, u.locked_until, u.last_login_at = 0, None, now
        audit(db, None, "auth.login", "user", u.id, tenant_id=u.tenant_id)
        db.commit()
        token = create_access_token(str(u.id), u.token_version)
    s = get_settings()
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=s.cookie_secure, samesite="lax",
                        max_age=s.access_token_minutes * 60, path="/")
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"message": "Signed out"}


@router.get("/me")
def me(ctx: Ctx = Depends(authenticated())):
    return me_payload(ctx)


@router.put("/me")
def update_profile(body: ProfileIn, ctx: Ctx = Depends(authenticated())):
    ctx.user.full_name, ctx.user.phone = body.full_name, body.phone
    audit(ctx.db, ctx, "user.profile_updated", "user", ctx.user.id)
    ctx.db.commit()
    return me_payload(ctx)


@router.post("/change-password")
def change_password(body: ChangeIn, response: Response, ctx: Ctx = Depends(authenticated())):
    if not verify_password(body.current_password, ctx.user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    try:
        validate_password_strength(body.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.user.token_version += 1  # sign out other sessions
    audit(ctx.db, ctx, "auth.password_changed", "user", ctx.user.id)
    ctx.db.commit()
    s = get_settings()
    response.set_cookie(COOKIE_NAME, create_access_token(str(ctx.user.id), ctx.user.token_version), httponly=True,
                        secure=s.cookie_secure, samesite="lax", max_age=s.access_token_minutes * 60, path="/")
    return {"message": "Password changed"}


@router.post("/forgot-password", dependencies=[Depends(limit("forgot", 5, 300))])
def forgot_password(body: ForgotIn):
    with system_session() as db:
        u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower(), User.deleted_at.is_(None),
                                         User.is_active.is_(True)))
        if u:
            raw, hashed = new_reset_token()
            db.add(PasswordResetToken(user_id=u.id, token_hash=hashed,
                                      expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
            audit(db, None, "auth.reset_requested", "user", u.id, tenant_id=u.tenant_id)
            db.commit()
            link = f"{get_settings().frontend_url}/reset-password?token={raw}"
            get_notifier().send_email(u.email, "Reset your StockSense AI password",
                                      f"Hello {u.full_name},\n\nUse this link within 1 hour to reset your password:\n{link}\n\n"
                                      "If you did not request this, ignore this e-mail.")
    # Same answer whether or not the e-mail exists (prevents account enumeration)
    return {"message": "If that e-mail is registered, a reset link has been sent."}


@router.post("/reset-password", dependencies=[Depends(limit("reset", 10, 300))])
def reset_password(body: ResetIn):
    try:
        validate_password_strength(body.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    with system_session() as db:
        t = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(body.token)))
        if not t or t.used_at or t.expires_at < datetime.now(timezone.utc):
            raise HTTPException(400, "This reset link is invalid or has expired")
        u = db.get(User, t.user_id)
        u.password_hash = hash_password(body.new_password)
        u.token_version += 1
        u.failed_logins, u.locked_until = 0, None
        t.used_at = datetime.now(timezone.utc)
        audit(db, None, "auth.password_reset", "user", u.id, tenant_id=u.tenant_id)
        db.commit()
    return {"message": "Password has been reset. You can sign in now."}
