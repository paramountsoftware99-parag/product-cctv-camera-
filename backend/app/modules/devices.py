"""Universal Device Management: cameras (CCTV/NVR/DVR/IP/Wi-Fi/USB/webcam/mobile), scanners,
gateways; detection areas; discovery; connection tests. Camera credentials are encrypted at
rest and never returned by any endpoint."""
import hashlib
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FTimeout
from datetime import datetime, timezone

import cv2
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func, text

from app.adapters.cameras.base import StreamTarget, PULL_TYPES, build_url
from app.adapters.storage.factory import get_storage
from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.limits import enforce_limit
from app.core.security import encrypt_secret, decrypt_secret
from app.models import Device, Camera, CameraCredential, CameraArea, DeviceConnection, StockRuleSet

router = APIRouter(tags=["devices"])

CAMERA_TYPES = ["cctv", "nvr", "dvr", "ip", "wifi", "android", "iphone", "webcam", "usb"]
SCANNER_TYPES = ["bluetooth_scanner", "qr_scanner", "barcode_scanner"]
CONNECTION_TYPES = ["rtsp", "onvif", "http_mjpeg", "http_snapshot", "browser", "gateway", "hid", "bluetooth", "mobile"]
_pool = ThreadPoolExecutor(8)


class CameraIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    device_type: str
    connection_type: str
    location: str | None = Field(default=None, max_length=200)
    ip_address: str | None = Field(default=None, max_length=64)
    port: int | None = Field(default=None, ge=1, le=65535)
    rtsp_path: str | None = Field(default=None, max_length=300)
    onvif_port: int | None = Field(default=None, ge=1, le=65535)
    onvif_profile: str | None = Field(default=None, max_length=120)
    channel: int | None = Field(default=None, ge=1, le=256)
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=200)  # write-only; empty on update = keep existing
    resolution: str | None = Field(default=None, max_length=20)
    frame_rate: int | None = Field(default=None, ge=1, le=120)
    process_fps: float = Field(default=2.0, ge=0.2, le=15)
    status: str = Field(default="offline", pattern="^(online|offline|disabled)$")
    browser_device_id: str | None = Field(default=None, max_length=300)  # navigator.mediaDevices deviceId
    # monitoring: objects moving through zones/lines (CCTV). scan_station: hold a product up to the camera
    # (laptop/USB/phone at a counter); counted once each time it is presented.
    capture_mode: str | None = Field(default=None, pattern="^(monitoring|scan_station)$")

    @field_validator("device_type")
    @classmethod
    def _dt(cls, v):
        if v not in CAMERA_TYPES:
            raise ValueError(f"device_type must be one of {CAMERA_TYPES}")
        return v

    @field_validator("connection_type")
    @classmethod
    def _ct(cls, v):
        if v not in ("rtsp", "onvif", "http_mjpeg", "http_snapshot", "browser", "gateway", "mobile"):
            raise ValueError("Unsupported camera connection type")
        return v

    @field_validator("rtsp_path")
    @classmethod
    def _path(cls, v):
        if v and "@" in v.split("://", 1)[-1].split("/", 1)[0]:
            raise ValueError("Do not put credentials in the URL; use the Username/Password fields")
        return v


class DeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    device_type: str
    connection_type: str
    location: str | None = Field(default=None, max_length=200)
    ip_address: str | None = Field(default=None, max_length=64)
    meta: dict = {}


class AreaIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    area_type: str = Field(pattern="^(counting_zone|ignore_zone|entry_line|exit_line)$")
    shape: str = Field(pattern="^(rectangle|polygon|line)$")
    points: list[list[float]]
    direction: str | None = Field(default=None, pattern="^(any|positive|negative)$")
    is_enabled: bool = True
    is_locked: bool = False

    @field_validator("points")
    @classmethod
    def _pts(cls, v):
        if not (2 <= len(v) <= 50) or any(len(p) != 2 or not (0 <= p[0] <= 1 and 0 <= p[1] <= 1) for p in v):
            raise ValueError("Points must be 2-50 normalised [x, y] pairs between 0 and 1")
        return v


def _next_code(db, prefix: str) -> str:
    n = db.execute(text("select nextval('device_code_seq')")).scalar_one()
    return f"{prefix}-{n:04d}"


def camera_out(db, c: Camera) -> dict:
    d = c.device
    cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == c.id))
    return {"id": str(c.id), "device_id": str(d.id), "code": d.code, "name": d.name, "device_type": d.device_type,
            "connection_type": d.connection_type, "location": d.location, "ip_address": d.ip_address, "status": d.status,
            "last_seen_at": d.last_seen_at, "port": c.port, "rtsp_path": c.rtsp_path, "onvif_port": c.onvif_port,
            "onvif_profile": c.onvif_profile, "channel": c.channel, "resolution": c.resolution, "frame_rate": c.frame_rate,
            "process_fps": c.process_fps, "monitoring": c.monitoring, "rules": c.rules,
            "capture_mode": (c.rules or {}).get("capture_mode", "monitoring"),
            "has_credentials": bool(cred and cred.password_encrypted), "username_set": bool(cred and cred.username_encrypted),
            "browser_device_id": (d.meta or {}).get("browser_device_id"),
            "pull_stream": d.connection_type in PULL_TYPES, "live": (d.meta or {}).get("live"),
            "created_at": c.created_at}


def device_out(d: Device) -> dict:
    meta = {k: v for k, v in (d.meta or {}).items() if k not in ("token_hash", "live")}
    return {"id": str(d.id), "code": d.code, "name": d.name, "device_type": d.device_type, "connection_type": d.connection_type,
            "location": d.location, "ip_address": d.ip_address, "status": d.status, "last_seen_at": d.last_seen_at,
            "meta": meta, "has_token": bool((d.meta or {}).get("token_hash")), "created_at": d.created_at}


def get_camera(ctx, cid) -> Camera:
    c = ctx.db.get(Camera, cid)
    if not c or c.deleted_at or c.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Camera not found")
    return c


def target_for(db, c: Camera, override: CameraIn | None = None) -> StreamTarget:
    cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == c.id)) if c else None
    user = decrypt_secret(cred.username_encrypted) if cred and cred.username_encrypted else None
    pw = decrypt_secret(cred.password_encrypted) if cred and cred.password_encrypted else None
    if override:
        return StreamTarget(override.connection_type, override.ip_address, override.port, override.rtsp_path,
                            override.username or user, override.password or pw, override.onvif_port, override.onvif_profile,
                            override.channel)
    d = c.device
    return StreamTarget(d.connection_type, d.ip_address, c.port, c.rtsp_path, user, pw, c.onvif_port, c.onvif_profile, c.channel)


def _save_creds(db, tenant_id, cam: Camera, username, password):
    cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == cam.id))
    if not cred:
        cred = CameraCredential(tenant_id=tenant_id, camera_id=cam.id)
        db.add(cred)
    if username is not None:
        cred.username_encrypted = encrypt_secret(username) if username else None
    if password:
        cred.password_encrypted = encrypt_secret(password)


# ---------------------------------------------------------------- cameras
@router.get("/cameras")
def list_cameras(ctx: Ctx = Depends(require("devices.view"))):
    cams = ctx.db.scalars(select(Camera).where(Camera.tenant_id == ctx.tenant_id, Camera.deleted_at.is_(None))
                          .order_by(Camera.created_at)).all()
    return [camera_out(ctx.db, c) for c in cams]


@router.get("/cameras/{cid}")
def camera_detail(cid: uuid.UUID, ctx: Ctx = Depends(require("devices.view"))):
    return camera_out(ctx.db, get_camera(ctx, cid))


@router.post("/cameras", status_code=201)
def create_camera(body: CameraIn, ctx: Ctx = Depends(require("devices.manage"))):
    enforce_limit(ctx.db, ctx.tenant_id, "cameras")
    meta = {"browser_device_id": body.browser_device_id} if body.browser_device_id else {}
    d = Device(tenant_id=ctx.tenant_id, code=_next_code(ctx.db, "CAM"), name=body.name, device_type=body.device_type,
               connection_type=body.connection_type, location=body.location, ip_address=body.ip_address,
               status=body.status, meta=meta)
    ctx.db.add(d)
    ctx.db.flush()
    c = Camera(tenant_id=ctx.tenant_id, device_id=d.id, port=body.port, rtsp_path=body.rtsp_path, onvif_port=body.onvif_port,
               onvif_profile=body.onvif_profile, channel=body.channel, resolution=body.resolution,
               frame_rate=body.frame_rate, process_fps=body.process_fps,
               rules={"capture_mode": body.capture_mode} if body.capture_mode else {})
    ctx.db.add(c)
    ctx.db.flush()
    if body.username or body.password:
        _save_creds(ctx.db, ctx.tenant_id, c, body.username, body.password)
    audit(ctx.db, ctx, "camera.created", "camera", c.id, code=d.code, type=d.device_type)
    ctx.db.commit()
    ctx.db.refresh(c)
    return camera_out(ctx.db, c)


@router.put("/cameras/{cid}")
def update_camera(cid: uuid.UUID, body: CameraIn, ctx: Ctx = Depends(require("devices.manage"))):
    c = get_camera(ctx, cid)
    d = c.device
    d.name, d.device_type, d.connection_type, d.location, d.ip_address = (body.name, body.device_type, body.connection_type,
                                                                          body.location, body.ip_address)
    if body.status == "disabled" or d.status == "disabled":
        d.status = body.status
    meta = dict(d.meta or {})
    if body.browser_device_id is not None:
        meta["browser_device_id"] = body.browser_device_id
    d.meta = meta
    for k in ("port", "rtsp_path", "onvif_port", "onvif_profile", "channel", "resolution", "frame_rate", "process_fps"):
        setattr(c, k, getattr(body, k))
    if body.capture_mode:
        c.rules = {**(c.rules or {}), "capture_mode": body.capture_mode}
    if body.username is not None or body.password:
        _save_creds(ctx.db, ctx.tenant_id, c, body.username, body.password)
    audit(ctx.db, ctx, "camera.updated", "camera", c.id, code=d.code, credentials_changed=bool(body.password))
    ctx.db.commit()
    return camera_out(ctx.db, c)


@router.delete("/cameras/{cid}")
def delete_camera(cid: uuid.UUID, ctx: Ctx = Depends(require("devices.manage"))):
    c = get_camera(ctx, cid)
    now = datetime.now(timezone.utc)
    c.deleted_at, c.monitoring = now, False
    c.device.deleted_at, c.device.status = now, "disabled"
    cred = ctx.db.scalar(select(CameraCredential).where(CameraCredential.camera_id == c.id))
    if cred:
        ctx.db.delete(cred)  # credentials are destroyed; detection/stock history is kept
    audit(ctx.db, ctx, "camera.deleted", "camera", c.id, code=c.device.code)
    ctx.db.commit()
    return {"message": "Camera deleted. Its detection and stock history is kept."}


def _test(target: StreamTarget) -> tuple[bool, str, bytes | None]:
    from app.adapters.cameras.opencv_stream import grab_one
    try:
        fut = _pool.submit(grab_one, target, 6000)
        frame = fut.result(timeout=15)
        h, w = frame.shape[:2]
        jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        return True, f"Connected. Receiving {w}x{h} video.", jpg
    except FTimeout:
        return False, "Timed out connecting to the camera. Check IP address, port and that this server can reach it.", None
    except Exception as e:  # noqa: BLE001
        msg = str(e).replace(target.password or "\0", "****") if target.password else str(e)
        return False, f"Connection failed: {msg}", None


@router.post("/cameras/test")
def test_unsaved(body: CameraIn, camera_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("devices.manage"))):
    """Test a camera configuration from the form before saving."""
    if body.connection_type not in PULL_TYPES:
        return {"ok": None, "message": "This camera streams from a browser, phone or gateway. Use Live Preview on that device to test it."}
    c = get_camera(ctx, camera_id) if camera_id else None
    ok, msg, jpg = _test(target_for(ctx.db, c, body))
    import base64
    return {"ok": ok, "message": msg, "snapshot": ("data:image/jpeg;base64," + base64.b64encode(jpg).decode()) if jpg else None}


@router.post("/cameras/{cid}/test")
def test_camera(cid: uuid.UUID, ctx: Ctx = Depends(require("devices.view"))):
    c = get_camera(ctx, cid)
    d = c.device
    if d.connection_type not in PULL_TYPES:
        return {"ok": None, "message": "This camera streams from a browser, phone or gateway; open it in Start Capture to test."}
    ok, msg, _ = _test(target_for(ctx.db, c))
    d.status = "online" if ok else "error"
    if ok:
        d.last_seen_at = datetime.now(timezone.utc)
    ctx.db.add(DeviceConnection(tenant_id=ctx.tenant_id, device_id=d.id, event="test_ok" if ok else "test_failed",
                                message=msg[:500], user_id=ctx.user.id))
    ctx.db.commit()
    return {"ok": ok, "message": msg}


@router.get("/cameras/{cid}/snapshot")
def snapshot(cid: uuid.UUID, ctx: Ctx = Depends(require("capture.view"))):
    """Latest frame: from the worker when monitoring, otherwise grabs one frame now (pull cameras)."""
    c = get_camera(ctx, cid)
    key = f"{ctx.tenant_id}/live/{c.id}.jpg"
    st = get_storage()
    if c.monitoring and st.exists(key):
        return Response(st.get(key), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    if c.device.connection_type not in PULL_TYPES:
        if st.exists(key):
            return Response(st.get(key), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        raise HTTPException(404, "No frame available yet")
    ok, msg, jpg = _test(target_for(ctx.db, c))
    if not ok:
        raise HTTPException(502, msg)
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.put("/cameras/{cid}/rules")
def camera_rules(cid: uuid.UUID, rules: dict, ctx: Ctx = Depends(require("training.manage"))):
    from app.modules.ai_training import validate_rules
    c = get_camera(ctx, cid)
    new = validate_rules(rules, partial=True)
    for keep in ("capture_mode", "default_movement"):  # set from the camera form / tile switch
        if keep not in new and keep in (c.rules or {}):
            new[keep] = c.rules[keep]
    c.rules = new
    audit(ctx.db, ctx, "camera.rules_updated", "camera", c.id, rules=c.rules)
    ctx.db.commit()
    return camera_out(ctx.db, c)


# ---------------------------------------------------------------- detection areas
def _area_out(a: CameraArea) -> dict:
    return {"id": str(a.id), "name": a.name, "area_type": a.area_type, "shape": a.shape, "points": a.points,
            "direction": a.direction, "is_enabled": a.is_enabled, "is_locked": a.is_locked}


@router.get("/cameras/{cid}/areas")
def list_areas(cid: uuid.UUID, ctx: Ctx = Depends(require("devices.view"))):
    c = get_camera(ctx, cid)
    return [_area_out(a) for a in ctx.db.scalars(select(CameraArea).where(CameraArea.camera_id == c.id).order_by(CameraArea.created_at))]


def _check_shape(body: AreaIn):
    if body.area_type in ("entry_line", "exit_line"):
        if body.shape != "line" or len(body.points) != 2:
            raise HTTPException(400, "Entry/exit lines need exactly two points")
    elif body.shape == "rectangle" and len(body.points) != 2:
        raise HTTPException(400, "Rectangles need two corner points")
    elif body.shape == "polygon" and len(body.points) < 3:
        raise HTTPException(400, "Polygons need at least three points")
    elif body.shape == "line":
        raise HTTPException(400, "Zones must be rectangles or polygons")


@router.post("/cameras/{cid}/areas", status_code=201)
def create_area(cid: uuid.UUID, body: AreaIn, ctx: Ctx = Depends(require("devices.manage"))):
    c = get_camera(ctx, cid)
    _check_shape(body)
    a = CameraArea(tenant_id=ctx.tenant_id, camera_id=c.id, **body.model_dump())
    ctx.db.add(a)
    ctx.db.flush()
    c.updated_at = datetime.now(timezone.utc)
    audit(ctx.db, ctx, "camera.area_created", "camera_area", a.id, camera=c.device.code, type=a.area_type)
    ctx.db.commit()
    return _area_out(a)


def _get_area(ctx, cid, aid) -> CameraArea:
    a = ctx.db.get(CameraArea, aid)
    if not a or a.camera_id != cid or a.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Area not found")
    return a


@router.put("/cameras/{cid}/areas/{aid}")
def update_area(cid: uuid.UUID, aid: uuid.UUID, body: AreaIn, ctx: Ctx = Depends(require("devices.manage"))):
    a = _get_area(ctx, cid, aid)
    if a.is_locked and body.is_locked:
        # only enable/disable or unlock allowed while locked
        if body.points != a.points or body.shape != a.shape or body.area_type != a.area_type:
            raise HTTPException(409, "Area is locked. Unlock it before editing its shape.")
    _check_shape(body)
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    audit(ctx.db, ctx, "camera.area_updated", "camera_area", a.id)
    ctx.db.commit()
    return _area_out(a)


@router.delete("/cameras/{cid}/areas/{aid}")
def delete_area(cid: uuid.UUID, aid: uuid.UUID, ctx: Ctx = Depends(require("devices.manage"))):
    a = _get_area(ctx, cid, aid)
    if a.is_locked:
        raise HTTPException(409, "Area is locked. Unlock it before deleting.")
    ctx.db.delete(a)
    audit(ctx.db, ctx, "camera.area_deleted", "camera_area", aid)
    ctx.db.commit()
    return {"message": "Area deleted"}


# ---------------------------------------------------------------- generic devices (scanners, gateways)
@router.get("/devices")
def list_devices(ctx: Ctx = Depends(require("devices.view"))):
    ds = ctx.db.scalars(select(Device).where(Device.tenant_id == ctx.tenant_id, Device.deleted_at.is_(None))
                        .order_by(Device.created_at)).all()
    return [device_out(d) for d in ds]


@router.post("/devices", status_code=201)
def create_device(body: DeviceIn, ctx: Ctx = Depends(require("devices.manage"))):
    if body.device_type in CAMERA_TYPES:
        raise HTTPException(400, "Use the camera form to add cameras")
    if body.device_type not in SCANNER_TYPES + ["gateway"]:
        raise HTTPException(400, "Unsupported device type")
    prefix = "GW" if body.device_type == "gateway" else "SCN"
    d = Device(tenant_id=ctx.tenant_id, code=_next_code(ctx.db, prefix), name=body.name, device_type=body.device_type,
               connection_type=body.connection_type, location=body.location, ip_address=body.ip_address,
               status="offline", meta={k: v for k, v in body.meta.items() if isinstance(v, (str, int, float, bool))})
    ctx.db.add(d)
    ctx.db.flush()
    audit(ctx.db, ctx, "device.created", "device", d.id, code=d.code, type=d.device_type)
    ctx.db.commit()
    return device_out(d)


def _get_device(ctx, did) -> Device:
    d = ctx.db.get(Device, did)
    if not d or d.deleted_at or d.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Device not found")
    return d


@router.put("/devices/{did}")
def update_device(did: uuid.UUID, body: DeviceIn, ctx: Ctx = Depends(require("devices.manage"))):
    d = _get_device(ctx, did)
    d.name, d.connection_type, d.location, d.ip_address = body.name, body.connection_type, body.location, body.ip_address
    meta = dict(d.meta or {})
    meta.update({k: v for k, v in body.meta.items() if isinstance(v, (str, int, float, bool)) and k not in ("token_hash", "live")})
    d.meta = meta
    audit(ctx.db, ctx, "device.updated", "device", d.id)
    ctx.db.commit()
    return device_out(d)


@router.post("/devices/{did}/connection")
def device_connection(did: uuid.UUID, event: str, message: str | None = None, ctx: Ctx = Depends(require("devices.view"))):
    """Browser-side devices (webcams, HID/Bluetooth scanners) report connect/disconnect here."""
    if event not in ("connected", "disconnected", "error", "test_ok", "test_failed"):
        raise HTTPException(400, "Invalid event")
    d = _get_device(ctx, did)
    d.status = {"connected": "online", "test_ok": "online", "disconnected": "offline"}.get(event, "error")
    d.last_seen_at = datetime.now(timezone.utc)
    ctx.db.add(DeviceConnection(tenant_id=ctx.tenant_id, device_id=d.id, event=event, message=(message or "")[:500],
                                user_id=ctx.user.id))
    ctx.db.commit()
    return device_out(d)


@router.delete("/devices/{did}")
def delete_device(did: uuid.UUID, ctx: Ctx = Depends(require("devices.manage"))):
    d = _get_device(ctx, did)
    cam = ctx.db.scalar(select(Camera).where(Camera.device_id == d.id))
    if cam and not cam.deleted_at:
        return delete_camera(cam.id, ctx)
    d.deleted_at, d.status = datetime.now(timezone.utc), "disabled"
    audit(ctx.db, ctx, "device.deleted", "device", d.id, code=d.code)
    ctx.db.commit()
    return {"message": "Device deleted"}


@router.post("/devices/{did}/token")
def issue_token(did: uuid.UUID, ctx: Ctx = Depends(require("devices.manage"))):
    """Issue an API token for a Device Gateway or mobile app. Shown once; only its hash is stored."""
    d = _get_device(ctx, did)
    raw = "ssd_" + secrets.token_urlsafe(32)
    meta = dict(d.meta or {})
    meta["token_hash"] = hashlib.sha256(raw.encode()).hexdigest()
    meta["token_issued_at"] = datetime.now(timezone.utc).isoformat()
    d.meta = meta
    audit(ctx.db, ctx, "device.token_issued", "device", d.id)
    ctx.db.commit()
    return {"token": raw, "message": "Copy this token now. It will not be shown again."}


@router.get("/devices/connections")
def connection_log(device_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("devices.view"))):
    stmt = select(DeviceConnection).where(DeviceConnection.tenant_id == ctx.tenant_id)
    if device_id:
        stmt = stmt.where(DeviceConnection.device_id == device_id)
    rows = ctx.db.scalars(stmt.order_by(DeviceConnection.created_at.desc()).limit(200)).all()
    return [{"id": str(r.id), "device_id": str(r.device_id), "event": r.event, "message": r.message, "created_at": r.created_at}
            for r in rows]


# ---------------------------------------------------------------- discovery
class DiscoverIn(BaseModel):
    method: str = Field(pattern="^(onvif|network)$")
    cidr: str | None = Field(default=None, max_length=50)


@router.post("/devices/discover")
def discover(body: DiscoverIn, ctx: Ctx = Depends(require("devices.manage"))):
    """Server-side discovery. Finds devices only on networks this server can reach; for
    cameras on a shop/warehouse LAN, run the Device Gateway on that LAN instead."""
    from app.adapters.cameras import onvif, discovery
    registered = {d.ip_address for d in ctx.db.scalars(select(Device).where(Device.tenant_id == ctx.tenant_id,
                                                                          Device.deleted_at.is_(None))) if d.ip_address}
    try:
        if body.method == "onvif":
            found = _pool.submit(onvif.ws_discovery, 3.0).result(timeout=10)
        else:
            if not body.cidr:
                raise HTTPException(400, "Enter a network range, for example 192.168.1.0/24")
            found = _pool.submit(discovery.scan, body.cidr).result(timeout=60)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for f in found:
        f["registered"] = f.get("ip") in registered
    audit(ctx.db, ctx, "device.discovery", "device", None, method=body.method, found=len(found))
    ctx.db.commit()
    return {"devices": found, "note": "Discovery runs from the server's network. Cameras on another LAN need the Device Gateway."}
