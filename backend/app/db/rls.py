"""Re-apply tenant context on every new transaction so a pooled connection never
leaks another tenant's context."""
from sqlalchemy import event, text
from sqlalchemy.orm import Session


@event.listens_for(Session, "after_begin")
def _apply_tenant(session, transaction, connection):
    if "is_super" in session.info:
        connection.execute(text("select set_config('app.tenant_id', :t, false), set_config('app.is_super', :s, false)"),
                           {"t": session.info.get("tenant_id", ""), "s": session.info.get("is_super", "off")})
    else:
        # default deny: no tenant, not super
        connection.execute(text("select set_config('app.tenant_id', '', false), set_config('app.is_super', 'off', false)"))
