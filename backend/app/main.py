"""StockSense AI - API entrypoint."""
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

import app.db.rls  # noqa: F401  (registers tenant-context listener)
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import system_session, engine
from app.models import User
from app.modules import auth, platform, users, catalog, stock, devices, ai_training, capture, reports, dashboard, settings as settings_mod

log = logging.getLogger("stocksense")
s = get_settings()

app = FastAPI(title=s.app_name, version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

for m in (auth, platform, users, catalog, stock, devices, ai_training, capture, reports, dashboard, settings_mod):
    app.include_router(m.router, prefix=s.api_prefix)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=()")
    if s.cookie_secure:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred. It has been logged."})


@app.get("/api/health")
def health():
    with engine.connect() as c:
        c.execute(text("select 1"))
    from app.ai.registry import YOLO_AVAILABLE
    return {"status": "ok", "yolo_available": YOLO_AVAILABLE}


@app.on_event("startup")
def bootstrap():
    if s.environment == "production" and (s.secret_key in ("dev-only-change-me", "CHANGE_ME") or len(s.secret_key) < 32
                                           or not s.encryption_key or s.encryption_key == "CHANGE_ME"):
        raise RuntimeError("Set a random SECRET_KEY (32+ characters) and ENCRYPTION_KEY in production (see backend/.env.example)")
    from app.ai.registry import seed_providers, BOOTSTRAP_LOCK
    with system_session() as db:
        seed_providers(db)
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": BOOTSTRAP_LOCK})
        if s.bootstrap_super_admin_password and not db.scalar(select(User).where(User.is_super_admin.is_(True))):
            db.add(User(email=s.bootstrap_super_admin_email.lower(), username="superadmin", full_name="Platform Super Admin",
                        password_hash=hash_password(s.bootstrap_super_admin_password), is_super_admin=True))
            db.commit()
            log.warning("Created bootstrap super admin %s", s.bootstrap_super_admin_email)
