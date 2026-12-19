from contextlib import contextmanager
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.core.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def set_tenant_context(db: Session, tenant_id: str | None, is_super: bool) -> None:
    """Sets Postgres session variables used by row-level-security policies.
    Applied with set_config(..., is_local=false) and re-applied after every commit
    via the after_begin listener in app.db.rls."""
    db.info["tenant_id"] = tenant_id or ""
    db.info["is_super"] = "on" if is_super else "off"
    db.execute(text("select set_config('app.tenant_id', :t, false), set_config('app.is_super', :s, false)"),
               {"t": db.info["tenant_id"], "s": db.info["is_super"]})


@contextmanager
def system_session():
    """Session for trusted background jobs; bypasses tenant RLS (super context)."""
    db = SessionLocal()
    try:
        set_tenant_context(db, None, True)
        yield db
    finally:
        db.close()
