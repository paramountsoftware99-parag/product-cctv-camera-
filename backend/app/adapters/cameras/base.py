"""Camera connection providers. Each connection type has its own adapter so new camera
integrations can be added without touching capture, stock or reporting logic.

Connection types:
  rtsp           CCTV / IP / Wi-Fi cameras, NVR/DVR channels (server/worker pulls the stream)
  http_mjpeg     HTTP MJPEG streams
  http_snapshot  HTTP JPEG snapshot URL (polled)
  onvif          ONVIF device: stream URI resolved via ONVIF Media service, then RTSP
  browser        Webcam / USB / Android / iPhone camera opened in the browser (frames pushed)
  gateway        On-site Device Gateway agent pushes frames (cameras on a private LAN)
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import quote

import numpy as np

PULL_TYPES = {"rtsp", "http_mjpeg", "http_snapshot", "onvif"}
PUSH_TYPES = {"browser", "gateway", "mobile"}


@dataclass
class StreamTarget:
    connection_type: str
    ip: str | None
    port: int | None
    path: str | None
    username: str | None
    password: str | None
    onvif_port: int | None = None
    onvif_profile: str | None = None
    channel: int | None = None

    def redacted(self) -> str:
        return build_url(self, redact=True)


def build_url(t: StreamTarget, redact: bool = False) -> str:
    path = (t.path or "").strip()
    if path.startswith(("rtsp://", "http://", "https://")):
        url = path  # full URL supplied (credentials must be entered in the credential fields)
        if t.username and "@" not in url.split("://", 1)[1].split("/", 1)[0]:
            scheme, rest = url.split("://", 1)
            cred = f"{quote(t.username, safe='')}:{'****' if redact else quote(t.password or '', safe='')}@"
            url = f"{scheme}://{cred}{rest}"
        return url
    scheme = "rtsp" if t.connection_type in ("rtsp", "onvif") else "http"
    port = t.port or (554 if scheme == "rtsp" else 80)
    cred = ""
    if t.username:
        cred = f"{quote(t.username, safe='')}:{'****' if redact else quote(t.password or '', safe='')}@"
    if path and not path.startswith("/"):
        path = "/" + path
    return f"{scheme}://{cred}{t.ip}:{port}{path}"


class CameraConnector(ABC):
    @abstractmethod
    def open(self) -> None: ...
    @abstractmethod
    def read(self) -> np.ndarray | None: ...
    @abstractmethod
    def close(self) -> None: ...
