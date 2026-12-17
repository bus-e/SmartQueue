# Развёртывание рабочей версии

Одна виртуальная машина в облаке: Ubuntu 24.04, 1 vCPU, 1–2 ГБ памяти, открыты порты 80 и 443.
Нужен домен или поддомен, который указывает на IP машины (A-запись).

Что запускается (`docker-compose.yml` + `docker-compose.prod.yml`):

| Сервис  | Что делает |
|---------|------------|
| nginx   | HTTPS, сайт (Flutter web, готовые файлы из `./site`), прокси к API, WebSocket и странице очереди `/q/КОД` |
| api     | сервер FastAPI; при старте применяет миграции |
| db      | PostgreSQL 16, данные в томе `db-data` |
| bot     | Telegram-бот и отправщик уведомлений |
| certbot | продлевает сертификат Let's Encrypt |
| backup  | копия базы раз в сутки в `./backups`, хранятся 7 последних |

## Первый запуск

```sh
# 1. Docker
curl -fsSL https://get.docker.com | sh

# 2. Код и настройки
git clone https://github.com/bus-e/SmartQueue.git && cd SmartQueue
cp .env.example .env
# в .env: POSTGRES_PASSWORD, BOT_KEY — длинные случайные строки (openssl rand -hex 24);
#         TELEGRAM_BOT_TOKEN, BOT_USERNAME — от @BotFather; DOMAIN — домен без https://
#         push-уведомления сайта: docker compose run --rm api python -m app.push >> .env

# 3. Первый сертификат (nginx ещё не запущен, порт 80 свободен)
set -a; . ./.env; set +a
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm -p 80:80 \
  --entrypoint certbot certbot certonly --standalone -d "$DOMAIN" -d "www.$DOMAIN" \
  --agree-tos --register-unsafely-without-email
```

**Доступность из России.** Перед тем как раздавать адрес, проверьте его с российских узлов
(check-host.net, проверка HTTP, узлы ru1–ru5): некоторые бесплатные доменные зоны у части провайдеров
не открываются, хотя сервер доступен по IP. Запасной адрес без регистрации — `<IP через дефисы>.sslip.io`.
Чтобы сайт работал по нескольким адресам, перечислите их в `ALT_DOMAINS` и расширьте сертификат на все имена
(nginx при этом работает — проверка по webroot), затем перезапустите nginx:

```sh
set -a; . ./.env; set +a
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm --entrypoint certbot certbot \
  certonly --webroot -w /var/www/certbot --cert-name "$DOMAIN" --expand -d "$DOMAIN" \
  $(for d in $ALT_DOMAINS; do printf -- '-d %s ' "$d"; done) --agree-tos --register-unsafely-without-email
docker compose -f docker-compose.yml -f docker-compose.prod.yml restart nginx
```

4. Сайт, код и запуск — с **своего компьютера** (нужны Flutter 3.27 и rsync):

```sh
deploy/update.sh root@СЕРВЕР
```

Скрипт собирает сайт (Flutter web на сервере не собирается: ему нужно 2 ГБ памяти), сжимает файлы,
копирует их в `/opt/smartqueue/site`, делает на сервере `git pull` и `up -d --build`.

Проверка: `https://ДОМЕН/api/v1/health` отвечает `{"status": "ok"}`, `https://ДОМЕН/` открывает сайт,
бот отвечает на `/start`.

## Обновление

Та же команда: `deploy/update.sh root@СЕРВЕР` — после слияния изменений в `main`.

## Резервная копия и восстановление

Копии лежат в `./backups/smartqueue-ГГГГММДД-ЧЧММ.sql.gz`. Проверка восстановления (тест-кейс резервной копии):

```sh
docker compose exec -T db psql -U smartqueue -c "CREATE DATABASE restore_check"
gunzip -c backups/<файл>.sql.gz | docker compose exec -T db psql -U smartqueue restore_check
docker compose exec -T db psql -U smartqueue restore_check -c "SELECT count(*) FROM queues"
docker compose exec -T db psql -U smartqueue -c "DROP DATABASE restore_check"
```

Восстановление рабочей базы: остановить `api` и `bot`, выполнить
`gunzip -c backups/<файл>.sql.gz | docker compose exec -T db psql -U smartqueue smartqueue`, запустить снова.
