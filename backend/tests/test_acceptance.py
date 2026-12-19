"""End-to-end acceptance tests mapped to the project's acceptance criteria (numbers in names).
Runs the real API, real PostgreSQL (with RLS), real AI provider (OpenCV local) and the real
worker pipeline functions (called inline instead of in a separate process)."""
import time
import uuid

import cv2
import numpy as np
import pytest
from sqlalchemy import text

from app.db.session import SessionLocal, set_tenant_context, system_session
from app.models import Camera, Job, StockTransaction
from tests.synth import product_design, view, jpeg, background

PRODUCTS = [("TILE-001", "Tile Model A", 11), ("TILE-002", "Tile Model B", 22), ("BOX-003", "Adhesive Box", 33),
            ("BOX-004", "Grout Pack", 44)]


def run_worker_jobs(kinds=("train", "frame")):
    """Process queued jobs exactly as the worker does."""
    from app.worker.main import super_db, run_job
    from app.services import jobs as jobq
    n = 0
    while True:
        db = super_db()
        try:
            job = jobq.claim(db, "test-worker", list(kinds))
            if not job:
                return n
            err = None
            try:
                run_job(db, job)
            except Exception as e:  # noqa: BLE001
                db.rollback()
                err = str(e)
            jobq.finish(db, db.get(Job, job.id), err)
            n += 1
        finally:
            db.close()


@pytest.fixture(scope="module")
def catalog(company_a):
    _, api = company_a
    cat = api.post("/categories", json={"name": "Tiles"}).json()
    sub = api.post("/subcategories", json={"name": "Floor", "category_id": cat["id"]}).json()
    ids = {}
    for sku, name, seed in PRODUCTS:
        r = api.post("/products", json={"sku": sku, "name": name, "category_id": cat["id"], "subcategory_id": sub["id"],
                                        "colour": "Mixed"})
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        design = product_design(seed)
        files = [("files", (f"{sku}-front.jpg", jpeg(design), "image/jpeg"))]
        for k in range(2):
            v, _ = view(design, seed * 100 + k, bg_size=(520, 420))
            files.append(("files", (f"{sku}-{k}.jpg", jpeg(v), "image/jpeg")))
        r = api.post(f"/products/{pid}/images", files=files)
        assert r.status_code == 200 and len(r.json()["added"]) == 3, r.text
        ids[sku] = pid
    return {"category": cat, "sub": sub, "ids": ids}


def test_01_and_14_super_admin_creates_and_manages_company(root, company_a):
    t, _ = company_a
    assert t["subscription"]["max_products"] == 50
    r = root.put(f"/platform/tenants/{t['id']}/subscription", json={"max_products": 60, "max_cameras": 5, "max_users": 5})
    assert r.status_code == 200 and r.json()["subscription"]["max_products"] == 60
    assert any(x["id"] == t["id"] for x in root.get("/platform/tenants").json())


def test_02_03_company_creates_products_with_multiple_images(company_a, catalog):
    _, api = company_a
    res = api.get("/products", params={"page_size": 120}).json()
    assert res["total"] == 4 and all(p["image_count"] == 3 for p in res["items"])
    # duplicate upload is rejected, invalid file rejected
    pid = catalog["ids"]["TILE-001"]
    r = api.post(f"/products/{pid}/images", files=[("files", ("dup.jpg", jpeg(product_design(11)), "image/jpeg")),
                                                    ("files", ("evil.jpg", b"<?php echo 1; ?>", "image/jpeg"))])
    body = r.json()
    assert body["added"] == [] and len(body["skipped"]) == 2


def test_04_05_train_and_recognise_trained_products(company_a, catalog):
    _, api = company_a
    r = api.post("/ai/train", json={})
    assert r.status_code == 202, r.text
    assert run_worker_jobs(("train",)) >= 1
    job = api.get(f"/ai/jobs/{r.json()['id']}").json()
    assert job["status"] == "completed", job
    assert job["model_version"] == 1
    st = api.get("/ai/status").json()
    assert st["model"]["version"] == 1 and st["products_by_status"].get("completed") == 4
    # unseen views (new angle/scale/background/lighting) of each product
    correct = 0
    for sku, _, seed in PRODUCTS:
        for k in range(3):
            img, _ = view(product_design(seed), 7000 + seed * 10 + k)
            res = api.post("/ai/identify", files={"file": ("q.jpg", jpeg(img), "image/jpeg")}).json()
            correct += int(res["product"] is not None and res["product"]["sku"] == sku)
    assert correct >= 11, f"recognised {correct}/12"
    # an object that was never trained must not be assigned to a product
    stranger, _ = view(product_design(999), 5)
    res = api.post("/ai/identify", files={"file": ("x.jpg", jpeg(stranger), "image/jpeg")}).json()
    assert res["status"] == "unknown", res


@pytest.fixture(scope="module")
def browser_cam(company_a):
    _, api = company_a
    r = api.post("/cameras", json={"name": "Gate Webcam", "device_type": "webcam", "connection_type": "browser",
                                   "location": "Main gate", "process_fps": 2})
    assert r.status_code == 201, r.text
    return r.json()


def _stream(api, cam_id, frames):
    for f in frames:
        r = api.post(f"/capture/cameras/{cam_id}/frame", files={"file": ("f.jpg", jpeg(f), "image/jpeg")})
        assert r.status_code == 200, r.text
        run_worker_jobs(("frame",))


def _frames_of(seed, n, bg_seed, positions):
    design = product_design(seed)
    out = []
    for i in range(n):
        img, _ = view(design, 4242, angle=5, scale=0.6, bg_size=(960, 540), at=positions[i] if positions else (300, 120),
                      bg_seed=bg_seed, gain=1.0)
        out.append(img)
    return out


def test_06_08_09_live_camera_counts_stock_once(company_a, catalog, browser_cam):
    _, api = company_a
    cam_id = browser_cam["id"]
    # make worker timestamps deterministic: frames carry server receive time; keep rules permissive
    api.put("/ai/stock-rules", json={"min_detection_seconds": 0, "min_frames": 2, "cooldown_seconds": 0,
                                     "default_movement": "in"})
    r = api.post(f"/capture/cameras/{cam_id}/start")
    assert r.status_code == 200 and r.json()["monitoring"] is True
    before = api.get("/stock/balances", params={"q": "TILE-002"}).json()["items"][0]["quantity"]
    empty = background(77, (960, 540))
    _stream(api, cam_id, [empty] * 6)  # background learning
    _stream(api, cam_id, _frames_of(22, 8, 77, None))  # same object present for 8 frames
    after = api.get("/stock/balances", params={"q": "TILE-002"}).json()["items"][0]["quantity"]
    assert after - before == 1, (before, after)
    live = api.get(f"/capture/cameras/{cam_id}/live").json()
    assert live["recent"] and live["recent"][0]["product"]["sku"] == "TILE-002"
    assert live["recent"][0]["stock_transaction_id"]
    txns = api.get("/stock/transactions", params={"source": "camera"}).json()["items"]
    assert txns[0]["sku"] == "TILE-002" and txns[0]["previous_stock"] == before and txns[0]["new_stock"] == after
    # snapshot preview available for the browser camera (last pushed frame)
    assert api.get(f"/cameras/{cam_id}/snapshot").status_code == 200


def test_07_multiple_cameras_independent(company_a, catalog, browser_cam):
    _, api = company_a
    cam2 = api.post("/cameras", json={"name": "Dock USB cam", "device_type": "usb", "connection_type": "browser",
                                      "location": "Dock"}).json()
    api.post(f"/capture/cameras/{cam2['id']}/start")
    before = api.get("/stock/balances", params={"q": "BOX-003"}).json()["items"][0]["quantity"]
    _stream(api, cam2["id"], [background(78, (960, 540))] * 6)
    _stream(api, cam2["id"], _frames_of(33, 6, 78, None))
    after = api.get("/stock/balances", params={"q": "BOX-003"}).json()["items"][0]["quantity"]
    assert after - before == 1
    l1 = api.get(f"/capture/cameras/{browser_cam['id']}/live").json()
    l2 = api.get(f"/capture/cameras/{cam2['id']}/live").json()
    assert l1["recent"][0]["camera_code"] != l2["recent"][0]["camera_code"]
    api.post(f"/capture/cameras/{cam2['id']}/stop")
    r = api.post(f"/capture/cameras/{cam2['id']}/frame", files={"file": ("f.jpg", jpeg(background(1)), "image/jpeg")})
    assert r.status_code == 409  # stopped camera does not accept frames


def test_10_unknown_object_saved_and_trainable(company_a, catalog, browser_cam):
    _, api = company_a
    cam_id = browser_cam["id"]
    _stream(api, cam_id, [background(77, (960, 540))] * 3)
    time.sleep(2.2)  # previous object's track expires
    _stream(api, cam_id, [background(77, (960, 540))] * 3)
    _stream(api, cam_id, _frames_of(555, 6, 77, None))  # never-trained product
    _stream(api, cam_id, [background(77, (960, 540))] * 8)  # object leaves -> track lost
    # let tracks expire (track_max_age is in seconds of frame timestamps)
    time.sleep(2.2)
    _stream(api, cam_id, [background(77, (960, 540))] * 2)
    unk = api.get("/ai/unknown-objects").json()
    assert unk["total"] >= 1, unk
    u = unk["items"][0]
    assert u["image_url"] and u["camera_code"] == browser_cam["code"]
    r = api.post(f"/ai/unknown-objects/{u['id']}/create-product",
                 json={"sku": "NEW-555", "name": "New Product 555", "retrain": True})
    assert r.status_code == 201, r.text
    run_worker_jobs(("train",))
    assert api.get("/ai/status").json()["model"]["version"] >= 2


def test_08_manual_stock_and_ledger_integrity(company_a, catalog):
    _, api = company_a
    pid = catalog["ids"]["BOX-004"]
    assert api.post("/stock/transactions", json={"product_id": pid, "txn_type": "in", "quantity": 10}).status_code == 201
    r = api.post("/stock/transactions", json={"product_id": pid, "txn_type": "out", "quantity": 25})
    assert r.status_code == 400 and "Insufficient" in r.json()["detail"]
    t = api.post("/stock/transactions", json={"product_id": pid, "txn_type": "out", "quantity": 4}).json()
    assert t["previous_stock"] == 10 and t["new_stock"] == 6
    r = api.post("/stock/transactions", json={"product_id": pid, "txn_type": "adjustment", "quantity": -1})
    assert r.status_code == 400  # remarks required
    adj = api.post("/stock/transactions", json={"product_id": pid, "txn_type": "adjustment", "quantity": -1,
                                                "remarks": "Damaged in storage"}).json()
    assert adj["new_stock"] == 5
    rev = api.post(f"/stock/transactions/{t['id']}/reverse", json={"remarks": "Wrong entry"}).json()
    assert rev["new_stock"] == 9
    assert api.post(f"/stock/transactions/{t['id']}/reverse", json={"remarks": "again"}).status_code == 409
    # database refuses to modify history
    with system_session() as db:
        with pytest.raises(Exception):
            db.execute(text("UPDATE stock_transactions SET quantity = 999 WHERE id = :i"), {"i": t["id"]})
            db.commit()


def test_08_concurrent_stock_updates_are_consistent(company_a, catalog):
    from concurrent.futures import ThreadPoolExecutor
    _, api = company_a
    pid = catalog["ids"]["TILE-001"]
    start = api.get(f"/products/{pid}").json()["stock"]

    def post(_):
        return api.post("/stock/transactions", json={"product_id": pid, "txn_type": "in", "quantity": 1}).status_code

    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(post, range(20)))
    assert codes.count(201) == 20
    assert api.get(f"/products/{pid}").json()["stock"] == start + 20


def test_11_qr_identifies_product(company_a, catalog):
    _, api = company_a
    pid = catalog["ids"]["TILE-001"]
    p = api.get(f"/products/{pid}").json()
    payload = p["qr"]["payload"]
    png = api.get(f"/products/{pid}/qr.png")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.imdecode(np.frombuffer(png.content, np.uint8), cv2.IMREAD_COLOR))
    assert decoded == payload
    r = api.post("/stock/scan", json={"code": payload, "txn_type": "in", "quantity": 2, "symbology": "qr"})
    assert r.status_code == 201 and r.json()["product"]["sku"] == "TILE-001"
    assert api.post("/stock/scan", json={"code": "SSQR:nope", "txn_type": "in"}).status_code == 404
    # regenerate requires password; old code stops working
    assert api.post(f"/products/{pid}/qr/regenerate", json={"password": "wrong", "reason": "label damaged"}).status_code == 403
    new = api.post(f"/products/{pid}/qr/regenerate", json={"password": "Company#123", "reason": "label damaged"}).json()
    assert new["qr"]["payload"] != payload and new["qr"]["version"] == 2
    assert api.post("/stock/scan", json={"code": payload, "txn_type": "in"}).status_code == 404


def test_12_13_reports_filter_and_export(company_a, catalog):
    _, api = company_a
    kinds = [r["key"] for r in api.get("/reports").json()]
    assert len(kinds) == 12
    for k in kinds:
        r = api.get(f"/reports/{k}")
        assert r.status_code == 200, (k, r.text)
    r = api.get("/reports/stock_in", params={"sku": "TILE-001"}).json()
    assert r["total"] >= 1 and all(row["sku"] == "TILE-001" for row in r["rows"])
    r = api.get("/reports/stock_in", params={"date_from": "2000-01-01", "date_to": "2000-01-02"}).json()
    assert r["total"] == 0
    r = api.get("/reports/stock_out", params={"q": "BOX-004", "sort": "quantity", "desc": "false"}).json()
    assert r["total"] >= 1
    x = api.get("/reports/current_stock/export", params={"format": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    p = api.get("/reports/identification/export", params={"format": "pdf"})
    assert p.status_code == 200 and p.content[:4] == b"%PDF"


def test_15_tenant_isolation(company_a, company_b, catalog):
    _, a = company_a
    _, b = company_b
    pid = catalog["ids"]["TILE-001"]
    assert b.get("/products").json()["total"] == 0
    assert b.get(f"/products/{pid}").status_code == 404
    assert b.post("/stock/transactions", json={"product_id": pid, "txn_type": "in", "quantity": 1}).status_code == 404
    assert b.get("/stock/transactions").json()["total"] == 0
    assert b.get("/cameras").json() == []
    img = a.get(f"/products/{pid}").json()["image_url"]
    assert a.get(img.replace("/api/v1", "")).status_code == 200
    assert b.get(img.replace("/api/v1", "")).status_code == 404
    # database-level: even raw SQL in company B's context cannot see company A rows
    db = SessionLocal()
    try:
        set_tenant_context(db, company_b[0]["id"], False)
        assert db.execute(text("select count(*) from products")).scalar() == 0
        assert db.execute(text("select count(*) from stock_transactions")).scalar() == 0
        with pytest.raises(Exception):
            db.execute(text("insert into categories (id, tenant_id, name, created_at, updated_at) values "
                            "(gen_random_uuid(), :t, 'hack', now(), now())"), {"t": company_a[0]["id"]})
            db.commit()
    finally:
        db.close()
    # company admin cannot use platform APIs
    assert b.get("/platform/tenants").status_code == 403


def test_16_ai_provider_switch_without_touching_business_data(root, company_a, catalog):
    _, api = company_a
    provs = root.get("/technology/providers").json()
    yolo = next(p for p in provs if p["key"] == "yolo")
    stock_before = api.get("/stock/balances").json()
    products_before = api.get("/products").json()["total"]
    r = root.post(f"/technology/providers/{yolo['id']}/make-default")
    assert r.status_code == 200, r.text
    assert api.get("/ai/status").json()["provider"]["key"] == "yolo"
    assert api.get("/stock/balances").json() == stock_before
    assert api.get("/products").json()["total"] == products_before
    api.post("/ai/train", json={})
    run_worker_jobs(("train",))
    st = api.get("/ai/status").json()
    assert st["model"] and st["model"]["version"] == 1  # versions are per provider
    img, _ = view(product_design(22), 8123)
    res = api.post("/ai/identify", files={"file": ("q.jpg", jpeg(img), "image/jpeg")}).json()
    assert res["candidates"][0]["sku"] == "TILE-002"
    # unconfigured cloud provider cannot become default
    gv = next(p for p in provs if p["key"] == "google_vision")
    assert root.post(f"/technology/providers/{gv['id']}/make-default").status_code == 400
    # roll back to OpenCV
    ocv = next(p for p in provs if p["key"] == "opencv_local")
    assert root.post(f"/technology/providers/{ocv['id']}/make-default").status_code == 200
    assert api.get("/ai/status").json()["model"]["version"] >= 2  # old OpenCV model still active


def test_17_failed_training_is_reported_and_retryable(company_b):
    _, b = company_b
    assert b.post("/ai/train", json={}).status_code == 400  # no images -> clear error
    cat = b.post("/categories", json={"name": "Misc"}).json()
    p = b.post("/products", json={"sku": "B-1", "name": "B one", "category_id": cat["id"]}).json()
    b.post(f"/products/{p['id']}/images", files=[("files", ("a.jpg", jpeg(product_design(5)), "image/jpeg"))])
    job = b.post("/ai/train", json={"product_id": p["id"]}).json()
    # simulate storage failure: remove the image file
    import os
    from app.core.config import get_settings
    from app.adapters.storage.factory import get_storage
    key = b.get(f"/products/{p['id']}").json()["images"][0]["url"].replace("/api/v1/files/", "")
    os.remove(os.path.join(get_settings().storage_dir, key))
    run_worker_jobs(("train",))
    j = b.get(f"/ai/jobs/{job['id']}").json()
    assert j["status"] == "failed" and j["error"]
    assert b.get(f"/products/{p['id']}").json()["training_status"] == "failed"
    get_storage().put(key, jpeg(product_design(5)))
    retry = b.post(f"/ai/jobs/{job['id']}/retry").json()
    run_worker_jobs(("train",))
    assert b.get(f"/ai/jobs/{retry['id']}").json()["status"] == "completed"


def test_18_critical_actions_logged(company_a):
    _, api = company_a
    actions = {a["action"] for a in api.get("/company/audit-logs", params={"page_size": 200}).json()["items"]}
    for needed in ["product.created", "product.images_added", "ai.training_requested", "stock.in", "stock.out",
                   "stock.reversed", "product.qr_regenerated", "capture.started", "camera.created", "report.exported"]:
        assert needed in actions, needed


def test_security_camera_password_never_returned(company_a):
    _, api = company_a
    r = api.post("/cameras", json={"name": "Yard CCTV", "device_type": "cctv", "connection_type": "rtsp",
                                   "ip_address": "192.168.1.64", "port": 554, "rtsp_path": "/Streaming/Channels/101",
                                   "username": "admin", "password": "S3cret!pw"})
    assert r.status_code == 201
    assert "S3cret" not in r.text and r.json()["has_credentials"] is True
    for url in ["/cameras", f"/cameras/{r.json()['id']}", "/devices"]:
        assert "S3cret" not in api.get(url).text
    with system_session() as db:
        raw = db.execute(text("select password_encrypted from camera_credentials")).scalars().all()
        assert raw and all("S3cret" not in (x or "") for x in raw)
    bad = api.post("/cameras", json={"name": "x", "device_type": "ip", "connection_type": "rtsp",
                                     "rtsp_path": "rtsp://admin:pw@1.2.3.4/stream"})
    assert bad.status_code == 422


def test_roles_and_permissions(client, company_a):
    from tests.conftest import login
    _, admin = company_a
    roles = admin.get("/roles").json()
    viewer = next(r for r in roles if r["name"] == "Viewer")
    r = admin.post("/users", json={"full_name": "View Only", "email": "viewer@example.com", "username": "viewer1",
                                   "password": "Viewer#123", "role_ids": [viewer["id"]]})
    assert r.status_code == 201, r.text
    v = login(client, "viewer1", "Viewer#123")
    assert v.get("/products").status_code == 200
    assert v.post("/categories", json={"name": "Nope"}).status_code == 403
    assert v.post("/stock/transactions", json={"product_id": str(uuid.uuid4()), "txn_type": "in", "quantity": 1}).status_code == 403
    assert v.get("/users").status_code == 200 and v.post("/roles", json={"name": "x"}).status_code == 403


def test_plan_limits_enforced(root, company_b):
    t, b = company_b
    root.put(f"/platform/tenants/{t['id']}/subscription", json={"max_products": 1, "max_cameras": 0, "max_users": 5})
    assert b.post("/products", json={"sku": "B-2", "name": "B two"}).status_code == 402
    assert b.post("/cameras", json={"name": "c", "device_type": "webcam", "connection_type": "browser"}).status_code == 402


def test_suspended_company_cannot_sign_in(client, root, company_b):
    t, b = company_b
    root.post(f"/platform/tenants/{t['id']}/status", params={"status": "suspended"})
    assert b.get("/products").status_code == 403
    r = client.post("/api/v1/auth/login", json={"login": "beta_admin", "password": "Company#123"})
    assert r.status_code == 403
    root.post(f"/platform/tenants/{t['id']}/status", params={"status": "active"})
    client.cookies.clear()


def test_dashboard_uses_real_data(company_a):
    _, api = company_a
    d = api.get("/dashboard").json()
    c = d["cards"]
    assert c["total_products"] == api.get("/products").json()["total"]
    assert c["total_cameras"] == len(api.get("/cameras").json())
    assert c["identified_objects"] >= 2 and c["today_transactions"] >= 1
    assert len(d["stock_flow"]) == 14


def test_laptop_scan_station_counts_each_presentation_once(company_a, catalog):
    _, api = company_a
    cam = api.post("/cameras", json={"name": "Counter laptop", "device_type": "webcam", "connection_type": "browser",
                                     "location": "Counter", "capture_mode": "scan_station", "process_fps": 5}).json()
    assert cam["capture_mode"] == "scan_station"
    r = api.put(f"/cameras/{cam['id']}/rules", json={"min_detection_seconds": 0, "min_frames": 2, "scan_cooldown_seconds": 0})
    assert r.json()["capture_mode"] == "scan_station"  # editing rules keeps the mode
    api.post(f"/capture/cameras/{cam['id']}/start")

    def qty(sku):
        return api.get("/stock/balances", params={"q": sku}).json()["items"][0]["quantity"]

    def held(seed, n):  # product held up to the laptop camera, wobbling slightly
        d = product_design(seed)
        return [view(d, 500 + i, angle=3 - i, scale=0.9, bg_size=(640, 480), at=(110 + 3 * i, 70), bg_seed=5, gain=1.0)[0]
                for i in range(n)]
    desk = background(5, (640, 480))
    a0, b0 = qty("TILE-001"), qty("TILE-002")
    _stream(api, cam["id"], [desk] * 3 + held(11, 5) + [desk] * 4 + held(11, 5) + [desk] * 4 + held(22, 5) + [desk] * 4)
    assert (qty("TILE-001") - a0, qty("TILE-002") - b0) == (2, 1)
    live = api.get(f"/capture/cameras/{cam['id']}/live").json()["live"]
    assert live["results"][0]["scan_state"] == "waiting"
    # operator flips the tile switch to Stock Out
    assert api.put(f"/capture/cameras/{cam['id']}/movement", json={"movement": "out"}).status_code == 200
    _stream(api, cam["id"], held(11, 5) + [desk] * 4)
    assert qty("TILE-001") - a0 == 1
    api.post(f"/capture/cameras/{cam['id']}/stop")


def test_low_stock_alert_emails_company_admins_once(company_a):
    from app.adapters.notifications.base import ConsoleNotifier
    _, api = company_a
    p = api.post("/products", json={"sku": "LOW-001", "name": "Grout 5kg", "reorder_level": 5}).json()
    api.post("/stock/transactions", json={"product_id": p["id"], "txn_type": "in", "quantity": 8})
    run_worker_jobs(("notify",))
    before = len(ConsoleNotifier.outbox)
    api.post("/stock/transactions", json={"product_id": p["id"], "txn_type": "out", "quantity": 4})  # 8 -> 4: crosses level
    api.post("/stock/transactions", json={"product_id": p["id"], "txn_type": "out", "quantity": 1})  # 4 -> 3: already low
    assert run_worker_jobs(("notify",)) == 1
    mails = ConsoleNotifier.outbox[before:]
    assert len(mails) == 1 and "LOW-001" in mails[0]["subject"] and mails[0]["to"] == "alpha_admin@example.com"
    # can be switched off
    api.put("/ai/stock-rules", json={"low_stock_alerts": False})
    api.post("/stock/transactions", json={"product_id": p["id"], "txn_type": "in", "quantity": 10})
    api.post("/stock/transactions", json={"product_id": p["id"], "txn_type": "out", "quantity": 10})
    assert run_worker_jobs(("notify",)) == 0
    api.put("/ai/stock-rules", json={"low_stock_alerts": True})


def test_cloud_dataset_export(company_a, catalog):
    import io
    import json
    import zipfile
    _, api = company_a
    r = api.get("/ai/datasets/export", params={"target": "aws_rekognition", "bucket": "my-bucket", "prefix": "shop1"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "output.manifest" in names and "README.txt" in names
    assert any(n.startswith("images/TILE-001/") for n in names)
    lines = [json.loads(x) for x in z.read("output.manifest").decode().splitlines()]
    assert all(x["source-ref"].startswith("s3://my-bucket/shop1/images/") for x in lines)
    assert {x["sku-metadata"]["class-name"] for x in lines} >= set(catalog["ids"])
    r = api.get("/ai/datasets/export", params={"target": "google_vision", "bucket": "gs://my-bucket", "product_set_id": "shop1"})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    rows = z.read("product_search_import.csv").decode().splitlines()
    assert rows and all(x.startswith("gs://my-bucket/stocksense-dataset/images/") and ",shop1," in x for x in rows)
    assert api.get("/ai/datasets/export", params={"target": "aws_rekognition", "bucket": "Bad Bucket!"}).status_code == 422


def test_auth_flows(client, company_a):
    from app.adapters.notifications.base import ConsoleNotifier
    r = client.post("/api/v1/auth/login", json={"login": "alpha_admin", "password": "nope"})
    assert r.status_code == 401
    r = client.post("/api/v1/auth/forgot-password", json={"email": "alpha_admin@example.com"})
    assert r.status_code == 200
    link = ConsoleNotifier.outbox[-1]["body"].split("token=")[1].split()[0]
    assert client.post("/api/v1/auth/reset-password", json={"token": link, "new_password": "short"}).status_code in (400, 422)
    assert client.post("/api/v1/auth/reset-password", json={"token": link, "new_password": "Company#123"}).status_code == 200
    assert client.post("/api/v1/auth/reset-password", json={"token": link, "new_password": "Company#123"}).status_code == 400
    client.cookies.clear()
