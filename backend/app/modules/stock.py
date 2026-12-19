"""Stock management: balances, manual/QR/barcode entries, adjustments, corrections, reviews."""
import uuid
from datetime import datetime, date, time, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.models import (Product, StockBalance, StockTransaction, Category, BarcodeRecord, PendingReview, Camera, Device,
                        User, ObjectDetection, Subcategory)
from app.modules.catalog import get_product, resolve_code, file_url
from app.services.stock import post_transaction, StockError

router = APIRouter(prefix="/stock", tags=["stock"])


class TxnIn(BaseModel):
    product_id: uuid.UUID
    txn_type: str = Field(pattern="^(in|out|adjustment)$")
    quantity: float
    reference: str | None = Field(default=None, max_length=200)
    remarks: str | None = Field(default=None, max_length=2000)


class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=300)
    txn_type: str = Field(pattern="^(in|out)$")
    quantity: float = Field(default=1, gt=0)
    symbology: str = Field(default="unknown", max_length=30)
    device_id: uuid.UUID | None = None
    reference: str | None = Field(default=None, max_length=200)


class ReverseIn(BaseModel):
    remarks: str = Field(min_length=3, max_length=2000)


class ReviewDecision(BaseModel):
    approve: bool
    product_id: uuid.UUID | None = None
    txn_type: str | None = Field(default=None, pattern="^(in|out)$")
    quantity: float | None = Field(default=None, gt=0)
    remarks: str | None = Field(default=None, max_length=2000)


def txn_out(t: StockTransaction, names: dict | None = None) -> dict:
    n = (names or {}).get(t.product_id, {})
    return {"id": str(t.id), "number": t.number, "product_id": str(t.product_id), "sku": t.sku, "product_name": n.get("name"),
            "txn_type": t.txn_type, "source": t.source, "quantity": float(t.quantity), "previous_stock": float(t.previous_stock),
            "new_stock": float(t.new_stock), "camera_id": str(t.camera_id) if t.camera_id else None,
            "camera": n.get("camera"), "user_id": str(t.user_id) if t.user_id else None, "user": n.get("user"),
            "reference": t.reference, "remarks": t.remarks, "reverses_id": str(t.reverses_id) if t.reverses_id else None,
            "created_at": t.created_at}


def enrich(db, txns) -> list[dict]:
    pids = {t.product_id for t in txns}
    prods = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(pids)))} if pids else {}
    uids = {t.user_id for t in txns if t.user_id}
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    cids = {t.camera_id for t in txns if t.camera_id}
    cams = {c.id: c.device.name for c in db.scalars(select(Camera).where(Camera.id.in_(cids)))} if cids else {}
    out = []
    for t in txns:
        out.append(txn_out(t, {t.product_id: {"name": prods[t.product_id].name if t.product_id in prods else None,
                                              "user": users.get(t.user_id), "camera": cams.get(t.camera_id)}}))
    return out


def _post(ctx: Ctx, product, txn_type, qty, source, reference=None, remarks=None, **kw):
    try:
        return post_transaction(ctx.db, tenant_id=ctx.tenant_id, product=product, txn_type=txn_type, quantity=qty,
                                source=source, user_id=ctx.user.id, reference=reference, remarks=remarks, **kw)
    except StockError as e:
        ctx.db.rollback()
        raise HTTPException(400, str(e))


@router.get("/balances")
def balances(q: str | None = None, category_id: uuid.UUID | None = None, subcategory_id: uuid.UUID | None = None,
             low_only: bool = False, page: int = 1, page_size: int = 50, ctx: Ctx = Depends(require("stock.view"))):
    page_size = max(1, min(page_size, 500))
    qty = func.coalesce(StockBalance.quantity, 0)
    stmt = (select(Product, qty.label("qty")).outerjoin(StockBalance, StockBalance.product_id == Product.id)
            .where(Product.tenant_id == ctx.tenant_id, Product.deleted_at.is_(None)))
    if q:
        stmt = stmt.where(or_(Product.name.ilike(f"%{q}%"), Product.sku.ilike(f"%{q}%")))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if subcategory_id:
        stmt = stmt.where(Product.subcategory_id == subcategory_id)
    if low_only:
        stmt = stmt.where(qty <= Product.reorder_level)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.execute(stmt.order_by(Product.name).offset((max(page, 1) - 1) * page_size).limit(page_size)).unique().all()
    return {"items": [{"product_id": str(p.id), "sku": p.sku, "name": p.name, "category": p.category.name if p.category else None,
                       "subcategory": p.subcategory.name if p.subcategory else None, "quantity": float(q_), "unit": p.unit,
                       "reorder_level": float(p.reorder_level), "low": float(q_) <= float(p.reorder_level),
                       "thumb_url": file_url(next((i.thumb_key for i in p.images if i.id == p.primary_image_id), None))}
                      for p, q_ in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/by-category")
def by_category(ctx: Ctx = Depends(require("stock.view"))):
    rows = ctx.db.execute(select(Category.name, func.count(Product.id), func.coalesce(func.sum(StockBalance.quantity), 0))
                          .select_from(Product).outerjoin(Category, Category.id == Product.category_id)
                          .outerjoin(StockBalance, StockBalance.product_id == Product.id)
                          .where(Product.tenant_id == ctx.tenant_id, Product.deleted_at.is_(None))
                          .group_by(Category.name).order_by(Category.name)).all()
    return [{"category": c or "Uncategorised", "products": n, "quantity": float(q)} for c, n, q in rows]


@router.get("/by-camera")
def by_camera(date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("stock.view"))):
    stmt = (select(Device.name, Device.code, StockTransaction.txn_type, func.sum(func.abs(StockTransaction.quantity)), func.count())
            .join(Camera, Camera.id == StockTransaction.camera_id).join(Device, Device.id == Camera.device_id)
            .where(StockTransaction.tenant_id == ctx.tenant_id))
    if date_from:
        stmt = stmt.where(StockTransaction.created_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        stmt = stmt.where(StockTransaction.created_at < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc))
    rows = ctx.db.execute(stmt.group_by(Device.name, Device.code, StockTransaction.txn_type)).all()
    out: dict = {}
    for name, code, typ, qty, cnt in rows:
        r = out.setdefault(code, {"camera": name, "code": code, "in": 0.0, "out": 0.0, "transactions": 0})
        r[typ if typ in ("in", "out") else "in"] += float(qty)
        r["transactions"] += cnt
    return list(out.values())


@router.get("/transactions")
def transactions(product_id: uuid.UUID | None = None, txn_type: str | None = None, source: str | None = None,
                 camera_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                 q: str | None = None, page: int = 1, page_size: int = 50, ctx: Ctx = Depends(require("stock.view"))):
    page_size = max(1, min(page_size, 500))
    stmt = select(StockTransaction).where(StockTransaction.tenant_id == ctx.tenant_id)
    if product_id:
        stmt = stmt.where(StockTransaction.product_id == product_id)
    if txn_type:
        stmt = stmt.where(StockTransaction.txn_type == txn_type)
    if source:
        stmt = stmt.where(StockTransaction.source == source)
    if camera_id:
        stmt = stmt.where(StockTransaction.camera_id == camera_id)
    if date_from:
        stmt = stmt.where(StockTransaction.created_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        stmt = stmt.where(StockTransaction.created_at < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc))
    if q:
        stmt = stmt.where(or_(StockTransaction.sku.ilike(f"%{q}%"), StockTransaction.reference.ilike(f"%{q}%")))
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.order_by(StockTransaction.created_at.desc(), StockTransaction.number.desc())
                          .offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    return {"items": enrich(ctx.db, rows), "total": total, "page": page, "page_size": page_size}


@router.post("/transactions", status_code=201)
def create_transaction(body: TxnIn, ctx: Ctx = Depends(require("stock.manage"))):
    if body.txn_type == "adjustment" and not ctx.p.can("stock.adjust"):
        raise HTTPException(403, "Missing permission: stock.adjust")
    if body.txn_type == "adjustment" and not (body.remarks and body.remarks.strip()):
        raise HTTPException(400, "Remarks are required for stock adjustments")
    p = get_product(ctx, body.product_id)
    t = _post(ctx, p, body.txn_type, body.quantity, "manual", body.reference, body.remarks)
    audit(ctx.db, ctx, f"stock.{body.txn_type}", "stock_transaction", t.id, sku=p.sku, quantity=body.quantity)
    ctx.db.commit()
    return enrich(ctx.db, [t])[0]


@router.post("/scan", status_code=201)
def scan(body: ScanIn, ctx: Ctx = Depends(require("stock.manage"))):
    """QR / barcode stock entry (USB/Bluetooth HID scanners, camera scanning, mobile)."""
    p = resolve_code(ctx.db, ctx.tenant_id, body.code)
    rec = BarcodeRecord(tenant_id=ctx.tenant_id, code=body.code, symbology=body.symbology, product_id=p.id if p else None,
                        device_id=body.device_id, user_id=ctx.user.id, resolved=bool(p))
    ctx.db.add(rec)
    if not p:
        ctx.db.commit()
        raise HTTPException(404, "No product matches this code")
    source = "qr" if body.code.startswith("SSQR:") else "barcode"
    t = _post(ctx, p, body.txn_type, body.quantity, source, body.reference or f"scan:{body.code[:60]}")
    ctx.db.add(BarcodeRecord(tenant_id=ctx.tenant_id, code=body.code, symbology=body.symbology, product_id=p.id,
                             device_id=body.device_id, user_id=ctx.user.id, resolved=True, stock_transaction_id=t.id))
    audit(ctx.db, ctx, f"stock.scan_{body.txn_type}", "stock_transaction", t.id, sku=p.sku, code_type=source)
    ctx.db.commit()
    return {"transaction": enrich(ctx.db, [t])[0], "product": {"id": str(p.id), "sku": p.sku, "name": p.name}}


@router.get("/lookup")
def lookup(code: str, ctx: Ctx = Depends(require("stock.view"))):
    p = resolve_code(ctx.db, ctx.tenant_id, code)
    if not p:
        raise HTTPException(404, "No product matches this code")
    bal = ctx.db.get(StockBalance, p.id)
    return {"id": str(p.id), "sku": p.sku, "name": p.name, "stock": float(bal.quantity) if bal else 0.0}


@router.post("/transactions/{tid}/reverse", status_code=201)
def reverse(tid: uuid.UUID, body: ReverseIn, ctx: Ctx = Depends(require("stock.adjust"))):
    """Manual correction: posts an opposite transaction; the original stays in the ledger."""
    t = ctx.db.get(StockTransaction, tid)
    if not t or t.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Transaction not found")
    if ctx.db.scalar(select(StockTransaction).where(StockTransaction.reverses_id == t.id)):
        raise HTTPException(409, "This transaction has already been reversed")
    p = ctx.db.get(Product, t.product_id)
    r = _post(ctx, p, "adjustment", -t.quantity, "correction", f"reverse #{t.number}", body.remarks, reverses_id=t.id)
    audit(ctx.db, ctx, "stock.reversed", "stock_transaction", r.id, original=str(t.id), sku=p.sku)
    ctx.db.commit()
    return enrich(ctx.db, [r])[0]


@router.get("/reviews")
def list_reviews(status: str = "open", ctx: Ctx = Depends(require("stock.view"))):
    rows = ctx.db.scalars(select(PendingReview).where(PendingReview.tenant_id == ctx.tenant_id, PendingReview.status == status)
                          .order_by(PendingReview.created_at.desc()).limit(200)).all()
    out = []
    for r in rows:
        det = ctx.db.get(ObjectDetection, r.detection_id) if r.detection_id else None
        p = ctx.db.get(Product, r.product_id) if r.product_id else None
        cam = ctx.db.get(Camera, r.camera_id) if r.camera_id else None
        out.append({"id": str(r.id), "reason": r.reason, "suggested_type": r.suggested_type,
                    "suggested_quantity": float(r.suggested_quantity), "status": r.status, "created_at": r.created_at,
                    "product": {"id": str(p.id), "sku": p.sku, "name": p.name} if p else None,
                    "camera": cam.device.name if cam else None, "confidence": det.confidence if det else None,
                    "image_url": file_url(det.image_key) if det else None})
    return out


@router.post("/reviews/{rid}")
def decide_review(rid: uuid.UUID, body: ReviewDecision, ctx: Ctx = Depends(require("stock.manage"))):
    r = ctx.db.get(PendingReview, rid)
    if not r or r.tenant_id != ctx.tenant_id or r.status != "open":
        raise HTTPException(404, "Open review not found")
    det = ctx.db.get(ObjectDetection, r.detection_id) if r.detection_id else None
    if body.approve:
        pid = body.product_id or r.product_id
        typ = body.txn_type or r.suggested_type
        if not pid or typ not in ("in", "out"):
            raise HTTPException(400, "Choose the product and movement (in/out) to approve")
        p = get_product(ctx, pid)
        t = _post(ctx, p, typ, body.quantity or float(r.suggested_quantity), "camera", f"review:{r.id}",
                  body.remarks or "Approved after manual review", camera_id=r.camera_id, detection_id=r.detection_id)
        r.status, r.stock_transaction_id = "approved", t.id
        if det:
            det.reviewed = det.product_id == p.id  # accuracy feedback
            det.stock_transaction_id = t.id
    else:
        r.status = "rejected"
        if det:
            det.reviewed = False
    r.resolved_by = ctx.user.id
    audit(ctx.db, ctx, "stock.review_" + r.status, "pending_review", r.id)
    ctx.db.commit()
    return {"message": f"Review {r.status}"}
