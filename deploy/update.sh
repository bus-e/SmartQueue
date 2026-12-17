#!/bin/sh
# Обновить рабочую версию с компьютера разработчика одной командой:
# собрать сайт, скопировать на сервер, обновить код на сервере и перезапустить контейнеры.
#
#   deploy/update.sh root@СЕРВЕР
#   SSH="ssh -F путь/к/ssh_config" deploy/update.sh ИМЯ_ИЗ_CONFIG
#
# Нужны Flutter 3.27 и rsync. Сайт собирается без адреса сервера — обращается к API на своём же домене,
# поэтому одна сборка подходит для любого домена. Движок отрисовки (CanvasKit) кладётся вместе с сайтом,
# а не берётся с CDN Google; файлы заранее сжимаются в .gz — nginx отдаёт их без нагрузки на процессор.
set -eu
host=${1:?укажите сервер: deploy/update.sh root@СЕРВЕР}
dir=${DIR:-/opt/smartqueue}
ssh=${SSH:-ssh}
compose="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
cd "$(dirname "$0")/.."

echo "== сборка сайта"
(cd client && flutter build web --release --pwa-strategy=none --no-web-resources-cdn)
find client/build/web -name '*.gz' -delete
find client/build/web -type f \( -name '*.js' -o -name '*.mjs' -o -name '*.wasm' -o -name '*.json' \
  -o -name '*.html' -o -name '*.css' -o -name '*.otf' -o -name '*.ttf' \) -size +1k -exec gzip -9kf {} +

echo "== код на сервере"
$ssh "$host" "cd $dir && git pull --ff-only"

echo "== сайт на сервер"
rsync -az --delete -e "$ssh" client/build/web/ "$host:$dir/site/"

echo "== перезапуск"
# nginx перезапускается всегда: шаблон конфигурации подставляется только при старте контейнера
$ssh "$host" "cd $dir && $compose up -d --build --remove-orphans && $compose restart nginx \
  && $compose ps --format '{{.Service}}: {{.Status}}'"
