"""AI Chatbot Training: product/object training jobs, model versions, stock calculation rules,
unknown-object review, and a test-identify endpoint."""
import uuid
from datetime import datetime, timezone

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select, func

from app.adapters.storage.factory import get_storage
from app.ai.registry import active_ai_config, AI_PROVIDERS, model_cache
from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.images import process_image, ImageValidationError
from app.models import (ProductTrainingJob, AIModel, Product, ProductImage, StockRuleSet, UnknownObject, Camera,
                        ObjectDetection)
from app.modules.catalog import file_url, get_product, product_out, ProductIn, create_product
from app.services.stock import DEFAULT_RULES, tenant_rules
from app.services.training import request_training

router = APIRouter(prefix="/ai", tags=["ai-training"])

RULE_TYPES = {"confidence_threshold": float, "review_threshold": float, "min_detection_seconds": float, "min_frames": int,
              "cooldown_seconds": float, "count_mode": str, "default_movement": str, "quantity_per_detection": float,
              "allow_negative_stock": bool, "unknown_min_frames": int, "track_max_age_seconds": float,
              "track_iou_threshold": float, "qr_in_frames": bool}


def validate_rules(rules: dict, partial: bool = False) -> dict:
    out = {}
    for k, v in rules.items():
        if k not in RULE_TYPES:
            raise HTTPException(400, f"Unknown rule: {k}")
        if v is None:
            continue
        try:
            v = RULE_TYPES[k](v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"Invalid value for {k}")
        if k in ("confidence_threshold", "review_threshold", "track_iou_threshold") and not 0 <= v <= 1:
            raise HTTPException(400, f"{k} must be between 0 and 1")
        if k == "count_mode" and v not in ("zone_entry", "line_crossing"):
            raise HTTPException(400, "count_mode must be zone_entry or line_crossing")
        if k == "default_movement" and v not in ("in", "out", "review"):
            raise HTTPException(400, "default_movement must be in, out or review")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
            raise HTTPException(400, f"{k} cannot be negative")
        out[k] = v
    if "confidence_threshold" in out and "review_threshold" in out and out["review_threshold"] > out["confidence_threshold"]:
        raise HTTPException(400, "Review threshold must be lower than the confidence threshold")
    return out


def _job_out(db, j: ProductTrainingJob) -> dict:
    p = db.get(Product, j.product_id) if j.product_id else None
    m = db.get(AIModel, j.model_id) if j.model_id else None
    return {"id": str(j.id), "product": {"id": str(p.id), "sku": p.sku, "name": p.name} if p else None,
            "provider_key": j.provider_key, "status": j.status, "error": j.error, "attempts": j.attempts,
            "model_version": m.version if m else None, "metrics": j.metrics, "created_at": j.created_at,
            "started_at": j.started_at, "finished_at": j.finished_at}


@router.get("/status")
def ai_status(ctx: Ctx = Depends(require("training.view"))):
    try:
        cfg = active_ai_config(ctx.db)
    except RuntimeError as e:
        return {"provider": None, "error": str(e)}
    cls = AI_PROVIDERS.get(cfg.key)
    model = ctx.db.scalar(select(AIModel).where(AIModel.tenant_id == ctx.tenant_id, AIModel.provider_key == cfg.key,
                                                AIModel.is_active.is_(True)))
    caps = cls.capabilities().__dict__ if cls else {}
    counts = dict(ctx.db.execute(select(Product.training_status, func.count()).where(Product.tenant_id == ctx.tenant_id,
                                 Product.deleted_at.is_(None)).group_by(Product.training_status)).all())
    acc = ctx.db.execute(select(func.count(), func.count().filter(ObjectDetection.reviewed.is_(True)))
                         .where(ObjectDetection.tenant_id == ctx.tenant_id, ObjectDetection.reviewed.is_not(None))).one()
    return {"provider": {"key": cfg.key, "name": cfg.name, "capabilities": caps,
                         "status_label": cls.status_label if cls else "not_installed"},
            "model": {"id": str(model.id), "version": model.version, "metrics": model.metrics, "created_at": model.created_at,
                      "product_count": model.product_count, "image_count": model.image_count} if model else None,
            "products_by_status": counts,
            "reviewed_accuracy": round(acc[1] / acc[0], 4) if acc[0] else None, "reviewed_count": acc[0]}


class TrainIn(BaseModel):
    product_id: uuid.UUID | None = None


@router.post("/train", status_code=202)
def train(body: TrainIn, ctx: Ctx = Depends(require("training.manage"))):
    if body.product_id:
        p = get_product(ctx, body.product_id)
        if not p.images:
            raise HTTPException(400, "Add at least one reference image before training this product")
    elif not ctx.db.scalar(select(func.count()).select_from(ProductImage).where(ProductImage.tenant_id == ctx.tenant_id,
                                                                                ProductImage.deleted_at.is_(None))):
        raise HTTPException(400, "No product images yet. Add reference images first.")
    try:
        job = request_training(ctx.db, ctx.tenant_id, ctx.user.id, body.product_id)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    audit(ctx.db, ctx, "ai.training_requested", "training_job", job.id, product_id=str(body.product_id) if body.product_id else None)
    ctx.db.commit()
    return _job_out(ctx.db, job)


@router.get("/jobs")
def jobs(product_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("training.view"))):
    stmt = select(ProductTrainingJob).where(ProductTrainingJob.tenant_id == ctx.tenant_id)
    if product_id:
        stmt = stmt.where(ProductTrainingJob.product_id == product_id)
    return [_job_out(ctx.db, j) for j in ctx.db.scalars(stmt.order_by(ProductTrainingJob.created_at.desc()).limit(100))]


@router.get("/jobs/{jid}")
def job_detail(jid: uuid.UUID, ctx: Ctx = Depends(require("training.view"))):
    j = ctx.db.get(ProductTrainingJob, jid)
    if not j or j.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Training job not found")
    return _job_out(ctx.db, j)


@router.post("/jobs/{jid}/retry", status_code=202)
def retry(jid: uuid.UUID, ctx: Ctx = Depends(require("training.manage"))):
    j = ctx.db.get(ProductTrainingJob, jid)
    if not j or j.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Training job not found")
    if j.status != "failed":
        raise HTTPException(400, "Only failed jobs can be retried")
    job = request_training(ctx.db, ctx.tenant_id, ctx.user.id, j.product_id)
    audit(ctx.db, ctx, "ai.training_retried", "training_job", job.id, previous=str(j.id))
    ctx.db.commit()
    return _job_out(ctx.db, job)


@router.get("/models")
def models(ctx: Ctx = Depends(require("training.view"))):
    ms = ctx.db.scalars(select(AIModel).where(AIModel.tenant_id == ctx.tenant_id).order_by(AIModel.created_at.desc()).limit(50))
    return [{"id": str(m.id), "provider_key": m.provider_key, "version": m.version, "status": m.status, "is_active": m.is_active,
             "metrics": m.metrics, "product_count": m.product_count, "image_count": m.image_count, "created_at": m.created_at}
            for m in ms]


@router.post("/models/{mid}/activate")
def activate_model(mid: uuid.UUID, ctx: Ctx = Depends(require("training.manage"))):
    """Roll back / forward to a specific model version."""
    m = ctx.db.get(AIModel, mid)
    if not m or m.tenant_id != ctx.tenant_id or m.status != "completed":
        raise HTTPException(404, "Model not found")
    for o in ctx.db.scalars(select(AIModel).where(AIModel.tenant_id == ctx.tenant_id, AIModel.provider_key == m.provider_key)):
        o.is_active = o.id == m.id
    audit(ctx.db, ctx, "ai.model_activated", "ai_model", m.id, version=m.version)
    ctx.db.commit()
    model_cache.clear()
    return {"message": f"Model v{m.version} is now active"}


@router.post("/identify")
async def identify(file: UploadFile = File(...), ctx: Ctx = Depends(require("training.view"))):
    """Run the active provider on one still image (whole image + detected objects)."""
    data = await file.read()
    try:
        jpeg, *_ = process_image(data)
    except ImageValidationError as e:
        raise HTTPException(400, str(e))
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    try:
        provider, model = model_cache.get(ctx.db, ctx.tenant_id)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    if not provider.has_index():
        raise HTTPException(400, "No trained model yet. Train your products first.")
    rules = tenant_rules(ctx.db, ctx.tenant_id)
    m = provider.identify_product(img)
    from app.services.pipeline import resolve_product_id
    pid = resolve_product_id(ctx.db, ctx.tenant_id, m.product_id)
    p = ctx.db.get(Product, uuid.UUID(pid)) if pid else None
    status = ("identified" if m.confidence >= rules["confidence_threshold"] else
              "review" if m.confidence >= rules["review_threshold"] else "unknown")
    cands = []
    for cid, score in m.candidates:
        cp = ctx.db.get(Product, uuid.UUID(resolve_product_id(ctx.db, ctx.tenant_id, cid))) if cid else None
        if cp:
            cands.append({"product_id": str(cp.id), "sku": cp.sku, "name": cp.name, "score": score})
    return {"status": status, "confidence": m.confidence, "model_version": model.version if model else None,
            "product": {"id": str(p.id), "sku": p.sku, "name": p.name} if (p and status != "unknown") else None,
            "candidates": cands, "details": m.details}


# ---------------------------------------------------------------- stock calculation rules
@router.get("/stock-rules")
def get_rules(ctx: Ctx = Depends(require("training.view"))):
    rs = ctx.db.scalar(select(StockRuleSet).where(StockRuleSet.tenant_id == ctx.tenant_id))
    cams = ctx.db.scalars(select(Camera).where(Camera.tenant_id == ctx.tenant_id, Camera.deleted_at.is_(None))).all()
    return {"defaults": DEFAULT_RULES, "rules": {**DEFAULT_RULES, **(rs.rules if rs else {})},
            "cameras": [{"id": str(c.id), "name": c.device.name, "code": c.device.code, "rules": c.rules} for c in cams]}


@router.put("/stock-rules")
def put_rules(rules: dict, ctx: Ctx = Depends(require("training.manage"))):
    clean = validate_rules(rules)
    rs = ctx.db.scalar(select(StockRuleSet).where(StockRuleSet.tenant_id == ctx.tenant_id))
    if not rs:
        rs = StockRuleSet(tenant_id=ctx.tenant_id, rules={})
        ctx.db.add(rs)
    before = dict(rs.rules or {})
    rs.rules = {**before, **clean}
    for c in ctx.db.scalars(select(Camera).where(Camera.tenant_id == ctx.tenant_id)):
        c.updated_at = datetime.now(timezone.utc)  # makes workers reload rules
    audit(ctx.db, ctx, "ai.stock_rules_updated", "stock_rules", rs.id, before=before, after=rs.rules)
    ctx.db.commit()
    return {**DEFAULT_RULES, **rs.rules}


# ---------------------------------------------------------------- unknown objects
def _unknown_out(db, u: UnknownObject) -> dict:
    cam = db.get(Camera, u.camera_id) if u.camera_id else None
    g = db.get(Product, u.best_guess_product_id) if u.best_guess_product_id else None
    a = db.get(Product, u.assigned_product_id) if u.assigned_product_id else None
    return {"id": str(u.id), "image_url": file_url(u.image_key), "camera": cam.device.name if cam else None,
            "camera_code": cam.device.code if cam else None, "location": u.location, "confidence": u.confidence,
            "status": u.status, "created_at": u.created_at, "meta": u.meta,
            "best_guess": {"id": str(g.id), "sku": g.sku, "name": g.name} if g else None,
            "assigned": {"id": str(a.id), "sku": a.sku, "name": a.name} if a else None}


@router.get("/unknown-objects")
def unknown_objects(status: str = "new", page: int = 1, page_size: int = 60, ctx: Ctx = Depends(require("training.view"))):
    stmt = select(UnknownObject).where(UnknownObject.tenant_id == ctx.tenant_id)
    if status != "all":
        stmt = stmt.where(UnknownObject.status == status)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.order_by(UnknownObject.created_at.desc()).offset((max(page, 1) - 1) * page_size).limit(min(page_size, 200)))
    return {"items": [_unknown_out(ctx.db, u) for u in rows], "total": total, "page": page, "page_size": page_size}


def _get_unknown(ctx, uid) -> UnknownObject:
    u = ctx.db.get(UnknownObject, uid)
    if not u or u.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Unknown object not found")
    return u


def _attach_image(ctx, u: UnknownObject, p: Product):
    from app.core.images import store_image
    data = get_storage().get(u.image_key)
    info = store_image(ctx.tenant_id, f"products/{p.id}", data)
    if any(i.content_hash == info["content_hash"] for i in p.images):
        return
    img = ProductImage(tenant_id=ctx.tenant_id, product_id=p.id, source="unknown_object", **info)
    ctx.db.add(img)
    ctx.db.flush()
    if not p.primary_image_id:
        p.primary_image_id = img.id
    p.training_status = "pending"


class AssignIn(BaseModel):
    product_id: uuid.UUID
    add_as_reference: bool = True
    retrain: bool = True


@router.post("/unknown-objects/{uid}/assign")
def assign_unknown(uid: uuid.UUID, body: AssignIn, ctx: Ctx = Depends(require("training.manage"))):
    u = _get_unknown(ctx, uid)
    p = get_product(ctx, body.product_id)
    if body.add_as_reference:
        _attach_image(ctx, u, p)
    u.status, u.assigned_product_id, u.reviewed_by = "assigned", p.id, ctx.user.id
    if u.detection_id:
        det = ctx.db.get(ObjectDetection, u.detection_id)
        if det:
            det.reviewed = det.product_id == p.id
    if body.retrain and body.add_as_reference:
        request_training(ctx.db, ctx.tenant_id, ctx.user.id, p.id)
    audit(ctx.db, ctx, "unknown.assigned", "unknown_object", u.id, product=p.sku)
    ctx.db.commit()
    return _unknown_out(ctx.db, u)


class CreateFromUnknownIn(ProductIn):
    retrain: bool = True


@router.post("/unknown-objects/{uid}/create-product", status_code=201)
def create_from_unknown(uid: uuid.UUID, body: CreateFromUnknownIn, ctx: Ctx = Depends(require("training.manage", "products.manage"))):
    u = _get_unknown(ctx, uid)
    created = create_product(ProductIn(**body.model_dump(exclude={"retrain"})), ctx)
    p = get_product(ctx, uuid.UUID(created["id"]))
    _attach_image(ctx, u, p)
    u.status, u.assigned_product_id, u.reviewed_by = "trained" if body.retrain else "assigned", p.id, ctx.user.id
    if body.retrain:
        request_training(ctx.db, ctx.tenant_id, ctx.user.id, p.id)
    audit(ctx.db, ctx, "unknown.product_created", "unknown_object", u.id, product=p.sku)
    ctx.db.commit()
    ctx.db.refresh(p)
    return product_out(ctx.db, p, True)


@router.post("/unknown-objects/{uid}/ignore")
def ignore_unknown(uid: uuid.UUID, ctx: Ctx = Depends(require("training.manage"))):
    u = _get_unknown(ctx, uid)
    u.status, u.reviewed_by = "ignored", ctx.user.id
    audit(ctx.db, ctx, "unknown.ignored", "unknown_object", u.id)
    ctx.db.commit()
    return _unknown_out(ctx.db, u)


@router.delete("/unknown-objects/{uid}")
def delete_unknown(uid: uuid.UUID, ctx: Ctx = Depends(require("training.manage"))):
    u = _get_unknown(ctx, uid)
    ctx.db.delete(u)
    audit(ctx.db, ctx, "unknown.deleted", "unknown_object", uid)
    ctx.db.commit()
    return {"message": "Unknown object deleted"}
