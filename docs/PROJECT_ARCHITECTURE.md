# Project Architecture

## Principles
* **Business logic never imports a concrete provider.** Products, stock, dashboard and reports call
  interfaces (`AIProvider`, `StorageProvider`, `CameraConnector`, `NotificationProvider`). Concrete
  adapters are chosen by configuration (database-backed admin settings for AI; environment variables
  for infrastructure).
* **Tenant isolation in the database**, not only in code: PostgreSQL row-level security (RLS).
* **Video/AI work never runs in the web request path.** The API only accepts frames and queues them;
  the worker does detection, identification, tracking and stock posting.
* **Immutable stock ledger.** Stock changes are appended; a database trigger rejects UPDATE/DELETE.
* **Versioned API** (`/api/v1`) and **versioned schema** (Alembic migrations).

## Components

```
 Browser / phone (React SPA) ──HTTPS──► API (FastAPI) ──► PostgreSQL (RLS)
        │  frames (browser cams)          │  jobs table (queue)   ▲
        ▼                                 ▼                       │
   /capture/.../frame ──────────► Worker process ─────────────────┘
                                   ├─ training loop  (build model versions)
                                   ├─ frame loop     (browser / phone / gateway frames)
                                   └─ stream supervisor → one reader thread per RTSP/ONVIF/HTTP camera
 On-site Device Gateway ──HTTPS frames──► /gateway/cameras/{id}/frame
```

## Backend modules (`backend/app`)

| Module | File(s) | Responsibility |
|---|---|---|
| A Frontend | `frontend/src` | SPA, routing, permission-aware menus |
| B Backend API | `main.py`, `modules/*` | REST endpoints, validation, authorization |
| C Database | `models/`, `alembic/`, `db/` | Entities, migrations, RLS context |
| D Authentication | `modules/auth.py`, `core/security.py`, `core/deps.py` | Login, JWT cookie, reset, lockout |
| E/F AI detection & classification | `ai/base.py`, `ai/providers/*` | Provider interface and adapters |
| G Model training | `services/training.py` | Training jobs → model versions |
| H Camera management | `modules/devices.py`, `adapters/cameras/*` | Cameras, credentials, areas, tests |
| I Device management | `modules/devices.py` | Scanners, gateways, discovery, tokens |
| J Stock engine | `services/stock.py`, `services/counting.py` | Ledger, rules, tracking, duplicate prevention |
| K QR / barcode | `services/qr.py`, `modules/stock.py` (`/scan`) | QR generation, scanner entries |
| L Reporting | `modules/reports.py` | 12 reports, Excel/PDF |
| M Tenant management | `modules/platform.py`, `core/limits.py` | Companies, plans, limits |
| N Notifications | `adapters/notifications` | Console / SMTP |
| O Background processing | `services/jobs.py`, `worker/main.py` | Queue, retries, stream readers |

## Identification pipeline (per frame, in the worker)
1. Frame arrives (pulled from RTSP or pushed by browser/phone/gateway).
2. `provider.detect_objects(frame, stream_state)` → candidate boxes (motion and/or YOLO).
3. QR codes in the frame are decoded and matched to products (confidence 1.0).
4. Each crop → `provider.identify_product(crop)` → product + confidence.
5. `CameraCounter.update()` assigns track IDs, applies ignore/counting zones, entry/exit lines,
   minimum duration/frames, identity voting across frames and per-product cooldown.
6. Events: `count` → stock transaction (DB transaction with row lock); `review` → Manual Review;
   `unknown` → Unknown Objects with image. Tracking events are stored for audit.
7. Live overlay results are published for the UI.

## Provider switching
Super Admin → Technology Configuration → Make default. The server validates installation, required
configuration and a live test before switching, records history (rollback possible) and never
touches products, images, stock or users. Local-index providers need one training run per company
(old model versions remain for rollback).

## Scaling
* Run several API containers behind a load balancer (stateless; JWT cookie).
* Training worker can scale horizontally (`FOR UPDATE SKIP LOCKED`).
* Frame/stream processing keeps per-camera tracking state in memory, so cameras are sharded:
  `WORKER_SHARD_COUNT` / `WORKER_SHARD_INDEX` assign each camera (`hashtext(camera_id) mod N`) to exactly one
  worker, for both pulled streams and pushed frame jobs. `WORKER_ROLES` (train, frames, streams) splits duties.
  One CPU worker handles roughly 4–8
  cameras at 2 AI frames/sec with OpenCV, fewer with YOLO on CPU; use a GPU for many cameras.
* Storage can move to S3 (`STORAGE_PROVIDER=s3`).
