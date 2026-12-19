"""Start Capture / Live Monitoring. The web API only accepts frames and queues them; all AI
processing happens in the background worker (app.worker)."""
import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from sqlalchemy import select, func

from app.adapters.storage.factory import get_storage
from app.core.audit import audit
from app.core.deps import Ctx, require, get_db
from app.core.ratelimit import check
from app.db.session import set_tenant_context
from app.models import Camera, Device, Job, ObjectDetection, Product, DeviceConnection
from app.modules.catalog import file_url
from app.modules.devices import get_camera, camera_out
from app.services.jobs import enqueue

router = APIRouter(tags=["capture"])
MAX_FRAME_BYTES = 3 * 1024 * 1024
MAX_QUEUED_FRAMES = 3


def _detections(db, tenant_id, camera_id=None, limit=20) -> list[dict]:
    stmt = select(ObjectDetection).where(ObjectDetection.tenant_id == tenant_id)
    if camera_id:
        stmt = stmt.where(ObjectDetection.camera_id == camera_id)
    rows = db.scalars(stmt.order_by(ObjectDetection.created_at.desc()).limit(limit)).all()
    pids = {r.product_id for r in rows if r.product_id}
    prods = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(pids)))} if pids else {}
    cids = {r.camera_id for r in rows if r.camera_id}
    cams = {c.id: c.device for c in db.scalars(select(Camera).where(Camera.id.in_(cids)))} if cids else {}
    return [{"id": str(r.id), "status": r.status, "confidence": r.confidence, "movement": r.movement,
             "product": {"id": str(prods[r.product_id].id), "sku": prods[r.product_id].sku, "name": prods[r.product_id].name}
             if r.product_id in prods else None,
             "camera": cams[r.camera_id].name if r.camera_id in cams else None,
             "camera_code": cams[r.camera_id].code if r.camera_id in cams else None,
             "image_url": file_url(r.image_key), "stock_transaction_id": str(r.stock_transaction_id) if r.stock_transaction_id else None,
             "provider": r.provider_key, "model_version": r.model_version, "created_at": r.created_at} for r in rows]


@router.post("/capture/cameras/{cid}/start")
def start(cid: uuid.UUID, ctx: Ctx = Depends(require("capture.manage"))):
    c = get_camera(ctx, cid)
    if c.device.status == "disabled":
        raise HTTPException(400, "Camera is disabled")
    c.monitoring = True
    ctx.db.add(DeviceConnection(tenant_id=ctx.tenant_id, device_id=c.device_id, event="connected",
                                message="Monitoring started", user_id=ctx.user.id))
    audit(ctx.db, ctx, "capture.started", "camera", c.id, code=c.device.code)
    ctx.db.commit()
    return camera_out(ctx.db, c)


@router.put("/capture/cameras/{cid}/movement")
def set_movement(cid: uuid.UUID, body: dict, ctx: Ctx = Depends(require("capture.manage"))):
    """Stock In / Stock Out / Review switch for scan-station cameras (operators can flip it at the counter)."""
    mv = body.get("movement")
    if mv not in ("in", "out", "review"):
        raise HTTPException(400, "movement must be in, out or review")
    c = get_camera(ctx, cid)
    before = (c.rules or {}).get("default_movement")
    c.rules = {**(c.rules or {}), "default_movement": mv}
    c.updated_at = datetime.now(timezone.utc)  # worker reloads camera rules
    audit(ctx.db, ctx, "capture.movement_changed", "camera", c.id, before=before, after=mv)
    ctx.db.commit()
    return camera_out(ctx.db, c)


@router.post("/capture/cameras/{cid}/stop")
def stop(cid: uuid.UUID, ctx: Ctx = Depends(require("capture.manage"))):
    c = get_camera(ctx, cid)
    c.monitoring = False
    meta = dict(c.device.meta or {})
    meta.pop("live", None)
    c.device.meta = meta
    if c.device.connection_type in ("browser", "mobile"):
        c.device.status = "offline"
    ctx.db.add(DeviceConnection(tenant_id=ctx.tenant_id, device_id=c.device_id, event="disconnected",
                                message="Monitoring stopped", user_id=ctx.user.id))
    audit(ctx.db, ctx, "capture.stopped", "camera", c.id, code=c.device.code)
    ctx.db.commit()
    return camera_out(ctx.db, c)


def _accept_frame(db, cam: Camera, data: bytes) -> dict:
    if not data or len(data) > MAX_FRAME_BYTES:
        raise HTTPException(400, "Frame is empty or too large")
    if not (data[:3] == b"\xff\xd8\xff"):
        raise HTTPException(400, "Frames must be JPEG images")
    if not cam.monitoring:
        raise HTTPException(409, "Monitoring is not started for this camera")
    d = cam.device
    now = datetime.now(timezone.utc)
    d.last_seen_at, d.status = now, "online"
    st = get_storage()
    st.put(f"{cam.tenant_id}/live/{cam.id}.jpg", data, "image/jpeg")
    queued = db.scalar(select(func.count()).select_from(Job).where(Job.kind == "frame", Job.status == "queued",
                                                                    Job.payload["camera_id"].astext == str(cam.id)))
    accepted = queued < MAX_QUEUED_FRAMES
    if accepted:
        key = f"{cam.tenant_id}/frames/{cam.id}/{uuid.uuid4().hex}.jpg"
        st.put(key, data, "image/jpeg")
        enqueue(db, "frame", {"camera_id": str(cam.id), "key": key, "ts": now.timestamp()}, tenant_id=cam.tenant_id, max_attempts=1)
    db.commit()
    return {"accepted": accepted, "live": (d.meta or {}).get("live")}


@router.post("/capture/cameras/{cid}/frame")
async def push_frame(cid: uuid.UUID, file: UploadFile = File(...), ctx: Ctx = Depends(require("capture.manage"))):
    """Browser / mobile cameras push JPEG frames here at the camera's processing rate."""
    c = get_camera(ctx, cid)
    check(f"frame:{cid}", int(max(c.process_fps, 1) * 10 + 5), 10)
    return _accept_frame(ctx.db, c, await file.read())


@router.get("/capture/cameras/{cid}/live")
def live(cid: uuid.UUID, ctx: Ctx = Depends(require("capture.view"))):
    c = get_camera(ctx, cid)
    return {"camera": camera_out(ctx.db, c), "live": (c.device.meta or {}).get("live"),
            "recent": _detections(ctx.db, ctx.tenant_id, c.id, 10)}


@router.get("/capture/recent")
def recent(limit: int = 30, ctx: Ctx = Depends(require("capture.view"))):
    return _detections(ctx.db, ctx.tenant_id, None, min(limit, 200))


@router.post("/detections/{did}/feedback")
def feedback(did: uuid.UUID, correct: bool, ctx: Ctx = Depends(require("capture.manage"))):
    """Operator confirms whether an identification was right (feeds the accuracy report)."""
    d = ctx.db.get(ObjectDetection, did)
    if not d or d.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Detection not found")
    d.reviewed = correct
    audit(ctx.db, ctx, "detection.feedback", "object_detection", d.id, correct=correct)
    ctx.db.commit()
    return {"message": "Thanks, feedback recorded"}


# ---------------------------------------------------------------- Device Gateway / mobile app API
@router.post("/gateway/cameras/{cid}/frame")
async def gateway_frame(cid: uuid.UUID, file: UploadFile = File(...), x_device_token: str = Header(...), db=Depends(get_db)):
    """Frames pushed by an on-site Device Gateway (or mobile app) authenticated with a device token."""
    th = hashlib.sha256(x_device_token.encode()).hexdigest()
    set_tenant_context(db, None, True)
    gw = db.scalar(select(Device).where(Device.meta["token_hash"].astext == th, Device.deleted_at.is_(None)))
    if not gw:
        raise HTTPException(401, "Invalid device token")
    cam = db.get(Camera, cid)
    if not cam or cam.deleted_at or cam.tenant_id != gw.tenant_id:
        raise HTTPException(404, "Camera not found")
    db.commit()
    set_tenant_context(db, str(gw.tenant_id), False)
    check(f"gwframe:{cid}", 60, 10)
    gw.last_seen_at, gw.status = datetime.now(timezone.utc), "online"
    return _accept_frame(db, cam, await file.read())


@router.get("/gateway/config")
def gateway_config(x_device_token: str = Header(...), db=Depends(get_db)):
    """Gateway pulls its camera list (credentials decrypted only for the gateway that serves them)."""
    from app.modules.devices import target_for
    th = hashlib.sha256(x_device_token.encode()).hexdigest()
    set_tenant_context(db, None, True)
    gw = db.scalar(select(Device).where(Device.meta["token_hash"].astext == th, Device.deleted_at.is_(None)))
    if not gw or gw.device_type != "gateway":
        raise HTTPException(401, "Invalid gateway token")
    db.commit()
    set_tenant_context(db, str(gw.tenant_id), False)
    cams = db.scalars(select(Camera).join(Device, Device.id == Camera.device_id)
                      .where(Camera.tenant_id == gw.tenant_id, Camera.deleted_at.is_(None), Device.connection_type == "gateway")).all()
    out = []
    for c in cams:
        t = target_for(db, c)
        from app.adapters.cameras.base import build_url
        t.connection_type = "rtsp" if not (c.rtsp_path or "").startswith("http") else "http_mjpeg"
        out.append({"camera_id": str(c.id), "name": c.device.name, "monitoring": c.monitoring, "fps": c.process_fps,
                    "stream_url": build_url(t) if t.ip or (c.rtsp_path or "").startswith(("rtsp", "http")) else None})
    gw.last_seen_at, gw.status = datetime.now(timezone.utc), "online"
    db.commit()
    return {"gateway": gw.code, "cameras": out}
