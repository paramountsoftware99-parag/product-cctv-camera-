"""RTSP / HTTP MJPEG / HTTP snapshot connector built on OpenCV + FFmpeg."""
from __future__ import annotations

import os

import cv2
import httpx
import numpy as np

from .base import CameraConnector, StreamTarget, build_url

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


class OpenCVStream(CameraConnector):
    def __init__(self, target: StreamTarget, timeout_ms: int = 6000):
        self.target = target
        self.timeout_ms = timeout_ms
        self.cap = None

    def open(self):
        t = self.target
        if t.connection_type == "onvif":
            from .onvif import get_stream_uri
            uri = get_stream_uri(t.ip, t.onvif_port or 80, t.username, t.password, t.onvif_profile)
            t = StreamTarget("rtsp", t.ip, t.port, uri, t.username, t.password)
            self.target = t
        if t.connection_type == "http_snapshot":
            return
        self.cap = cv2.VideoCapture(build_url(t), cv2.CAP_FFMPEG,
                                    [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, self.timeout_ms, cv2.CAP_PROP_READ_TIMEOUT_MSEC, self.timeout_ms])
        if not self.cap.isOpened():
            raise ConnectionError(f"Could not open stream {t.redacted()}")
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def read(self) -> np.ndarray | None:
        if self.target.connection_type == "http_snapshot":
            url = build_url(self.target)
            r = httpx.get(url, timeout=self.timeout_ms / 1000)
            r.raise_for_status()
            return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
        ok, frame = self.cap.read()
        return frame if ok else None

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None


def grab_one(target: StreamTarget, timeout_ms: int = 6000) -> np.ndarray:
    c = OpenCVStream(target, timeout_ms)
    try:
        c.open()
        for _ in range(3):
            f = c.read()
            if f is not None:
                return f
        raise ConnectionError("Stream opened but returned no frames")
    finally:
        c.close()
