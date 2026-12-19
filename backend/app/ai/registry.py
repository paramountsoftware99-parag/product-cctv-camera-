"""Provider registry + per-tenant model cache. The only place that knows concrete providers."""
from __future__ import annotations

import json
import threading

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ai.base import AIProvider
from app.ai.providers.opencv_local import OpenCVLocalProvider
from app.ai.providers.google_vision import GoogleVisionProvider
from app.ai.providers.aws_rekognition import AWSRekognitionProvider
from app.core.security import decrypt_secret
from app.models import AIProviderConfig, AIModel

AI_PROVIDERS: dict[str, type[AIProvider]] = {
    OpenCVLocalProvider.key: OpenCVLocalProvider,
    GoogleVisionProvider.key: GoogleVisionProvider,
    AWSRekognitionProvider.key: AWSRekognitionProvider,
}
try:  # YOLO is optional (needs ultralytics + torch)
    from app.ai.providers.yolo import YOLOProvider
    AI_PROVIDERS[YOLOProvider.key] = YOLOProvider
    import importlib.util as _ilu
    YOLO_AVAILABLE = _ilu.find_spec("ultralytics") is not None
except Exception:  # noqa: BLE001
    YOLO_AVAILABLE = False

# Non-AI technology categories shown on the Technology Configuration page.
# status: implemented | requires_credentials | env_configured | pending
OTHER_PROVIDERS = {
    "database": [("postgresql", "PostgreSQL 16 (SQLAlchemy + Alembic)", "implemented")],
    "storage": [("local", "Local disk storage", "implemented"), ("s3", "AWS S3 / S3-compatible", "requires_credentials")],
    "camera": [("rtsp_opencv", "RTSP / HTTP stream reader (OpenCV, worker)", "implemented"),
               ("onvif", "ONVIF WS-Discovery + RTSP", "implemented"),
               ("browser_media", "Browser camera (webcam / USB / mobile, HTTPS)", "implemented"),
               ("device_gateway", "Local Device Gateway (on-site agent)", "implemented")],
    "scanner": [("hid_wedge", "USB / Bluetooth HID scanner (keyboard wedge)", "implemented"),
                ("camera_qr", "Camera QR/Barcode decoding (OpenCV)", "implemented"),
                ("web_bluetooth", "Web Bluetooth GATT scanners", "pending")],
    "notification": [("console", "Console / server log (development)", "implemented"),
                     ("smtp", "SMTP e-mail", "requires_credentials")],
    "cloud": [("docker_compose", "Docker Compose (single server)", "implemented"),
              ("kubernetes", "Kubernetes", "pending")],
}


BOOTSTRAP_LOCK = 724501  # advisory lock: API workers and background workers start at the same time


def seed_providers(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": BOOTSTRAP_LOCK})
    existing = {(p.category, p.key) for p in db.scalars(select(AIProviderConfig))}
    for key, cls in AI_PROVIDERS.items():
        if ("ai", key) not in existing:
            enabled = key in ("opencv_local", "yolo")
            db.add(AIProviderConfig(category="ai", key=key, name=cls.name, is_enabled=enabled,
                                    is_default=(key == "opencv_local"),
                                    config={f["name"]: f["default"] for f in cls.config_schema() if "default" in f and f["type"] != "secret"},
                                    version="1"))
    for cat, items in OTHER_PROVIDERS.items():
        for i, (key, name, status) in enumerate(items):
            if (cat, key) not in existing:
                db.add(AIProviderConfig(category=cat, key=key, name=name, is_enabled=status == "implemented",
                                        is_default=i == 0, config={"implementation_status": status}, version="1"))
    db.commit()


def build_provider(cfg: AIProviderConfig) -> AIProvider:
    cls = AI_PROVIDERS.get(cfg.key)
    if not cls:
        raise RuntimeError(f"AI provider '{cfg.key}' is not installed on this server")
    secrets = json.loads(decrypt_secret(cfg.secrets_encrypted)) if cfg.secrets_encrypted else {}
    return cls(dict(cfg.config or {}), secrets)


def active_ai_config(db: Session) -> AIProviderConfig:
    cfg = db.scalar(select(AIProviderConfig).where(AIProviderConfig.category == "ai", AIProviderConfig.is_default.is_(True),
                                                   AIProviderConfig.is_enabled.is_(True)))
    if not cfg:
        raise RuntimeError("No default AI provider is enabled. Ask the platform administrator to configure one.")
    return cfg


class _ModelCache:
    """Caches loaded provider+index per (tenant, provider, model id, config timestamp)."""
    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[tuple, AIProvider] = {}

    def get(self, db: Session, tenant_id) -> tuple[AIProvider, AIModel | None]:
        from app.adapters.storage.factory import get_storage
        cfg = active_ai_config(db)
        model = db.scalar(select(AIModel).where(AIModel.tenant_id == tenant_id, AIModel.provider_key == cfg.key,
                                                AIModel.is_active.is_(True)))
        key = (str(tenant_id), cfg.key, str(model.id) if model else None, cfg.updated_at.isoformat() if cfg.updated_at else "")
        with self._lock:
            prov = self._items.get(key)
            if prov is None:
                prov = build_provider(cfg)
                prov.initialize()
                artifact = get_storage().get(model.artifact_key) if model and model.artifact_key else None
                prov.load_artifact(artifact, model.version if model else 0)
                # drop stale entries for this tenant
                for k in [k for k in self._items if k[0] == str(tenant_id)]:
                    del self._items[k]
                self._items[key] = prov
        return prov, model

    def clear(self):
        with self._lock:
            self._items.clear()


model_cache = _ModelCache()
