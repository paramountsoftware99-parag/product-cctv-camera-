"""StockSense AI - Device Gateway (on-site agent).

Runs on a PC / mini-PC / Raspberry Pi inside the shop or warehouse network, reads local
CCTV/IP/NVR/DVR RTSP streams and sends frames to the StockSense server over HTTPS. Use it
when the server (e.g. in the cloud) cannot reach your cameras directly.

    pip install opencv-python-headless requests
    python gateway.py --server https://your-stocksense-domain --token ssd_xxx

Cameras are configured in the web app (Device Management -> Add camera, connection type
"Through Device Gateway"). The gateway downloads that list every 30 s and streams only
cameras where monitoring is started. Credentials are fetched over HTTPS and kept in memory.
"""
import argparse
import logging
import os
import threading
import time

import cv2
import requests

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
log = logging.getLogger("gateway")


class CameraWorker(threading.Thread):
    def __init__(self, server, token, cam):
        super().__init__(daemon=True)
        self.server, self.token, self.cam = server, token, cam
        self.stop = threading.Event()

    def run(self):
        backoff = 2
        url = self.cam["stream_url"]
        while not self.stop.is_set():
            cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                log.warning("%s: cannot open stream, retry in %ss", self.cam["name"], backoff)
                self.stop.wait(backoff); backoff = min(backoff * 2, 60); continue
            log.info("%s: connected", self.cam["name"])
            backoff, last = 2, 0.0
            interval = 1.0 / max(float(self.cam.get("fps") or 2), 0.2)
            while not self.stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    log.warning("%s: stream lost", self.cam["name"]); break
                if time.time() - last < interval:
                    continue
                last = time.time()
                h, w = frame.shape[:2]
                if max(h, w) > 1280:
                    s = 1280 / max(h, w); frame = cv2.resize(frame, (int(w * s), int(h * s)))
                jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                try:
                    r = requests.post(f"{self.server}/api/v1/gateway/cameras/{self.cam['camera_id']}/frame",
                                      headers={"X-Device-Token": self.token}, files={"file": ("f.jpg", jpg, "image/jpeg")}, timeout=10)
                    if r.status_code == 409:
                        log.info("%s: monitoring stopped on server", self.cam["name"]); self.stop.set()
                    elif r.status_code >= 400:
                        log.warning("%s: server said %s %s", self.cam["name"], r.status_code, r.text[:200])
                except requests.RequestException as e:
                    log.warning("%s: upload failed: %s", self.cam["name"], e)
            cap.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True, help="e.g. https://stock.example.com")
    ap.add_argument("--token", default=os.environ.get("STOCKSENSE_GATEWAY_TOKEN"), help="Gateway token from Device Management")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not a.token:
        raise SystemExit("Provide --token or STOCKSENSE_GATEWAY_TOKEN")
    workers: dict[str, CameraWorker] = {}
    while True:
        try:
            cfg = requests.get(f"{a.server.rstrip('/')}/api/v1/gateway/config", headers={"X-Device-Token": a.token}, timeout=15).json()
            wanted = {c["camera_id"]: c for c in cfg.get("cameras", []) if c.get("monitoring") and c.get("stream_url")}
            for cid, c in wanted.items():
                if cid not in workers or not workers[cid].is_alive():
                    workers[cid] = CameraWorker(a.server.rstrip("/"), a.token, c); workers[cid].start()
            for cid in [k for k in workers if k not in wanted]:
                workers.pop(cid).stop.set()
        except Exception as e:  # noqa: BLE001
            log.warning("config refresh failed: %s", e)
        time.sleep(30)


if __name__ == "__main__":
    main()
