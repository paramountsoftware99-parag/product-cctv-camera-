#!/usr/bin/env bash
# Nightly backup: database dump + uploaded images. Keep copies off the server.
# Usage: ./scripts/backup.sh /path/to/backups      (cron: 0 2 * * * /opt/stocksense/scripts/backup.sh /backups)
set -euo pipefail
DEST=${1:-./backups}; STAMP=$(date +%Y%m%d-%H%M); mkdir -p "$DEST"
docker compose exec -T db pg_dump -U stock -Fc stockai > "$DEST/db-$STAMP.dump"
docker compose run --rm -v "$(realpath "$DEST")":/backup --entrypoint sh api -c "tar czf /backup/files-$STAMP.tgz -C /data uploads"
find "$DEST" -type f -mtime +30 -delete
echo "Backup written to $DEST"
