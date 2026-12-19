# Database Schema

PostgreSQL 16, managed with Alembic (`backend/alembic/versions`). All primary keys are UUIDs.
Timestamps are `timestamptz` (UTC). Never edit tables by hand; add a new migration.

## Tenant isolation
Every company-owned table has `tenant_id → tenants.id` and a row-level-security policy:
```
USING / WITH CHECK (current_setting('app.is_super') = 'on' OR tenant_id::text = current_setting('app.tenant_id'))
```
RLS is `FORCE`d, so it also applies to the table owner. The API sets `app.tenant_id` for every
transaction from the signed-in user (see `app/db/rls.py`). Unauthenticated sessions see nothing.
Tests verify that raw SQL in company B's context cannot read or insert company A rows.

## Tables

| Area | Table | Notes |
|---|---|---|
| SaaS | `tenants` | Companies. Soft delete + status (active/suspended) |
| | `subscriptions` | Plan, status, max products/cameras/users, dates (1 per tenant) |
| Identity | `users` | bcrypt hash, token_version (forces sign-out), lockout fields; `tenant_id` NULL = super admin |
| | `password_reset_tokens` | SHA-256 of token, 1-hour expiry, single use |
| | `permissions` | Catalogue (codes live in `core/permissions.py`) |
| | `roles`, `user_roles` | Per-tenant roles with permission code lists |
| Catalogue | `categories`, `subcategories` | Unique name per tenant (case-insensitive, among non-deleted) |
| | `products` | Unique SKU per tenant; soft delete; training_status; reorder level |
| | `product_images` | Storage keys + SHA-256 (duplicate prevention per product) |
| | `qr_codes` | Opaque payload `SSQR:<SKU>:<random>`, versioned; old versions revoked |
| | `barcode_records` | Every scanner entry (resolved or not) |
| AI | `ai_providers` | Technology registry for all categories; secrets Fernet-encrypted |
| | `provider_config_history` | Snapshots for rollback |
| | `ai_models` | Model versions per tenant + provider; metrics; artifact key |
| | `product_training_jobs` | pending → processing → completed/failed, error, attempts |
| | `product_embeddings` | Reserved for per-image vector indexes (pgvector migration path) |
| Devices | `devices` | Any device (camera, scanner, gateway); code e.g. CAM-0001; meta (token hash, live status) |
| | `cameras` | Stream settings per camera device; camera-wise rule overrides |
| | `camera_credentials` | Username/password encrypted at rest; deleted with the camera |
| | `camera_areas` | counting_zone / ignore_zone / entry_line / exit_line, normalised points, lock/enable |
| | `device_connections` | Connection/test events (Device Connection report) |
| Detection | `object_detections` | Counted, review and unknown events with image, confidence, provider, model version, operator feedback |
| | `object_tracking_events` | Track created / crossed / suppressed (cooldown) / lost |
| | `unknown_objects` | Review queue: new / assigned / trained / ignored |
| | `pending_reviews` | Uncertain stock movements awaiting approval |
| Stock | `stock_balances` | One row per product; locked `FOR UPDATE` when posting |
| | `stock_transactions` | **Append-only ledger**: number, type, signed qty, previous/new stock, camera, user, reference, remarks, reverses_id. Trigger blocks UPDATE/DELETE |
| | `stock_rules` | Tenant stock calculation rules (JSON) |
| Platform | `jobs` | Work queue (training, frames) with retries/backoff |
| | `audit_logs` | Who did what, when, from which IP |
| | `system_settings` | Key/value (platform or tenant), e.g. worker heartbeat |
| | `reports` | Saved report definitions |

## Integrity rules
* Stock is changed **only** by `services/stock.post_transaction()` inside one DB transaction:
  lock balance row → validate → insert ledger row → update balance.
* Negative stock is refused unless the tenant rule `allow_negative_stock` is on (corrections excepted).
* Corrections are new `adjustment` rows with `reverses_id`; a transaction can be reversed once.
* Deleting a product/camera/user is a soft delete; history keeps its foreign keys.

## Migrations
```
alembic revision --autogenerate -m "describe change"   # review the file!
alembic upgrade head
```
Rules: additive changes only (new columns nullable or with defaults); never drop/rename a column in
the same release that stops using it.

## Backup & restore
`scripts/backup.sh` (pg_dump custom format + uploaded files, 30-day retention) and
`scripts/restore.sh` (asks for confirmation). Keep the `ENCRYPTION_KEY` with the backups; without it
encrypted camera passwords and provider keys cannot be read. Test a restore monthly.
