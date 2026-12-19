"""Background worker: training jobs, pushed-frame processing and pulled camera streams
(RTSP/ONVIF/HTTP). Run with:  python -m app.worker.main

Separate from the web API so video/AI load never blocks normal requests. Recovery:
jobs are retried with backoff; stream readers reconnect with exponential backoff; a
heartbeat row lets the API/ops see that the worker is alive."""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone

import cv2
import numpy as np
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert

import app.db.rls  # noqa: F401
from app.adapters.cameras.base import PULL_TYPES
from app.adapters.storage.factory import get_storage
from app.db.session import SessionLocal, set_tenant_context
from app.models import Camera, Device, DeviceConnection, SystemSetting, Job
from app.services import jobs as jobq
from app.services.pipeline import CameraSession, process_frame
from app.services.training import run_training

log = logging.getLogger("worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
STOP = threading.Event()
# Sharding: run N workers with WORKER_SHARD_COUNT=N and WORKER_SHARD_INDEX=0..N-1. Each camera
# (its pulled stream and its pushed frames) belongs to exactly one shard, so tracking state is never
# split between workers. Training jobs are taken by any worker that has the "train" role.
SHARD_COUNT = max(1, int(os.environ.get("WORKER_SHARD_COUNT", "1")))
SHARD_INDEX = int(os.environ.get("WORKER_SHARD_INDEX", "0"))
if not 0 <= SHARD_INDEX < SHARD_COUNT:
    raise SystemExit(f"WORKER_SHARD_INDEX must be between 0 and {SHARD_COUNT - 1}")
ROLES = {r.strip() for r in os.environ.get("WORKER_ROLES", "train,frames,streams").split(",") if r.strip()}
HEARTBEAT_KEY = f"worker_heartbeat:{SHARD_INDEX}" if SHARD_COUNT > 1 else "worker_heartbeat"


def shard_sql(expr: str):
    """SQL condition: this camera id (text expression) belongs to this worker's shard."""
    return text(f"mod(abs(hashtext({expr})), {SHARD_COUNT}) = {SHARD_INDEX}")
SESSIONS: dict[str, CameraSession] = {}
SESSION_LOCKS: dict[str, threading.Lock] = {}
_sl = threading.Lock()


def super_db():
    db = SessionLocal()
    set_tenant_context(db, None, True)
    return db


def session_for(camera_id: str) -> tuple[CameraSession, threading.Lock]:
    with _sl:
        if camera_id not in SESSIONS:
            SESSIONS[camera_id] = CameraSession(camera_id)
            SESSION_LOCKS[camera_id] = threading.Lock()
        return SESSIONS[camera_id], SESSION_LOCKS[camera_id]


def publish_live(db, cam: Camera, results: list[dict], sess: CameraSession):
    d = db.get(Device, cam.device_id)
    meta = dict(d.meta or {})
    meta["live"] = {"ts": time.time(), "results": results, "frames": sess.frames}
    d.meta = meta
    d.last_seen_at, d.status = datetime.now(timezone.utc), "online"
    db.commit()


def handle_frame_on(db, cam: Camera, frame: np.ndarray, ts: float | None = None):
    sess, lock = session_for(str(cam.id))
    with lock:
        results = process_frame(db, cam, frame, sess, ts)
        publish_live(db, cam, results, sess)


# ------------------------------------------------------------------ job loop
def job_loop(kinds: list[str], name: str):
    log.info("%s started (%s)", name, kinds)
    while not STOP.is_set():
        db = super_db()
        try:
            job = jobq.claim(db, WORKER_ID, kinds,
                             shard_sql("jobs.payload->>'camera_id'") if "frame" in kinds and SHARD_COUNT > 1 else None)
            if not job:
                db.close()
                STOP.wait(0.15 if "frame" in kinds else 1.0)
                continue
            err = None
            try:
                run_job(db, job)
            except Exception as e:  # noqa: BLE001
                db.rollback()
                err = f"{e}\n{traceback.format_exc()[-1500:]}"
                log.error("job %s (%s) failed: %s", job.id, job.kind, e)
            job = db.get(Job, job.id)
            jobq.finish(db, job, err)
        except Exception:  # noqa: BLE001
            log.exception("job loop error")
            time.sleep(2)
        finally:
            db.close()


def run_job(db, job: Job):
    if job.kind == "train":
        run_training(db, job.payload["training_job_id"])
    elif job.kind == "notify":
        from app.services.notify import run_notification
        run_notification(db, job.tenant_id, job.payload)
    elif job.kind == "frame":
        st = get_storage()
        key = job.payload["key"]
        try:
            cam = db.get(Camera, uuid.UUID(job.payload["camera_id"]))
            if not cam or cam.deleted_at or not cam.monitoring:
                return
            frame = cv2.imdecode(np.frombuffer(st.get(key), np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                raise ValueError("Could not decode frame")
            handle_frame_on(db, cam, frame, float(job.payload.get("ts") or time.time()))
        finally:
            try:
                st.delete(key)
            except Exception:  # noqa: BLE001
                pass
    else:
        raise ValueError(f"Unknown job kind {job.kind}")


# ------------------------------------------------------------------ pulled streams
class StreamReader(threading.Thread):
    def __init__(self, camera_id: str):
        super().__init__(daemon=True, name=f"cam-{camera_id[:8]}")
        self.camera_id = camera_id
        self.stop = threading.Event()

    def _log(self, db, cam, event, msg):
        db.add(DeviceConnection(tenant_id=cam.tenant_id, device_id=cam.device_id, event=event, message=msg[:500]))
        d = db.get(Device, cam.device_id)
        d.status = {"connected": "online", "error": "error", "disconnected": "offline"}.get(event, d.status)
        db.commit()

    def run(self):
        from app.adapters.cameras.opencv_stream import OpenCVStream
        from app.modules.devices import target_for
        backoff = 2
        while not self.stop.is_set() and not STOP.is_set():
            db = super_db()
            conn = None
            cam = None
            try:
                cam = db.get(Camera, uuid.UUID(self.camera_id))
                if not cam or not cam.monitoring or cam.deleted_at:
                    return
                conn = OpenCVStream(target_for(db, cam))
                conn.open()
                self._log(db, cam, "connected", "Stream connected (worker)")
                backoff = 2
                interval = 1.0 / max(cam.process_fps, 0.2)
                last = 0.0
                st = get_storage()
                while not self.stop.is_set() and not STOP.is_set():
                    frame = conn.read()
                    if frame is None:
                        raise ConnectionError("Stream stopped sending frames")
                    now = time.time()
                    if now - last < interval:
                        continue  # drain buffer, process at configured rate
                    last = now
                    db.expire_all()
                    cam = db.get(Camera, uuid.UUID(self.camera_id))
                    if not cam.monitoring or cam.deleted_at:
                        break
                    st.put(f"{cam.tenant_id}/live/{cam.id}.jpg", cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes())
                    handle_frame_on(db, cam, frame, now)
            except Exception as e:  # noqa: BLE001
                log.warning("camera %s: %s", self.camera_id, e)
                try:
                    db.rollback()
                    if cam is not None:
                        self._log(db, cam, "error", f"{e}. Retrying in {backoff}s")
                except Exception:  # noqa: BLE001
                    pass
                self.stop.wait(backoff)
                backoff = min(backoff * 2, 60)
            finally:
                if conn:
                    conn.close()
                db.close()
        log.info("reader %s stopped", self.camera_id)


def stream_supervisor():
    readers: dict[str, StreamReader] = {}
    while not STOP.is_set():
        try:
            db = super_db()
            cams = db.execute(select(Camera.id).join(Device, Device.id == Camera.device_id)
                              .where(Camera.monitoring.is_(True), Camera.deleted_at.is_(None),
                                     Device.connection_type.in_(list(PULL_TYPES)),
                                     shard_sql("cameras.id::text"))).scalars().all() if "streams" in ROLES else []
            wanted = {str(c) for c in cams}
            for cid in wanted - set(k for k, r in readers.items() if r.is_alive()):
                readers[cid] = StreamReader(cid)
                readers[cid].start()
            for cid in set(readers) - wanted:
                readers.pop(cid).stop.set()
            # heartbeat
            db.execute(insert(SystemSetting).values(id=uuid.uuid4(), tenant_id=None, key=HEARTBEAT_KEY,
                                                    value=(hb := {"worker": WORKER_ID, "ts": time.time(), "streams": len(wanted),
                                                                 "shard": SHARD_INDEX, "shards": SHARD_COUNT, "roles": sorted(ROLES)}))
                       .on_conflict_do_update(index_elements=[text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"), text("key")],
                                              set_={"value": hb}))
            # recover jobs orphaned by a crashed worker
            db.execute(update(Job).where(Job.status == "running", Job.updated_at < text("now() - interval '10 minutes'"))
                       .values(status="queued"))
            db.commit()
            db.close()
        except Exception:  # noqa: BLE001
            log.exception("supervisor error")
        STOP.wait(3)
    for r in readers.values():
        r.stop.set()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    from sqlalchemy.exc import OperationalError, ProgrammingError
    from app.ai.registry import seed_providers
    for attempt in range(100):  # the API container runs migrations on start: wait for the database to be ready
        try:
            with SessionLocal() as db:
                set_tenant_context(db, None, True)
                seed_providers(db)
            break
        except (OperationalError, ProgrammingError) as e:
            if attempt == 99:
                raise
            log.warning("database not ready yet (%s); retrying in 3 s", str(e).splitlines()[0][:120])
            time.sleep(3)
    threads = [threading.Thread(target=stream_supervisor, daemon=True)]  # always: heartbeat + recovery
    if "train" in ROLES:
        threads.append(threading.Thread(target=job_loop, args=(["train", "notify"], "training-loop"), daemon=True))
    if "frames" in ROLES:
        threads.append(threading.Thread(target=job_loop, args=(["frame"], "frame-loop"), daemon=True))
    for t in threads:
        t.start()
    log.info("worker %s running (shard %d/%d, roles %s)", WORKER_ID, SHARD_INDEX + 1, SHARD_COUNT, ",".join(sorted(ROLES)))
    while not STOP.is_set():
        STOP.wait(1)
    log.info("worker stopping")


if __name__ == "__main__":
    main()
