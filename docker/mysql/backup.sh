#!/bin/bash
# Logical backup taken from the replica, so dumping never competes with customer traffic on the primary.
#   backup.sh         dump every BACKUP_INTERVAL seconds, keep the newest BACKUP_KEEP files
#   backup.sh once    dump once and exit (used by scripts/verify_replication.py)
# Each file is a plain dump of BACKUP_DATABASE without CREATE DATABASE, so it restores into any schema.
set -o pipefail
host="${BACKUP_HOST:-mysql-replica}"
database="${BACKUP_DATABASE:-single_store_team}"
interval="${BACKUP_INTERVAL:-86400}"
keep="${BACKUP_KEEP:-7}"
: "${MYSQL_PWD:?Set MYSQL_ROOT_PASSWORD in .env}"
mkdir -p /backups

dump() {
  local stamp file started
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  file="/backups/${database}-${stamp}.sql.gz"
  started=$(date +%s)
  # --single-transaction: one consistent InnoDB snapshot without locking tables.
  # --set-gtid-purged=OFF: the file restores into any server, GTID or not.
  if mysqldump --protocol=tcp -h"$host" -uroot --single-transaction --routines --triggers \
      --set-gtid-purged=OFF --no-tablespaces "$database" | gzip > "$file.part"; then
    mv "$file.part" "$file"
    echo "backup ok file=$file bytes=$(stat -c %s "$file") seconds=$(( $(date +%s) - started ))"
  else
    rm -f "$file.part"
    echo "backup FAILED host=$host database=$database" >&2
    return 1
  fi
  ls -1t /backups/"${database}"-*.sql.gz 2>/dev/null | tail -n +$((keep + 1)) | xargs -r rm -f
}

if [ "${1:-}" = "once" ]; then
  dump
  exit $?
fi
while true; do
  dump || true
  sleep "$interval"
done
