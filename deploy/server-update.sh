#!/bin/sh
# Обновление рабочей версии на сервере — одно для всех способов развёртывания:
#   deploy/update.sh с компьютера разработчика:  ... | ssh СЕРВЕР "cd /opt/smartqueue && git pull && deploy/server-update.sh КОММИТ"
#   CD в GitHub Actions (после зелёных тестов в main) — по отдельному ключу, которому на сервере разрешён
#   только этот скрипт (authorized_keys: command="/opt/smartqueue/deploy/server-update.sh --ssh",restrict ...).
# stdin — архив сайта от deploy/pack-site.sh. Шаги: код до КОММИТА (только вперёд), сайт, перезапуск, журнал.
set -eu
cd "$(dirname "$0")/.."
started=$(date +%s)
source=manual
if [ "${1:-}" = "--ssh" ]; then
  # ключ CD может прислать только «deploy <коммит>»
  set -- ${SSH_ORIGINAL_COMMAND:-}
  [ "${1:-}" = deploy ] || { echo "разрешена только команда: deploy КОММИТ" >&2; exit 2; }
  shift
  source=ci
fi
sha="${1:?укажите коммит}"
printf %s "$sha" | grep -Eq '^[0-9a-f]{7,40}$' || { echo "неверный коммит: $sha" >&2; exit 2; }

git fetch -q origin main
git merge -q --ff-only "$sha"
commit=$(git rev-parse --short=7 HEAD)

# сайт: распаковать рядом и заменить содержимое папки (сама папка смонтирована в nginx — её не пересоздаём)
rm -rf site.new && mkdir site.new
tar -xzf - -C site.new
[ -f site.new/index.html ] || { echo "в архиве сайта нет index.html" >&2; rm -rf site.new; exit 1; }
mkdir -p site && find site -mindepth 1 -delete && cp -a site.new/. site/ && rm -rf site.new

compose="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
export GIT_COMMIT="$commit"
$compose up -d --build --remove-orphans
$compose restart nginx   # шаблон конфигурации nginx подставляется только при старте контейнера

mkdir -p logs
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $commit $source $(( $(date +%s) - started ))s" >> logs/deploys.log
$compose ps --format '{{.Service}}: {{.Status}}'
