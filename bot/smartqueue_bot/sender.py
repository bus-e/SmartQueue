"""Отправщик уведомлений в Telegram.

Раз в секунду бот забирает с сервера неотправленные уведомления канала telegram, отправляет их
и подтверждает отправку. Сервер отдаёт каждое уведомление, пока бот не подтвердит его, поэтому
после падения бота уведомление не теряется; а подтверждённое больше не приходит (тест Т8).
"""

from __future__ import annotations

import asyncio
import logging
from html import escape
from typing import Any, Protocol

from smartqueue_bot.client import Api, ApiError

log = logging.getLogger("smartqueue.sender")
INTERVAL = 1.0  # секунды: отправка не позже 5 с после события (НФТ)


class Bot(Protocol):
    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> Any: ...


def message(n: dict) -> str:
    return f"<b>{escape(n['title'])}</b> · <code>{n['code']}</code>\n{escape(n['text'])}"


async def send_pending(bot: Bot, api: Api, keyboard: Any = None) -> int:
    """Один проход: отправить всё, что ждёт. Возвращает число отправленных."""
    sent = 0
    for n in await api.pending_notifications():
        if n.get("telegram_id") is None:
            await api.mark_notification(n["id"], "failed")
            continue
        try:
            markup = keyboard(n["code"]) if keyboard else None
            await bot.send_message(n["telegram_id"], message(n), parse_mode="HTML", reply_markup=markup)
        except Exception as e:  # человек заблокировал бота, сеть и т. п. — сервер повторит до 3 раз
            log.warning("уведомление %s не отправлено: %s", n["id"], e)
            await api.mark_notification(n["id"], "failed")
            continue
        await api.mark_notification(n["id"], "sent")
        sent += 1
    return sent


async def run(bot: Bot, api: Api, keyboard: Any = None) -> None:
    while True:
        try:
            await send_pending(bot, api, keyboard)
        except ApiError as e:
            log.warning("сервер не отдал уведомления: %s", e.message)
        except Exception as e:  # сервер недоступен — пробуем через секунду
            log.warning("отправщик: %s", e)
        await asyncio.sleep(INTERVAL)
