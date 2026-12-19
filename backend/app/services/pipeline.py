"""Live identification pipeline for one camera frame. Runs inside the background worker,
never in the web request path.

frame -> detect objects (AI provider) -> crop -> identify product (AI provider) / decode QR
      -> tracker + counting rules -> stock transactions / reviews / unknown objects."""
from __future__ import annotations

import time
import uuid

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.registry import model_cache, active_ai_config
from app.core.images import store_raw_jpeg
from app.models import (Camera, CameraArea, ObjectDetection, ObjectTrackingEvent, PendingReview, Product, QRCode,
                        UnknownObject, Device)
from app.services.counting import CameraCounter, Observation, ScanStationCounter
from app.services.stock import effective_rules, post_transaction, StockError

_qr = cv2.QRCodeDetector()


def resolve_product_id(db: Session, tenant_id, pid: str | None) -> str | None:
    if pid and pid.startswith("sku:"):
        p = db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.sku == pid[4:], Product.deleted_at.is_(None)))
        return str(p.id) if p else None
    return pid


def decode_qr_products(db: Session, tenant_id, frame: np.ndarray) -> list[tuple[str, tuple]]:
    out = []
    try:
        ok, payloads, points, _ = _qr.detectAndDecodeMulti(frame)
    except cv2.error:
        return out
    if not ok:
        return out
    for payload, pts in zip(payloads, points):
        if not payload:
            continue
        qr = db.scalar(select(QRCode).where(QRCode.payload == payload, QRCode.is_active.is_(True), QRCode.tenant_id == tenant_id))
        if qr:
            xs, ys = pts[:, 0], pts[:, 1]
            out.append((str(qr.product_id), (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))))
    return out


def _crop(frame, bbox, pad=0.05):
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    px, py = int((x2 - x1) * pad), int((y2 - y1) * pad)
    x1, y1, x2, y2 = max(0, x1 - px), max(0, y1 - py), min(w, x2 + px), min(h, y2 + py)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    return frame[y1:y2, x1:x2]


def _jpeg(img) -> bytes:
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


class CameraSession:
    """Per-camera in-memory state kept by the worker."""
    def __init__(self, camera_id: str):
        self.camera_id = camera_id
        self.counter: CameraCounter | None = None
        self.stream_state: dict = {}
        self.crops: dict[str, bytes] = {}
        self.config_stamp = None
        self.last_results: list[dict] = []
        self.frames = 0


def _load_config(db: Session, cam: Camera, sess: CameraSession):
    areas = db.scalars(select(CameraArea).where(CameraArea.camera_id == cam.id)).all()
    stamp = (cam.updated_at, tuple((a.id, a.updated_at) for a in areas))
    if stamp != sess.config_stamp:
        rules = effective_rules(db, cam.tenant_id, cam.rules)
        area_dicts = [{"name": a.name, "area_type": a.area_type, "shape": a.shape, "points": a.points,
                       "direction": a.direction, "is_enabled": a.is_enabled} for a in areas]
        old = sess.counter
        if rules.get("capture_mode") == "scan_station":
            sess.counter = ScanStationCounter(rules, area_dicts)
            if isinstance(old, ScanStationCounter):  # keep state across config edits (e.g. In/Out switch)
                for k in ("holding", "track_id", "missing", "last_count"):
                    setattr(sess.counter, k, getattr(old, k))
        else:
            sess.counter = CameraCounter(rules, area_dicts)
            if isinstance(old, CameraCounter):  # keep tracks/cooldowns across config edits
                sess.counter.tracks, sess.counter.last_count = old.tracks, old.last_count
        sess.config_stamp = stamp
    return sess.counter.rules


def process_frame(db: Session, cam: Camera, frame: np.ndarray, sess: CameraSession, ts: float | None = None) -> list[dict]:
    ts = ts if ts is not None else time.time()
    tenant_id = cam.tenant_id
    rules = _load_config(db, cam, sess)
    provider, model = model_cache.get(db, tenant_id)
    provider_key = active_ai_config(db).key
    h, w = frame.shape[:2]
    sess.frames += 1
    if isinstance(sess.counter, ScanStationCounter):
        return _process_scan_frame(db, cam, frame, sess, ts, rules, provider, model, provider_key)

    observations: list[Observation] = []
    qr_hits = decode_qr_products(db, tenant_id, frame) if rules.get("qr_in_frames", True) else []
    for pid, bbox in qr_hits:
        observations.append(Observation(bbox, pid, 1.0, "qr"))
    dets = provider.detect_objects(frame, sess.stream_state)
    for d in dets:
        crop = _crop(frame, d.bbox)
        if crop is None:
            continue
        m = provider.identify_product(crop) if provider.has_index() else None
        pid = resolve_product_id(db, tenant_id, m.product_id) if m else None
        observations.append(Observation(d.bbox, pid, float(m.confidence) if m else 0.0, d.label))

    events = sess.counter.update(observations, ts, (w, h))

    # keep the best crop per active track for unknown-object / evidence images
    for t in sess.counter.tracks.values():
        if t.last_seen == ts:
            c = _crop(frame, t.bbox, 0.1)
            if c is not None and (t.id not in sess.crops or (t.bbox[2] - t.bbox[0]) * (t.bbox[3] - t.bbox[1]) >= t.best_bbox_area):
                sess.crops[t.id] = _jpeg(c)

    device = db.get(Device, cam.device_id)
    for e in events:
        _persist_event(db, cam, device, e, sess, provider_key, model.version if model else None, rules)
        if e.kind == "lost":
            sess.crops.pop(e.track_id, None)
    db.commit()

    # live overlay for UI
    names = {}
    results = []
    for t in sess.counter.tracks.values():
        if t.last_seen != ts:
            continue
        status, pid, conf = sess.counter._classify(t)
        if pid and pid not in names:
            p = db.get(Product, uuid.UUID(pid))
            names[pid] = (p.name, p.sku) if p else ("?", "?")
        results.append({"track_id": t.id, "bbox": [t.bbox[0] / w, t.bbox[1] / h, t.bbox[2] / w, t.bbox[3] / h],
                        "status": status, "product_id": pid, "product_name": names.get(pid, (None,))[0] if pid else None,
                        "sku": names.get(pid, (None, None))[1] if pid else None, "confidence": round(conf, 3),
                        "counted": bool(t.counted)})
    sess.last_results = results
    return results


def _process_scan_frame(db: Session, cam: Camera, frame: np.ndarray, sess: CameraSession, ts: float, rules: dict,
                        provider, model, provider_key) -> list[dict]:
    """Scan station: identify whatever is held inside the scan box (plus any QR code in view)."""
    h, w = frame.shape[:2]
    counter: ScanStationCounter = sess.counter
    bx = counter.box_px(w, h)
    crop = frame[bx[1]:bx[3], bx[0]:bx[2]]
    observations: list[Observation] = []
    if rules.get("qr_in_frames", True):
        for pid, bbox in decode_qr_products(db, cam.tenant_id, frame):
            observations.append(Observation(bbox, pid, 1.0, "qr"))
    if provider.has_index() and crop.size:
        m = provider.identify_product(crop)
        pid = resolve_product_id(db, cam.tenant_id, m.product_id) if m else None
        if pid:
            observations.append(Observation(bx, pid, float(m.confidence), "scan"))
    events = counter.update(observations, ts, (w, h))
    if events and crop.size:
        sess.crops[events[-1].track_id] = _jpeg(crop)
    device = db.get(Device, cam.device_id)
    for e in events:
        _persist_event(db, cam, device, e, sess, provider_key, model.version if model else None, rules)
    sess.crops.clear()
    db.commit()
    v = counter.view
    name = sku = None
    if v["product_id"]:
        p = db.get(Product, uuid.UUID(v["product_id"]))
        name, sku = (p.name, p.sku) if p else (None, None)
    results = [{"track_id": counter.track_id or "scan", "bbox": [bx[0] / w, bx[1] / h, bx[2] / w, bx[3] / h],
                "status": {"counted": "identified", "identifying": "identified", "uncertain": "review",
                           "waiting": "scan_box"}[v["status"]],
                "scan_state": v["status"], "product_id": v["product_id"], "product_name": name, "sku": sku,
                "confidence": round(float(v["confidence"]), 3), "counted": v["status"] == "counted",
                "movement": rules.get("default_movement", "in")}]
    if not provider.has_index():
        results[0]["note"] = "No trained products yet: train products first"
    sess.last_results = results
    return results


def _persist_event(db: Session, cam: Camera, device: Device, e, sess: CameraSession, provider_key, model_version, rules):
    tenant_id = cam.tenant_id
    if e.kind in ("track_created", "crossed", "suppressed", "lost"):
        db.add(ObjectTrackingEvent(tenant_id=tenant_id, camera_id=cam.id, track_id=e.track_id, event=e.kind,
                                   product_id=uuid.UUID(e.product_id) if e.product_id else None,
                                   meta={"reason": e.reason, **e.meta}))
        return
    image_key = None
    if e.track_id in sess.crops:
        image_key = store_raw_jpeg(tenant_id, "detections", sess.crops[e.track_id])
    status = {"count": "identified", "review": "review", "unknown": "unknown"}[e.kind]
    det = ObjectDetection(tenant_id=tenant_id, camera_id=cam.id, product_id=uuid.UUID(e.product_id) if e.product_id else None,
                          track_id=e.track_id, confidence=e.confidence, status=status, bbox=list(e.bbox) if e.bbox else None,
                          provider_key=provider_key, model_version=model_version, image_key=image_key, movement=e.movement,
                          meta={"reason": e.reason})
    db.add(det)
    db.flush()
    db.add(ObjectTrackingEvent(tenant_id=tenant_id, camera_id=cam.id, track_id=e.track_id, event=e.kind,
                               product_id=det.product_id, meta={"detection_id": str(det.id)}))
    if e.kind == "count":
        product = db.get(Product, det.product_id)
        try:
            with db.begin_nested():
                txn = post_transaction(db, tenant_id=tenant_id, product=product, txn_type=e.movement, quantity=e.quantity,
                                       source="camera", camera_id=cam.id, detection_id=det.id,
                                       reference=f"{device.code}/{e.track_id}",
                                       remarks=f"Auto: {provider_key} v{model_version} conf {e.confidence:.2f}")
            det.stock_transaction_id = txn.id
        except StockError as err:
            det.status = "review"
            db.add(PendingReview(tenant_id=tenant_id, detection_id=det.id, camera_id=cam.id, product_id=det.product_id,
                                 suggested_type=e.movement, suggested_quantity=e.quantity, reason=str(err)))
    elif e.kind == "review":
        db.add(PendingReview(tenant_id=tenant_id, detection_id=det.id, camera_id=cam.id, product_id=det.product_id,
                             suggested_type=e.movement, suggested_quantity=e.quantity or 1, reason=e.reason))
    elif e.kind == "unknown" and image_key:
        db.add(UnknownObject(tenant_id=tenant_id, detection_id=det.id, camera_id=cam.id, location=device.location,
                             image_key=image_key, confidence=e.confidence,
                             best_guess_product_id=det.product_id, meta={"bbox": det.bbox, "movement": e.movement,
                                                                         "provider": provider_key, "model_version": model_version}))
