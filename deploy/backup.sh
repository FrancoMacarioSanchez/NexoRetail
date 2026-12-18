#!/usr/bin/env bash
# Backup de Nexo Retail: dump completo de la base (todos los corralones = todos los schemas).
# Retención: 14 diarios. Copiá $BACKUP_DIR fuera del VPS (rclone, backups de Hostinger, etc.).
set -euo pipefail
ENV_FILE=${NEXO_ENV:-/opt/corexit/retail/.env}
set -a; source "$ENV_FILE"; set +a
DEST=${BACKUP_DIR:-/opt/corexit/backups/retail}
STAMP=$(date +%Y%m%d-%H%M)
mkdir -p "$DEST"
cd "$DEST"
if [ -n "${DATABASE_URL:-}" ]; then
  pg_dump -Fc "$DATABASE_URL" > "$DEST/db-$STAMP.dump"
else
  PGPASSWORD="$DB_PASSWORD" pg_dump -h "${DB_HOST:-localhost}" -p "${DB_PORT:-5432}" -U "$DB_USER" -Fc "$DB_NAME" \
    > "$DEST/db-$STAMP.dump"
fi
find "$DEST" -type f -name 'db-*.dump' -mtime +14 -delete
echo "$(date -Is) backup OK: $DEST/db-$STAMP.dump"
# Restaurar: pg_restore -h localhost -U <usuario> -d <base> --clean --if-exists db-AAAAMMDD-HHMM.dump
