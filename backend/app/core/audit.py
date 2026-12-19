from typing import Any
from sqlalchemy.orm import Session
from app.models import AuditLog


def audit(db: Session, ctx_or_none, action: str, entity: str | None = None, entity_id: Any = None, **details) -> None:
    """Add an audit row to the current transaction (committed with the business change)."""
    tenant_id = user_id = ip = None
    if ctx_or_none is not None:
        p = ctx_or_none.p
        tenant_id, user_id, ip = p.tenant_id, p.user.id, p.ip
    if "tenant_id" in details:
        tenant_id = details.pop("tenant_id")
    db.add(AuditLog(tenant_id=tenant_id, user_id=user_id, action=action, entity=entity,
                    entity_id=str(entity_id) if entity_id is not None else None,
                    details={k: (str(v) if not isinstance(v, (int, float, bool, str, list, dict, type(None))) else v)
                             for k, v in details.items()}, ip_address=ip))
