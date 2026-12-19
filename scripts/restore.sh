#!/usr/bin/env bash
# Restore a backup made by backup.sh.  Usage: ./scripts/restore.sh backups/db-XXXX.dump backups/files-XXXX.tgz
# WARNING: replaces the current database and uploaded files. Stop the worker first.
set -euo pipefail
DB=$1; FILES=$2
read -r -p "This REPLACES all current data. Type RESTORE to continue: " ok; [ "$ok" = "RESTORE" ] || exit 1
docker compose stop api worker
docker compose exec -T db pg_restore -U stock -d stockai --clean --if-exists < "$DB"
docker compose run --rm -v "$(realpath "$(dirname "$FILES")")":/backup --entrypoint sh api -c "rm -rf /data/uploads && tar xzf /backup/$(basename "$FILES") -C /data"
docker compose start api worker
