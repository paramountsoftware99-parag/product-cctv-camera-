"""Stock calculation engine. All stock changes go through post_transaction(), which
locks the product's balance row, writes an immutable ledger entry and updates the balance
in the same database transaction."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Product, StockBalance, StockTransaction, StockRuleSet

DEFAULT_RULES = {
    "confidence_threshold": 0.6,       # >= : identified
    "review_threshold": 0.35,          # between review and confidence threshold: manual review
    "min_detection_seconds": 0.5,      # object must be tracked this long before counting
    "min_frames": 2,                   # ...and seen in at least this many processed frames
    "cooldown_seconds": 5,             # same product on same camera can't be counted again within this window
    "count_mode": "zone_entry",        # zone_entry | line_crossing
    "default_movement": "in",          # for zone_entry: in | out | review
    "quantity_per_detection": 1,
    "allow_negative_stock": False,
    "low_stock_alerts": True,          # email company admins when stock falls to the product's reorder level
    "unknown_min_frames": 3,           # unknown objects saved only if tracked this many frames
    "track_max_age_seconds": 2.0,
    "track_iou_threshold": 0.25,
    "capture_mode": "monitoring",      # monitoring (zones/lines) | scan_station (hold product up to the camera)
    "scan_release_frames": 3,          # scan station: frames without the product before it can be counted again
    "scan_cooldown_seconds": 1.5,      # scan station: minimum gap between two counts of the same product
}


class StockError(ValueError):
    pass


def tenant_rules(db: Session, tenant_id) -> dict:
    rs = db.scalar(select(StockRuleSet).where(StockRuleSet.tenant_id == tenant_id))
    return {**DEFAULT_RULES, **(rs.rules if rs else {})}


def effective_rules(db: Session, tenant_id, camera_rules: dict | None) -> dict:
    return {**tenant_rules(db, tenant_id), **{k: v for k, v in (camera_rules or {}).items() if v is not None}}


def post_transaction(db: Session, *, tenant_id, product: Product, txn_type: str, quantity, source: str,
                     user_id=None, camera_id=None, detection_id=None, reference: str | None = None,
                     remarks: str | None = None, reverses_id=None, allow_negative: bool | None = None) -> StockTransaction:
    """txn_type in|out use a positive quantity; adjustment uses a signed delta.
    Caller commits. Raises StockError on invalid input."""
    q = Decimal(str(quantity))
    if txn_type in ("in", "out"):
        if q <= 0:
            raise StockError("Quantity must be greater than zero")
        delta = q if txn_type == "in" else -q
    elif txn_type == "adjustment":
        if q == 0:
            raise StockError("Adjustment quantity cannot be zero")
        delta = q
    else:
        raise StockError("Invalid transaction type")
    if product.deleted_at is not None:
        raise StockError("Product is deleted")

    # Ensure a balance row exists, then lock it (serialises concurrent updates per product).
    db.execute(text("INSERT INTO stock_balances (tenant_id, product_id, quantity, version) VALUES (:t, :p, 0, 0) "
                    "ON CONFLICT (product_id) DO NOTHING"), {"t": tenant_id, "p": product.id})
    bal = db.execute(select(StockBalance).where(StockBalance.product_id == product.id).with_for_update()).scalar_one()
    db.refresh(bal)
    prev = Decimal(bal.quantity)
    new = prev + delta
    if allow_negative is None:
        allow_negative = bool(tenant_rules(db, tenant_id).get("allow_negative_stock"))
    if new < 0 and not allow_negative and source != "correction":
        raise StockError(f"Insufficient stock for {product.sku}: available {prev.normalize()}, requested {abs(delta).normalize()}")
    txn = StockTransaction(id=uuid.uuid4(), tenant_id=tenant_id, product_id=product.id, sku=product.sku, txn_type=txn_type,
                           source=source, quantity=delta, previous_stock=prev, new_stock=new, camera_id=camera_id,
                           detection_id=detection_id, user_id=user_id, reference=reference, remarks=remarks,
                           reverses_id=reverses_id)
    db.add(txn)
    bal.quantity = new
    bal.version += 1
    db.flush()
    _maybe_low_stock_alert(db, tenant_id, product, prev, new)
    return txn


def _maybe_low_stock_alert(db: Session, tenant_id, product: Product, prev: Decimal, new: Decimal) -> None:
    """Queue one alert when stock crosses down to/below the reorder level (not on every later movement)."""
    level = Decimal(product.reorder_level or 0)
    if level <= 0 or not (prev > level >= new):
        return
    if not tenant_rules(db, tenant_id).get("low_stock_alerts", True):
        return
    from app.services.jobs import enqueue
    enqueue(db, "notify", {"type": "low_stock", "product_id": str(product.id), "sku": product.sku, "name": product.name,
                           "stock": float(new), "reorder_level": float(level), "unit": product.unit},
            tenant_id=tenant_id)
