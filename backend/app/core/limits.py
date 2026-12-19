from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import Subscription, Product, Camera, User


def enforce_limit(db, tenant_id, kind: str, adding: int = 1) -> None:
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if not sub:
        return
    if sub.status in ("cancelled",):
        raise HTTPException(402, "Your subscription is cancelled. Contact the platform administrator.")
    model, cap = {"products": (Product, sub.max_products), "cameras": (Camera, sub.max_cameras), "users": (User, sub.max_users)}[kind]
    used = db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id, model.deleted_at.is_(None)))
    if used + adding > cap:
        raise HTTPException(402, f"Plan limit reached: your plan allows {cap} {kind}. Ask the platform administrator to raise the limit.")
