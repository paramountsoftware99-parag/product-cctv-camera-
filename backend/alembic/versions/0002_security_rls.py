"""Row-level security (tenant isolation), immutable stock ledger, sequences.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "subscriptions", "roles", "user_roles", "categories", "subcategories", "products", "product_images", "qr_codes",
    "barcode_records", "ai_models", "product_training_jobs", "product_embeddings", "devices", "cameras",
    "camera_credentials", "camera_areas", "device_connections", "object_detections", "object_tracking_events",
    "unknown_objects", "stock_balances", "stock_transactions", "pending_reviews", "stock_rules", "reports",
    # nullable tenant_id tables: rows with NULL tenant are platform rows visible to super admin only
    "users", "audit_logs", "jobs", "system_settings",
]

COND = "(current_setting('app.is_super', true) = 'on' OR tenant_id::text = current_setting('app.tenant_id', true))"


def upgrade():
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {COND} WITH CHECK {COND}")
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_self ON tenants USING (current_setting('app.is_super', true) = 'on' "
               "OR id::text = current_setting('app.tenant_id', true)) WITH CHECK (current_setting('app.is_super', true) = 'on')")

    # Append-only stock ledger
    op.execute("""
    CREATE OR REPLACE FUNCTION forbid_ledger_change() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION 'stock_transactions is append-only; post a correcting transaction instead';
    END; $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER stock_txn_immutable BEFORE UPDATE OR DELETE ON stock_transactions "
               "FOR EACH ROW EXECUTE FUNCTION forbid_ledger_change()")
    op.execute("CREATE SEQUENCE IF NOT EXISTS stock_txn_number_seq START 100001")
    op.execute("ALTER TABLE stock_transactions ALTER COLUMN number SET DEFAULT nextval('stock_txn_number_seq')")
    op.execute("CREATE SEQUENCE IF NOT EXISTS device_code_seq START 1")


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS stock_txn_immutable ON stock_transactions")
    op.execute("DROP FUNCTION IF EXISTS forbid_ledger_change()")
    for t in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_self ON tenants")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
