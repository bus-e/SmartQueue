"""Push-уведомления в браузер (Web Push, ключи VAPID).

Сайт подписывается на push (POST /api/v1/me/push) — уведомления пользователя попадают в журнал с каналом push.
Отправщик раз в секунду берёт их из журнала и шлёт во все браузеры пользователя. Push-сервис браузера
(Google, Mozilla, Apple) доставляет сообщение, даже если вкладка закрыта.

Вместо Firebase из плана — стандартный Web Push: не нужен аккаунт Google, работает в Chrome, Edge, Firefox
и Safari (на iPhone — если сайт добавлен на экран «Домой»).

Переменные окружения: VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY (выпуск: python -m app.push).
Без ключей отправщик не запускается, а сайт не предлагает включить push.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Callable

from fastapi import APIRouter

from app.api import notification_view
from app.store import Channel, MemoryStore

log = logging.getLogger("smartqueue.push")
router = APIRouter(prefix="/api/v1")
INTERVAL = 1.0


def keys() -> tuple[str, str] | None:
    private, public = os.environ.get("VAPID_PRIVATE_KEY"), os.environ.get("VAPID_PUBLIC_KEY")
    return (private, public) if private and public else None


@router.get("/push/key", tags=["уведомления"])
def public_key() -> dict:
    """Открытый ключ VAPID для подписки браузера; null — push на сервере не настроен."""
    k = keys()
    return {"key": k[1] if k else None}


def webpush_sender(private_key: str, contact: str) -> Callable[[str, dict], None]:
    from pywebpush import webpush

    def send(subscription: str, payload: dict) -> None:
        webpush(
            subscription_info=json.loads(subscription),
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=private_key,
            vapid_claims={"sub": contact},
            ttl=600,
        )

    return send


def send_pending(s: MemoryStore, send: Callable[[str, dict], Any], site_url: str) -> int:
    """Один проход: каждое push-уведомление — во все браузеры пользователя. Возвращает число отправленных."""
    with s.tx():
        batch = [
            (n.id, notification_view(s, n), list(s.subscriptions.get(n.user_id or "", [])))
            for n in s.pending(Channel.PUSH)
        ]
    sent = 0
    for nid, view, subs in batch:
        payload = {"title": view["title"], "body": view["text"], "url": f"{site_url}/#/q/{view['code']}"}
        ok = False
        for sub in subs:  # сеть — вне блокировки хранилища
            try:
                send(sub, payload)
                ok = True
            except Exception as e:  # подписка устарела или push-сервис недоступен
                log.warning("push %s не отправлен: %s", nid, e)
        with s.tx():
            s.mark(nid, ok)
        sent += ok
    return sent


def start(s: MemoryStore) -> threading.Thread | None:
    """Запустить отправщик в фоне, если заданы ключи VAPID."""
    k = keys()
    if not k:
        return None
    site = os.environ.get("PUBLIC_URL", "http://localhost:8080").rstrip("/")
    send = webpush_sender(k[0], site if site.startswith("https://") else "mailto:admin@localhost")

    def loop() -> None:
        while True:
            try:
                send_pending(s, send, site)
            except Exception as e:
                log.warning("отправщик push: %s", e)
            time.sleep(INTERVAL)

    t = threading.Thread(target=loop, name="push-sender", daemon=True)
    t.start()
    return t


def generate_keys() -> tuple[str, str]:
    """Пара ключей VAPID для .env: закрытый (32 байта) и открытый (точка P-256), base64url."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64(private), b64(public)


if __name__ == "__main__":  # python -m app.push — строки для .env
    private, public = generate_keys()
    print(f"VAPID_PRIVATE_KEY={private}\nVAPID_PUBLIC_KEY={public}")
