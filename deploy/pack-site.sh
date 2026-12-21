#!/bin/sh
# Упаковать собранный сайт (client/build/web) для сервера и выдать архив tar.gz в stdout.
# В сайт кладётся маркер версии version.json — какой коммит и когда собран; файлы заранее сжимаются в .gz
# (nginx отдаёт готовый .gz, не тратя процессор).
#   deploy/pack-site.sh КОММИТ > site.tgz
set -eu
commit=$(printf %s "${1:?укажите коммит}" | cut -c1-7)
cd "$(dirname "$0")/../client/build/web"
printf '{"commit": "%s", "built_at": "%s"}\n' "$commit" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > version.json
find . -name '*.gz' -delete
find . -type f \( -name '*.js' -o -name '*.mjs' -o -name '*.wasm' -o -name '*.json' \
  -o -name '*.html' -o -name '*.css' -o -name '*.otf' -o -name '*.ttf' \) -size +1k -exec gzip -9kf {} +
tar -czf - .
