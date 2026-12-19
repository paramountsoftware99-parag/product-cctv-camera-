# StockSense AI: Product Identification & Smart Stock Management (multi-tenant SaaS)

StockSense AI recognises your products through cameras (CCTV, NVR/DVR channels, IP/Wi-Fi cameras,
USB cameras, laptop webcams, Android/iPhone cameras) and QR/barcode scanners, and keeps an
auditable stock ledger automatically. One installation can serve many companies, each fully isolated.

| Part | Technology | Folder |
|---|---|---|
| Web app (admin dashboard, mobile friendly) | React 19 + TypeScript + Vite + Tailwind | `frontend/` |
| API | Python 3.13 + FastAPI (versioned under `/api/v1`) | `backend/app` |
| Background worker (AI, video, training) | Python, PostgreSQL job queue | `backend/app/worker` |
| Database | PostgreSQL 16 + Alembic migrations + row-level security | `backend/alembic` |
| AI providers | OpenCV local, YOLO (Ultralytics), Google Vision, AWS Rekognition adapters | `backend/app/ai` |
| Device Gateway (on-site agent) | Python + OpenCV | `gateway/` |

## Run it on your own laptop (no programming)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and open it once.
2. Download this project (GitHub → Code → Download ZIP) and unzip it.
3. Double-click **START-STOCKSENSE.bat** (Windows) or **START-STOCKSENSE.command** (Mac).
   The first start takes 5–15 minutes. Your browser then opens http://localhost:8080, and your
   sign-in details are in **FIRST-LOGIN.txt** in the same folder.
4. Create a company, sign in as its admin, add product photos (*Train Object*), press *Train*, then
   *Start Capture → Use this laptop's camera → Start* and hold a product inside the box on screen.

Stop it with STOP-STOCKSENSE. Your data is kept between runs. On a Mac, if double-clicking is blocked,
right-click the file → Open, or run `bash START-STOCKSENSE.command` in Terminal.

## Quick start (development)

Prerequisites: Python 3.12+, Node 20+, PostgreSQL 16.

```bash
# 1. Database
sudo -u postgres psql -c "CREATE USER stock WITH PASSWORD 'stock_dev_pw' CREATEDB;" -c "CREATE DATABASE stockai OWNER stock;"

# 2. Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pip install ultralytics            # optional: enables the YOLO provider
cp .env.example .env               # then edit: use the development values at the top of DEPLOYMENT_GUIDE.md
alembic upgrade head
uvicorn app.main:app --port 8000   # API  -> http://localhost:8000/api/docs
python -m app.worker.main          # in a second terminal: AI / camera worker

# 3. Frontend
cd ../frontend && npm install && npm run dev   # -> http://localhost:5173
```

The first Super Admin is created on startup from `BOOTSTRAP_SUPER_ADMIN_EMAIL` /
`BOOTSTRAP_SUPER_ADMIN_PASSWORD`. Sign in with it, create a company (Super Admin → Companies),
then sign in as that company's admin.

## Production

`docker compose up -d --build` runs PostgreSQL, API, worker and web server. See
[docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md). HTTPS is required for browser/phone cameras.

## Tests

```bash
cd backend && . .venv/bin/activate
createdb -U stock stockai_test   # once
python -m pytest -q              # 41 tests: unit (counting engine, scan station, sharding) + end-to-end acceptance
```

## Documentation

| Document | Contents |
|---|---|
| [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | Modules, adapters, data flow, scaling |
| [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | Tables, keys, tenant isolation, backups |
| [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Endpoints (live docs at `/api/docs`) |
| [AI_INTEGRATION.md](docs/AI_INTEGRATION.md) | Providers, training, accuracy, adding a provider |
| [CAMERA_INTEGRATION.md](docs/CAMERA_INTEGRATION.md) | Camera types, RTSP paths, counting rules |
| [DEVICE_SETUP.md](docs/DEVICE_SETUP.md) | Step-by-step device setup for business users |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | Server setup, secrets, HTTPS, backups |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) | What is implemented, simulated or pending |
| [CHANGELOG.md](docs/CHANGELOG.md) | Version history |
