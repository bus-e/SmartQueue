#!/bin/sh
# Резервная копия базы раз в сутки; хранятся 7 последних. Запускается в контейнере backup (postgres:16).
# Восстановление: gunzip -c /backups/<файл>.sql.gz | psql -h db -U smartqueue smartqueue
set -eu
mkdir -p /backups
while true; do
  f="/backups/smartqueue-$(date +%Y%m%d-%H%M).sql.gz"
  if pg_dump -h db -U smartqueue --clean --if-exists smartqueue | gzip > "$f.tmp"; then
    mv "$f.tmp" "$f" && echo "копия: $f"
  else
    rm -f "$f.tmp"; echo "копия не сделана" >&2
  fi
  ls -1t /backups/smartqueue-*.sql.gz 2>/dev/null | tail -n +8 | xargs -r rm -f
  sleep 86400
done
