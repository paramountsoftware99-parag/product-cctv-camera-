"""Notification jobs (run by the worker). Uses whichever notification provider is configured
(console in development, SMTP in production); new channels (SMS, WhatsApp, push) plug in as
NotificationProvider adapters without changing callers."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.notifications.base import get_notifier
from app.core.config import get_settings
from app.models import Tenant, User


def recipients(db: Session, tenant_id) -> list[str]:
    return list(db.scalars(select(User.email).where(User.tenant_id == tenant_id, User.is_company_admin.is_(True),
                                                    User.is_active.is_(True), User.deleted_at.is_(None))).all())


def run_notification(db: Session, tenant_id, payload: dict) -> int:
    if payload.get("type") != "low_stock":
        raise ValueError(f"Unknown notification type {payload.get('type')}")
    tenant = db.get(Tenant, uuid.UUID(str(tenant_id)))
    to = recipients(db, tenant.id)
    if not to:
        return 0
    link = f"{get_settings().frontend_url.rstrip('/')}/products/{payload['product_id']}"
    subject = f"Low stock: {payload['sku']} ({payload['stock']:g} {payload.get('unit', '')} left)"
    body = (f"Hello,\n\nStock of {payload['name']} (SKU {payload['sku']}) at {tenant.name} has fallen to "
            f"{payload['stock']:g} {payload.get('unit', '')}, at or below its reorder level of {payload['reorder_level']:g}.\n\n"
            f"Open the product: {link}\n\nYou can turn these emails off in AI Chatbot Training > Stock Calculation.\n\n"
            f"StockSense AI")
    n = get_notifier()
    for addr in to:
        n.send_email(addr, subject, body)
    return len(to)
