#!/bin/sh
# Обновить рабочую версию с компьютера разработчика одной командой:
# собрать сайт, скопировать на сервер, обновить код на сервере и перезапустить контейнеры.
#
#   deploy/update.sh root@СЕРВЕР
#   SSH="ssh -F путь/к/ssh_config" deploy/update.sh ИМЯ_ИЗ_CONFIG
#
# Нужен Flutter 3.27. Сайт собирается без адреса сервера — обращается к API на своём же домене,
# поэтому одна сборка подходит для любого домена. Движок отрисовки (CanvasKit) кладётся вместе с сайтом,
# а не берётся с CDN Google; файлы заранее сжимаются в .gz — nginx отдаёт их без нагрузки на процессор.
set -eu
host=${1:?укажите сервер: deploy/update.sh root@СЕРВЕР}
dir=${DIR:-/opt/smartqueue}
ssh=${SSH:-ssh}
cd "$(dirname "$0")/.."

commit=$(git rev-parse HEAD)
git fetch -q origin main
git merge-base --is-ancestor "$commit" origin/main || { echo "коммит $commit ещё не в main на GitHub — сначала влейте изменения" >&2; exit 1; }

echo "== сборка сайта"
(cd client && flutter build web --release --pwa-strategy=none --no-web-resources-cdn)

echo "== на сервер: код, сайт, перезапуск (deploy/server-update.sh)"
deploy/pack-site.sh "$commit" | $ssh "$host" "cd $dir && git pull -q --ff-only && deploy/server-update.sh $commit"
