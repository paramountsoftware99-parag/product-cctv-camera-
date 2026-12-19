# Changelog

## 0.3.0 — 2026-12-19
- Laptop camera **scan station** mode: hold a product up to the camera, counted once per presentation;
  Stock In / Stock Out / Review switch and beep on the camera tile; "Use this laptop's camera" one-click setup.
- One-click start/stop for Windows (`START-STOCKSENSE.bat`) and Mac (`START-STOCKSENSE.command`) with Docker Desktop.
- Docker: API image no longer needs system packages unless YOLO is enabled (`WITH_YOLO`, default 0).
- Fixed: two API processes creating the first Super Admin at the same moment crashed the first start;
  the worker now waits for database migrations; production refuses placeholder keys.
- 41 automated tests.

## 0.2.0 — 2026-12-19
- Several background workers can share the cameras (`WORKER_SHARD_COUNT`, `WORKER_SHARD_INDEX`, `WORKER_ROLES`);
  Super Admin → Technology shows each worker's heartbeat.
- Export training images for Google Vision Product Search and AWS Rekognition Custom Labels, with import files and instructions.
- Low-stock email alerts when a product falls to its reorder level (Stock Calculation rule `low_stock_alerts`).
- 34 automated tests.

## 0.1.0 — 2026-12-19 (first release, phases 1–9 foundation)
- Multi-tenant platform: Super Admin, companies, subscriptions and limits, Company Admin, roles & permissions.
- PostgreSQL schema (34 tables) with Alembic migrations, row-level security for tenant isolation,
  append-only stock ledger enforced by a database trigger.
- Authentication: login, logout, forgot/reset/change password, lockout, rate limiting, audit log.
- Product management: gallery (4 per row, 120 per page, search, category/subcategory filters),
  Train Object (camera or upload, confirmation), product edit, categories/subcategories, automatic QR codes
  (preview, download, print, regenerate with password).
- AI: provider interface with OpenCV local and YOLO providers (implemented and tested), Google Vision
  and AWS Rekognition adapters (need credentials), background training with Pending/Processing/Completed/Failed, retry,
  model versions and accuracy.
- Live monitoring: multi-camera grid, browser/phone cameras, RTSP/ONVIF/MJPEG/snapshot cameras,
  tracking, line crossing, cooldown, zones, manual review, unknown objects gallery.
- Device management: cameras, NVR/DVR channels, encrypted credentials, network and ONVIF discovery,
  detection area editor, scanners, Device Gateway agent.
- Stock: current stock, transactions, manual/QR/barcode entry, adjustments, reviews.
- 12 reports with filters, Excel and PDF export, print.
- Technology configuration: test, enable/disable, default, history, rollback.
- Docker deployment, backup/restore scripts, 31 automated tests, documentation.
