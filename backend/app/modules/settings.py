"""Company profile & settings, Technology Configuration (super admin), file serving, health."""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import select, func

from app.adapters.storage.factory import get_storage
from app.ai.registry import AI_PROVIDERS, OTHER_PROVIDERS, YOLO_AVAILABLE, build_provider, model_cache
from app.core.audit import audit
from app.core.deps import Ctx, require, require_super, authenticated
from app.core.security import encrypt_secret, decrypt_secret
from app.models import SystemSetting, Tenant, Subscription, AIProviderConfig, ProviderConfigHistory, AIModel, Product, Camera, User, AuditLog

router = APIRouter(tags=["settings"])


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    timezone: str = Field(default="UTC", max_length=64)


@router.get("/company")
def company(ctx: Ctx = Depends(require("settings.view"))):
    t = ctx.db.get(Tenant, ctx.tenant_id)
    sub = ctx.db.scalar(select(Subscription).where(Subscription.tenant_id == t.id))
    used = {
        "products": ctx.db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == t.id, Product.deleted_at.is_(None))),
        "cameras": ctx.db.scalar(select(func.count()).select_from(Camera).where(Camera.tenant_id == t.id, Camera.deleted_at.is_(None))),
        "users": ctx.db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id, User.deleted_at.is_(None))),
    }
    return {"id": str(t.id), "name": t.name, "slug": t.slug, "contact_email": t.contact_email, "contact_phone": t.contact_phone,
            "address": t.address, "timezone": t.timezone, "status": t.status,
            "subscription": {k: getattr(sub, k) for k in ("plan", "status", "max_products", "max_cameras", "max_users", "ends_on")} if sub else None,
            "usage": used}


@router.put("/company")
def update_company(body: CompanyIn, ctx: Ctx = Depends(require("settings.manage"))):
    from zoneinfo import ZoneInfo
    try:
        ZoneInfo(body.timezone)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Unknown time zone")
    from app.db.session import system_session
    with system_session() as sdb:  # tenants table is write-protected by RLS for non-super sessions
        t = sdb.get(Tenant, ctx.tenant_id)
        for k, v in body.model_dump().items():
            setattr(t, k, v)
        audit(sdb, ctx, "company.updated", "tenant", t.id)
        sdb.commit()
    return company(ctx)


@router.get("/company/audit-logs")
def company_audit(page: int = 1, page_size: int = 50, ctx: Ctx = Depends(require("settings.view"))):
    stmt = select(AuditLog).where(AuditLog.tenant_id == ctx.tenant_id).order_by(AuditLog.created_at.desc())
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.offset((page - 1) * page_size).limit(min(page_size, 200))).all()
    uids = {a.user_id for a in rows if a.user_id}
    names = {u.id: u.full_name for u in ctx.db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    return {"items": [{"id": str(a.id), "user": names.get(a.user_id), "action": a.action, "entity": a.entity,
                       "entity_id": a.entity_id, "details": a.details, "created_at": a.created_at} for a in rows],
            "total": total, "page": page, "page_size": page_size}


# ---------------------------------------------------------------- Technology configuration (super admin)
def _provider_out(p: AIProviderConfig) -> dict:
    cls = AI_PROVIDERS.get(p.key) if p.category == "ai" else None
    schema = cls.config_schema() if cls else []
    secret_names = [f["name"] for f in schema if f["type"] == "secret"]
    stored = json.loads(decrypt_secret(p.secrets_encrypted)) if p.secrets_encrypted else {}
    return {"id": str(p.id), "category": p.category, "key": p.key, "name": p.name, "is_enabled": p.is_enabled,
            "is_default": p.is_default, "config": p.config, "connection_status": p.connection_status,
            "status_message": p.status_message, "version": p.version, "last_tested_at": p.last_tested_at,
            "schema": schema, "secrets_set": {n: bool(stored.get(n)) for n in secret_names},
            "capabilities": cls.capabilities().__dict__ if cls else None,
            "implementation_status": ("not installed" if p.key == "yolo" and not YOLO_AVAILABLE else
                                      cls.status_label if cls else (p.config or {}).get("implementation_status", "implemented")),
            "installed": (p.key in AI_PROVIDERS) if p.category == "ai" else True}


def _snapshot(db, p: AIProviderConfig, action: str, user_id):
    db.add(ProviderConfigHistory(provider_id=p.id, action=action, user_id=user_id, secrets_encrypted=p.secrets_encrypted,
                                 snapshot={"config": p.config, "is_enabled": p.is_enabled, "is_default": p.is_default,
                                           "version": p.version}))


@router.get("/technology/worker-status")
def worker_status(ctx: Ctx = Depends(require_super())):
    """Background worker heartbeats (each worker/shard writes one every ~3 s)."""
    rows = ctx.db.scalars(select(SystemSetting).where(SystemSetting.tenant_id.is_(None),
                                                      SystemSetting.key.like("worker_heartbeat%"))).all()
    now = datetime.now(timezone.utc).timestamp()
    workers = []
    for r in rows:
        age = max(0.0, now - float(r.value.get("ts", 0)))
        workers.append({"key": r.key, "worker": r.value.get("worker"), "shard": r.value.get("shard", 0),
                        "shards": r.value.get("shards", 1), "roles": r.value.get("roles"),
                        "streams": r.value.get("streams", 0), "age_seconds": round(age, 1),
                        "status": "running" if age < 30 else "stopped"})
    if not workers:
        return {"status": "never_started", "age_seconds": None, "streams": 0, "workers": []}
    # only judge the current shard layout (ignore heartbeats left over from an older layout)
    layout = max(w["shards"] for w in workers if w["status"] == "running") if any(w["status"] == "running" for w in workers) else None
    current = [w for w in workers if layout is None or w["shards"] == layout]
    running = [w for w in current if w["status"] == "running"]
    status = "running" if running and len(running) == len(current) else ("degraded" if running else "stopped")
    return {"status": status, "age_seconds": min(w["age_seconds"] for w in current),
            "streams": sum(w["streams"] for w in running), "workers": sorted(current, key=lambda w: w["shard"])}


@router.get("/technology/providers")
def providers(ctx: Ctx = Depends(require_super())):
    rows = ctx.db.scalars(select(AIProviderConfig).order_by(AIProviderConfig.category, AIProviderConfig.name)).all()
    return [_provider_out(p) for p in rows]


class ProviderUpdate(BaseModel):
    config: dict = {}
    secrets: dict = {}  # write-only; empty string = keep
    is_enabled: bool | None = None


@router.put("/technology/providers/{pid}")
def update_provider(pid: uuid.UUID, body: ProviderUpdate, ctx: Ctx = Depends(require_super())):
    p = ctx.db.get(AIProviderConfig, pid)
    if not p:
        raise HTTPException(404, "Provider not found")
    _snapshot(ctx.db, p, "before_update", ctx.user.id)
    if p.category == "ai":
        cls = AI_PROVIDERS.get(p.key)
        allowed = {f["name"] for f in cls.config_schema()} if cls else set()
        cfg = {k: v for k, v in body.config.items() if k in allowed and not isinstance(v, (dict, list))}
        p.config = {**(p.config or {}), **cfg}
        if body.secrets:
            stored = json.loads(decrypt_secret(p.secrets_encrypted)) if p.secrets_encrypted else {}
            stored.update({k: v for k, v in body.secrets.items() if v and k in allowed})
            p.secrets_encrypted = encrypt_secret(json.dumps(stored))
    if body.is_enabled is not None:
        if not body.is_enabled and p.is_default:
            raise HTTPException(400, "Choose another default provider before disabling this one")
        p.is_enabled = body.is_enabled
    p.version = str(int(p.version or "1") + 1)
    p.connection_status = "untested"
    audit(ctx.db, ctx, "technology.provider_updated", "provider", p.id, key=p.key, config_keys=list(body.config),
          secrets_changed=list(k for k, v in body.secrets.items() if v))
    ctx.db.commit()
    model_cache.clear()
    return _provider_out(p)


@router.post("/technology/providers/{pid}/test")
def test_provider(pid: uuid.UUID, ctx: Ctx = Depends(require_super())):
    p = ctx.db.get(AIProviderConfig, pid)
    if not p:
        raise HTTPException(404, "Provider not found")
    if p.category == "ai":
        try:
            ok, msg = build_provider(p).get_provider_status()
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
    elif p.category == "storage":
        try:
            st = get_storage()
            st.put("_healthcheck/test.txt", b"ok")
            ok = st.get("_healthcheck/test.txt") == b"ok"
            msg = f"Active storage provider '{st.key}' read/write OK" if p.key == st.key else \
                  f"'{p.key}' is not the active storage provider (set STORAGE_PROVIDER in the server environment)"
            ok = ok and p.key == st.key
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
    elif p.category == "database":
        ctx.db.execute(select(1))
        ok, msg = True, "Database connection OK"
    else:
        status = (p.config or {}).get("implementation_status")
        ok = status == "implemented"
        msg = "Available" if ok else f"Status: {status}. See IMPLEMENTATION_STATUS.md"
    p.connection_status, p.status_message, p.last_tested_at = ("connected" if ok else "failed"), msg[:1000], datetime.now(timezone.utc)
    audit(ctx.db, ctx, "technology.provider_tested", "provider", p.id, ok=ok)
    ctx.db.commit()
    return _provider_out(p)


@router.post("/technology/providers/{pid}/make-default")
def make_default(pid: uuid.UUID, ctx: Ctx = Depends(require_super())):
    """Switch provider. Validates installation + configuration + live test. Existing products,
    images, stock history and users are untouched; companies must retrain to build an index
    for the new provider (old model versions are kept for rollback)."""
    p = ctx.db.get(AIProviderConfig, pid)
    if not p:
        raise HTTPException(404, "Provider not found")
    if p.category == "ai":
        if p.key not in AI_PROVIDERS:
            raise HTTPException(400, f"Provider '{p.key}' is not installed on this server")
        cls = AI_PROVIDERS[p.key]
        stored = json.loads(decrypt_secret(p.secrets_encrypted)) if p.secrets_encrypted else {}
        missing = [f["label"] for f in cls.config_schema() if f.get("required") and not (stored.get(f["name"]) or (p.config or {}).get(f["name"]))]
        if missing:
            raise HTTPException(400, f"Missing required configuration: {', '.join(missing)}")
        ok, msg = build_provider(p).get_provider_status()
        if not ok:
            raise HTTPException(400, f"Provider test failed: {msg}")
        if not cls.capabilities().identify_product:
            raise HTTPException(400, "This provider cannot identify products")
    elif (p.config or {}).get("implementation_status") != "implemented":
        raise HTTPException(400, "This provider is not available yet or is selected through server environment variables")
    current = ctx.db.scalar(select(AIProviderConfig).where(AIProviderConfig.category == p.category, AIProviderConfig.is_default.is_(True)))
    if current:
        _snapshot(ctx.db, current, "unset_default", ctx.user.id)
        current.is_default = False
    _snapshot(ctx.db, p, "set_default", ctx.user.id)
    p.is_default, p.is_enabled = True, True
    audit(ctx.db, ctx, "technology.default_changed", "provider", p.id, category=p.category, new=p.key,
          previous=current.key if current else None)
    ctx.db.commit()
    model_cache.clear()
    needs_retrain = p.category == "ai" and AI_PROVIDERS[p.key].capabilities().custom_training == "local_index"
    return {"provider": _provider_out(p), "previous": current.key if current else None,
            "message": "Default provider changed. " + ("Companies need to run training once to build an index for this provider." if needs_retrain else "")}


@router.get("/technology/providers/{pid}/history")
def provider_history(pid: uuid.UUID, ctx: Ctx = Depends(require_super())):
    rows = ctx.db.scalars(select(ProviderConfigHistory).where(ProviderConfigHistory.provider_id == pid)
                          .order_by(ProviderConfigHistory.created_at.desc()).limit(50)).all()
    return [{"id": str(h.id), "action": h.action, "snapshot": h.snapshot, "created_at": h.created_at} for h in rows]


@router.post("/technology/history/{hid}/rollback")
def rollback(hid: uuid.UUID, ctx: Ctx = Depends(require_super())):
    h = ctx.db.get(ProviderConfigHistory, hid)
    if not h:
        raise HTTPException(404, "History entry not found")
    p = ctx.db.get(AIProviderConfig, h.provider_id)
    _snapshot(ctx.db, p, "before_rollback", ctx.user.id)
    p.config = h.snapshot.get("config", p.config)
    p.secrets_encrypted = h.secrets_encrypted
    p.is_enabled = h.snapshot.get("is_enabled", p.is_enabled)
    if h.snapshot.get("is_default") and not p.is_default:
        for o in ctx.db.scalars(select(AIProviderConfig).where(AIProviderConfig.category == p.category)):
            o.is_default = o.id == p.id
    p.version = str(int(p.version or "1") + 1)
    audit(ctx.db, ctx, "technology.rollback", "provider", p.id, history=str(h.id))
    ctx.db.commit()
    model_cache.clear()
    return _provider_out(p)


# ---------------------------------------------------------------- files
@router.get("/files/{key:path}")
def files(key: str, ctx: Ctx = Depends(authenticated())):
    """Serves stored images only to users of the owning company (or super admins)."""
    if ".." in key or key.startswith("/"):
        raise HTTPException(400, "Invalid path")
    owner = key.split("/", 1)[0]
    if not ctx.p.is_super and owner != str(ctx.p.tenant_id):
        raise HTTPException(404, "File not found")
    st = get_storage()
    try:
        data = st.get(key)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "File not found")
    mt = "image/jpeg" if key.endswith(".jpg") else "application/octet-stream"
    return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=3600"})
