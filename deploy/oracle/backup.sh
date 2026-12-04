#!/usr/bin/env bash
# Postgres 백업(pg_dump custom 형식). 14일 지난 백업은 지운다.
# cron 예시(매일 03:30 KST = 18:30 UTC): 30 18 * * * $HOME/dosirak/deploy/oracle/backup.sh
# 복원: docker compose exec -T db pg_restore -U dosirak -d dosirak --clean < 백업파일.dump
set -euo pipefail
cd "$(dirname "$0")"
dir="${BACKUP_DIR:-$HOME/dosirak-backups}"
mkdir -p "$dir"
file="$dir/dosirak-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T db pg_dump -U dosirak -d dosirak -Fc >"$file.tmp"
mv "$file.tmp" "$file"
find "$dir" -name 'dosirak-*.dump' -mtime +14 -delete
