"""Dashboard: every number is computed from database records."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import select, func, cast, Date

from app.core.deps import Ctx, require
from app.models import (Product, Category, StockBalance, StockTransaction, Camera, Device, ObjectDetection, UnknownObject,
                        AIModel, Tenant, PendingReview)
from app.modules.capture import _detections
from app.modules.catalog import file_url
from app.modules.stock import enrich

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(days: int = 14, ctx: Ctx = Depends(require("dashboard.view"))):
    db, t = ctx.db, ctx.tenant_id
    tenant = db.get(Tenant, t)
    try:
        tz = ZoneInfo(tenant.timezone or "UTC")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("UTC")
    now_local = datetime.now(tz)
    today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    cnt = lambda stmt: db.scalar(stmt) or 0  # noqa: E731

    tx_today = select(StockTransaction).where(StockTransaction.tenant_id == t, StockTransaction.created_at >= today_start).subquery()
    cams = db.scalars(select(Camera).where(Camera.tenant_id == t, Camera.deleted_at.is_(None))).all()
    online = [c for c in cams if c.device.status == "online"]
    active = [c for c in cams if c.monitoring and c.device.status == "online"]
    reviewed = db.execute(select(func.count(), func.count().filter(ObjectDetection.reviewed.is_(True)))
                          .where(ObjectDetection.tenant_id == t, ObjectDetection.reviewed.is_not(None))).one()
    model = db.scalar(select(AIModel).where(AIModel.tenant_id == t, AIModel.is_active.is_(True)).order_by(AIModel.created_at.desc()))
    if reviewed[0]:
        accuracy, accuracy_source = round(reviewed[1] / reviewed[0] * 100, 1), f"{reviewed[0]} operator-reviewed detections"
    elif model and (model.metrics or {}).get("loo_accuracy") is not None:
        accuracy, accuracy_source = round(model.metrics["loo_accuracy"] * 100, 1), f"model v{model.version} validation on reference images"
    else:
        accuracy, accuracy_source = None, "Not enough data yet"

    cards = {
        "total_products": cnt(select(func.count()).select_from(Product).where(Product.tenant_id == t, Product.deleted_at.is_(None))),
        "total_categories": cnt(select(func.count()).select_from(Category).where(Category.tenant_id == t, Category.deleted_at.is_(None))),
        "total_stock_quantity": float(cnt(select(func.sum(StockBalance.quantity)).join(Product, Product.id == StockBalance.product_id)
                                          .where(StockBalance.tenant_id == t, Product.deleted_at.is_(None)))),
        "today_stock_in": float(cnt(select(func.sum(tx_today.c.quantity)).where(tx_today.c.txn_type == "in"))),
        "today_stock_out": float(-cnt(select(func.sum(tx_today.c.quantity)).where(tx_today.c.txn_type == "out"))),
        "total_cameras": len(cams),
        "active_cameras": len(active),
        "offline_cameras": len(cams) - len(online),
        "identified_objects": cnt(select(func.count()).select_from(ObjectDetection).where(ObjectDetection.tenant_id == t,
                                                                                          ObjectDetection.status == "identified")),
        "unknown_objects": cnt(select(func.count()).select_from(UnknownObject).where(UnknownObject.tenant_id == t,
                                                                                     UnknownObject.status == "new")),
        "ai_accuracy_pct": accuracy, "ai_accuracy_source": accuracy_source,
        "today_transactions": cnt(select(func.count()).select_from(tx_today)),
        "open_reviews": cnt(select(func.count()).select_from(PendingReview).where(PendingReview.tenant_id == t, PendingReview.status == "open")),
    }

    since = today_start - timedelta(days=days - 1)
    day = cast(func.timezone(tenant.timezone or "UTC", StockTransaction.created_at), Date)
    rows = db.execute(select(day, StockTransaction.txn_type, func.sum(StockTransaction.quantity))
                      .where(StockTransaction.tenant_id == t, StockTransaction.created_at >= since)
                      .group_by(day, StockTransaction.txn_type)).all()
    series = {(since.astimezone(tz).date() + timedelta(days=i)).isoformat(): {"in": 0.0, "out": 0.0, "adjustment": 0.0} for i in range(days)}
    for d, typ, q in rows:
        if d.isoformat() in series:
            series[d.isoformat()][typ] += abs(float(q)) if typ != "adjustment" else float(q)
    ddet = cast(func.timezone(tenant.timezone or "UTC", ObjectDetection.created_at), Date)
    act_rows = db.execute(select(ddet, ObjectDetection.status, func.count()).where(ObjectDetection.tenant_id == t,
                          ObjectDetection.created_at >= since).group_by(ddet, ObjectDetection.status)).all()
    activity = {k: {"identified": 0, "unknown": 0, "review": 0} for k in series}
    for d, st, n in act_rows:
        if d.isoformat() in activity:
            activity[d.isoformat()][st] = n

    top = db.execute(select(Product.sku, Product.name, StockBalance.quantity).join(StockBalance, StockBalance.product_id == Product.id)
                     .where(Product.tenant_id == t, Product.deleted_at.is_(None)).order_by(StockBalance.quantity.desc()).limit(10)).all()
    cam_det = dict(db.execute(select(ObjectDetection.camera_id, func.count()).where(ObjectDetection.tenant_id == t,
                              ObjectDetection.created_at >= since).group_by(ObjectDetection.camera_id)).all())
    recent_tx = db.scalars(select(StockTransaction).where(StockTransaction.tenant_id == t)
                           .order_by(StockTransaction.created_at.desc()).limit(8)).all()
    unknowns = db.scalars(select(UnknownObject).where(UnknownObject.tenant_id == t, UnknownObject.status == "new")
                          .order_by(UnknownObject.created_at.desc()).limit(6)).all()
    return {
        "cards": cards,
        "stock_flow": [{"date": k, **v} for k, v in series.items()],
        "daily_activity": [{"date": k, **v} for k, v in activity.items()],
        "product_stock": [{"sku": s, "name": n, "quantity": float(q)} for s, n, q in top],
        "camera_detections": [{"camera": c.device.name, "code": c.device.code, "detections": cam_det.get(c.id, 0)} for c in cams],
        "recent_transactions": enrich(db, recent_tx),
        "recent_unknown": [{"id": str(u.id), "image_url": file_url(u.image_key), "confidence": u.confidence,
                            "created_at": u.created_at} for u in unknowns],
        "recent_detections": _detections(db, t, None, 8),
        "cameras": [{"id": str(c.id), "name": c.device.name, "code": c.device.code, "type": c.device.device_type,
                     "status": c.device.status, "monitoring": c.monitoring, "location": c.device.location,
                     "last_seen_at": c.device.last_seen_at} for c in cams],
        "timezone": tenant.timezone,
    }
