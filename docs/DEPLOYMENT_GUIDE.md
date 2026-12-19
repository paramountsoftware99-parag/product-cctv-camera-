# Deployment Guide

## Development values (local machine only)

`backend/.env` for development:

```
ENVIRONMENT=development
DATABASE_URL=postgresql+psycopg://stock:stock_dev_pw@localhost:5432/stockai
SECRET_KEY=<any long random string>
COOKIE_SECURE=false
CORS_ORIGINS=http://localhost:5173
FRONTEND_URL=http://localhost:5173
STORAGE_PROVIDER=local
STORAGE_DIR=./data/uploads
MODEL_CACHE_DIR=./models_cache
NOTIFICATION_PROVIDER=console
BOOTSTRAP_SUPER_ADMIN_EMAIL=superadmin@example.local
BOOTSTRAP_SUPER_ADMIN_PASSWORD=<choose one>
```

In development, password-reset emails are printed in the API log (console notifier).

## Production (one server, Docker)

1. A Linux server (2 vCPU / 4 GB RAM minimum; 4 vCPU / 8 GB with YOLO and several cameras),
   Docker and Docker Compose installed, and a domain name pointing at the server.
2. Copy the project to the server.
3. Create `./.env` (next to `docker-compose.yml`) with `DB_PASSWORD=<strong password>`.
4. `cp backend/.env.example backend/.env` and fill every `CHANGE` value:
   - `DATABASE_URL` with the same DB password
   - `SECRET_KEY` and `ENCRYPTION_KEY` (commands are in the file). **Back up `ENCRYPTION_KEY`**: without
     it saved camera passwords and API keys cannot be decrypted.
   - `CORS_ORIGINS` / `FRONTEND_URL` = your https address
   - first Super Admin email/password (remove the password after first login)
5. `docker compose up -d --build`. Migrations run automatically on start.
   The YOLO provider is off by default (smaller, faster build). To add it, put `WITH_YOLO=1` in `./.env`
   and run `docker compose up -d --build` again.

On a single laptop the START-STOCKSENSE scripts do steps 3–5 for you (see README).
6. HTTPS: put Caddy (simplest) in front of port 8080:
   ```
   stock.example.com {
       reverse_proxy localhost:8080
   }
   ```
   Caddy obtains the certificate automatically. Cameras in browsers/phones require HTTPS.
7. Sign in as Super Admin, change the password, create companies.

## Email (password reset)
Set `NOTIFICATION_PROVIDER=smtp` and the `SMTP_*` values from your mail provider
(Gmail Workspace, Zoho, SendGrid, Amazon SES, etc.).

## File storage
Default is the `data` Docker volume. For S3 (or S3-compatible such as Cloudflare R2/MinIO) set
`STORAGE_PROVIDER=s3`, `S3_BUCKET`, `S3_REGION` and AWS credentials in the environment.

## Backups
`scripts/backup.sh` dumps the database and uploads into a timestamped folder; run it daily from cron
and copy the output off the server. `scripts/restore.sh <folder>` restores. See DATABASE_SCHEMA.md.

## Updating
`git pull && docker compose up -d --build`. Migrations are additive and run on start.

## Scaling later
- More cameras: run several workers and split cameras between them. Each worker gets
  `WORKER_SHARD_COUNT=<total>` and its own `WORKER_SHARD_INDEX` (0, 1, 2…). Every camera belongs to exactly
  one shard, so nothing is counted twice. Optionally set `WORKER_ROLES=frames,streams` on extra workers to
  keep training on the first one. Example for two workers in `docker-compose.yml`:
  ```yaml
  worker:
    environment: { WORKER_SHARD_COUNT: "2", WORKER_SHARD_INDEX: "0" }
  worker2:
    build: ./backend
    restart: unless-stopped
    env_file: ./backend/.env
    command: ["python", "-m", "app.worker.main"]
    environment: { WORKER_SHARD_COUNT: "2", WORKER_SHARD_INDEX: "1", WORKER_ROLES: "frames,streams" }
    depends_on: [api]
    volumes: [data:/data]
  ```
  All workers must use the same `WORKER_SHARD_COUNT`; the Technology page shows each worker's heartbeat.
  Each camera uses roughly 0.3–0.5 vCPU at 2–5 AI frames per second.
- Move PostgreSQL to a managed service (RDS, Cloud SQL, Azure): change `DATABASE_URL` only.
- Use S3 storage so API/worker containers can run on several machines.
