"""API v1: гость, очереди, записи. Адреса и коды ответов — по документу «API SmartQueue».

Кто вызывает:
- сайт и приложение — заголовок X-Guest-Token (выдаёт POST /auth/guest);
- Telegram-бот — служебный ключ X-Bot-Key и X-Telegram-Id (имя — X-Telegram-Name).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from datetime import datetime
from typing import Literal, Optional
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.domain.model import (
    Conflict,
    DomainError,
    Entry,
    EntryStatus,
    Forbidden,
    Queue,
    QueueType,
    Source,
)
from app.store import Channel, MemoryStore, NotFound, Notification, User

router = APIRouter(prefix="/api/v1")


class Unauthorized(DomainError):
    """Нет или неверный токен (HTTP 401)."""


# ---------------------------------------------------------------- зависимости
def store(request: Request) -> MemoryStore:
    return request.app.state.store


def current_user(
    s: MemoryStore = Depends(store),
    x_guest_token: Optional[str] = Header(None),
    x_bot_key: Optional[str] = Header(None),
    x_telegram_id: Optional[int] = Header(None),
    x_telegram_name: Optional[str] = Header(None),
) -> User:
    with s.tx():
        if x_bot_key is not None:
            if x_bot_key != os.environ.get("BOT_KEY", "") or not x_bot_key or x_telegram_id is None:
                raise Unauthorized("Неверный ключ бота")
            return s.telegram_user(x_telegram_id, unquote(x_telegram_name or ""))
        if x_guest_token:
            user = s.by_token(x_guest_token)
            if user:
                return user
        raise Unauthorized("Нужен вход: POST /api/v1/auth/guest")


def bot_only(x_bot_key: Optional[str] = Header(None)) -> None:
    """Служебные вызовы отправщика уведомлений в боте: только ключ бота, без пользователя."""
    if not x_bot_key or x_bot_key != os.environ.get("BOT_KEY", ""):
        raise Unauthorized("Неверный ключ бота")


# ---------------------------------------------------------------- модели запросов
class GuestIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class QueueIn(BaseModel):
    title: str = Field(min_length=1, max_length=50)
    type: QueueType = QueueType.REGULAR
    notify_before: int = Field(2, ge=1, le=10)
    source: Source = Source.SITE


class QueuePatch(BaseModel):
    status: Literal["closed"]


class EntryIn(BaseModel):
    source: Source = Source.SITE
    name: Optional[str] = Field(None, max_length=50)  # только для ручной записи оператором


class OperatorIn(BaseModel):
    invite: str = Field(max_length=64)


class EntryPatch(BaseModel):
    status: Literal["served", "left", "removed"]


class NotificationPatch(BaseModel):
    status: Literal["sent", "failed"]


class PushIn(BaseModel):
    subscription: str = Field(min_length=10, max_length=2000)  # PushSubscription браузера в JSON


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field("", max_length=1000)
    source: Source = Source.SITE


# ---------------------------------------------------------------- ответы
def avg_minutes(q: Queue, last: int = 5) -> float | None:
    """Среднее время на человека по последним проходам или вызовам; None — данных пока мало."""
    marks = sorted(
        t for e in q.entries for t in (e.served_at if q.type is QueueType.REGULAR else e.called_at,) if t
    )
    if len(marks) < 2:
        return None
    marks = marks[-(last + 1) :]
    return (marks[-1] - marks[0]).total_seconds() / 60 / (len(marks) - 1)


def _last_called(q: Queue) -> int | None:
    """Номер последнего вызванного в бизнес-очереди — как на табло «сейчас №»."""
    called = [e for e in q.entries if e.status is EntryStatus.CALLED and e.called_at]
    return max(called, key=lambda e: e.called_at).number if called else None  # type: ignore[arg-type,return-value]


def queue_view(s: MemoryStore, q: Queue, user: User | None = None) -> dict:
    w = q.waiting()
    first = w[0] if w else None
    avg = avg_minutes(q)
    view = {
        "code": q.code.value,
        "title": q.title,
        "type": q.type.value,
        "status": q.status.value,
        "waiting": len(w),
        "notify_before": q.notify_before.value,
        "now_serving": _name(s, first) if first and q.type is QueueType.REGULAR else None,
        "then": _name(s, w[1]) if len(w) > 1 and q.type is QueueType.REGULAR else None,
        "now_called": _last_called(q),
        "served": sum(1 for e in q.entries if e.status is EntryStatus.SERVED),
        "avg_minutes": round(avg, 1) if avg is not None else None,
    }
    if user:
        view["role"] = (
            q.staff[user.id].value if user.id in q.staff else ("creator" if q.creator == user.id else None)
        )
    return view


def entry_view(s: MemoryStore, q: Queue, e: Entry, user: User | None, show_names: bool) -> dict:
    pos = q.position(e)
    mine = user is not None and e.participant == user.id
    take_at: datetime | None = q.take_over_at()
    avg = avg_minutes(q) if pos else None
    return {
        "id": s.entry_id(q, e),
        "code": q.code.value,
        "number": e.number,
        "status": e.status.value,
        "position": pos,
        "ahead": pos - 1 if pos else None,
        "eta_minutes": round(avg * (pos - 1)) if avg is not None and pos else None,
        "name": _name(s, e) if show_names or mine else None,
        "source": e.source.value,
        "joined_at": e.joined_at.isoformat(),
        "is_me": mine,
        "can_next": mine and pos == 1 and q.type is QueueType.REGULAR,
        "take_over_at": take_at.isoformat() if mine and pos == 2 and take_at else None,
        "first_id": s.entry_id(q, q.waiting()[0]) if mine and pos == 2 and take_at else None,
    }


def _name(s: MemoryStore, e: Entry) -> str:
    u = s.user(e.participant)
    return e.guest_name or (u.name if u else "Участник")


def _is_manager(q: Queue, user: User) -> bool:
    return user.id in q.managers() or user.id in q.staff


# ---------------------------------------------------------------- гость
@router.post("/auth/guest", status_code=201, tags=["вход"])
def guest(body: GuestIn, s: MemoryStore = Depends(store)) -> dict:
    """Выдать токен гостя: вход без регистрации, только имя."""
    with s.tx():
        user, token = s.new_guest(body.name)
        return {"token": token, "user": {"id": user.id, "name": user.name}}


@router.post("/auth/telegram", status_code=201, tags=["вход"])
def telegram_login_start(s: MemoryStore = Depends(store)) -> dict:
    """Вход на сайт через Telegram: ключ и ссылка на бота. Человек жмёт «Старт» — бот подтверждает вход."""
    bot = os.environ.get("BOT_USERNAME", "")
    if not bot:
        raise Conflict("Вход через Telegram не настроен: на сервере нет BOT_USERNAME")
    with s.tx():
        key = s.start_login()
    return {"key": key, "link": f"https://t.me/{bot}?start=login_{key}", "expires_in": s.LOGIN_TTL}


@router.post("/auth/telegram/{key}/confirm", tags=["вход"])
def telegram_login_confirm(
    key: str, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """Бот подтверждает вход: ключ теперь принадлежит этому пользователю Telegram."""
    if user.telegram_id is None:
        raise Forbidden("Подтвердить вход может только бот")
    with s.tx():
        if not s.confirm_login(key, user):
            raise NotFound("Ссылка для входа устарела — нажми «Войти через Telegram» на сайте ещё раз")
    return {"ok": True, "name": user.name}


@router.get("/auth/telegram/{key}", tags=["вход"])
def telegram_login_status(key: str, s: MemoryStore = Depends(store)) -> dict:
    """Сайт спрашивает раз в пару секунд: подтвердил ли человек вход в боте. Токен выдаётся один раз."""
    with s.tx():
        result = s.finish_login(key)
        if result is False:
            raise NotFound("Ссылка для входа устарела")
        if result is None:
            return {"status": "waiting"}
        assert isinstance(result, User)
        return {
            "status": "ok",
            "token": s.issue_token(result),
            "user": {"id": result.id, "name": result.name},
        }


@router.get("/me/queues", tags=["вход"])
def my_queues(user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> list[dict]:
    """Мои очереди: где я стою, управляю или которые создал."""
    with s.tx():
        out = []
        for q in s.queues_of(user):
            e = q.active_entry(user.id)
            out.append({**queue_view(s, q, user), "me": entry_view(s, q, e, user, False) if e else None})
        return out


# ---------------------------------------------------------------- очереди
@router.post("/queues", status_code=201, tags=["очереди"])
def create_queue(body: QueueIn, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> dict:
    """Создать очередь. Создатель обычной очереди сразу стоит первым, бизнес-очереди — владелец."""
    with s.tx():
        q = s.create_queue(body.title, body.type, user, body.source, body.notify_before)
        return queue_view(s, q, user)


@router.get("/queues/{code}", tags=["очереди"])
def get_queue(code: str, s: MemoryStore = Depends(store)) -> dict:
    """Очередь по коду: название, тип, статус, сколько ждут. Доступно без входа — для страницы по QR."""
    with s.tx():
        return queue_view(s, s.queue(code))


@router.patch("/queues/{code}", tags=["очереди"])
def patch_queue(
    code: str, body: QueuePatch, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """Завершить очередь — создатель обычной или владелец бизнес-очереди."""
    with s.tx():
        q = s.queue(code)
        q.close(user.id)
        s.sync(q)
        return queue_view(s, q, user)


# ---------------------------------------------------------------- записи
@router.post("/queues/{code}/entries", status_code=201, tags=["записи"])
def join(
    code: str, body: EntryIn, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """Встать в очередь. Повторный вход возвращает ту же запись.
    Оператор с полем name записывает человека вручную."""
    with s.tx():
        q = s.queue(code)
        if body.name and user.id in q.staff:
            e = q.add_manual(body.name, user.id)
        else:
            e = q.join(user.id, body.source)
        s.sync(q)
        return entry_view(s, q, e, user, True)


@router.get("/queues/{code}/entries", tags=["записи"])
def entries(code: str, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> list[dict]:
    """Кто в очереди: ждущие и вызванные по порядку. Имена видят управляющие и участники этой очереди."""
    with s.tx():
        q = s.queue(code)
        # имена видят управляющие и сами участники очереди — как в макете «Кто в очереди»
        show = _is_manager(q, user) or q.active_entry(user.id) is not None
        called = [e for e in q.entries if e.status is EntryStatus.CALLED]
        return [entry_view(s, q, e, user, show) for e in called + q.waiting()]


@router.get("/queues/{code}/entries/me", tags=["записи"])
def my_entry(code: str, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> dict:
    """Моя запись и позиция."""
    with s.tx():
        q = s.queue(code)
        e = q.active_entry(user.id)
        if e is None:
            raise NotFound("Вы не стоите в этой очереди")
        return entry_view(s, q, e, user, True)


@router.patch("/entries/{entry_id}", tags=["записи"])
def patch_entry(
    entry_id: int, body: EntryPatch, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """served — «Следующий» (первый в обычной очереди) или отметка оператора;
    left — выйти самому; removed — удалить не пришедшего или забрать управление у первого через 10 минут."""
    with s.tx():
        q, e = s.locate(entry_id)
        if body.status == "left":
            q.leave(e.id, user.id)
        elif body.status == "served":
            if q.type is QueueType.REGULAR:
                if e is not q.first_waiting():
                    raise Conflict("«Следующий» относится к первому в очереди")
                q.next(user.id)
            else:
                q.mark_served(e.id, user.id)
        else:
            w = q.waiting()
            if q.type is QueueType.REGULAR and len(w) > 1 and e is w[0] and w[1].participant == user.id:
                q.take_over(user.id)
            else:
                q.remove(e.id, user.id)
        s.sync(q)
        return entry_view(s, q, e, user, True)


@router.post("/queues/{code}/calls", status_code=201, tags=["бизнес-очередь"])
def call_next(code: str, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> dict:
    """Вызвать следующего (владелец или оператор бизнес-очереди)."""
    with s.tx():
        q = s.queue(code)
        e = q.call(user.id)
        if e is None:
            raise NotFound("В очереди никого нет")
        s.sync(q)
        return entry_view(s, q, e, user, True)


# ---------------------------------------------------------------- операторы
def invite_key(code: str) -> str:
    """Ключ приглашения в операторы: знает только владелец, подделать без секрета сервера нельзя."""
    secret = (os.environ.get("INVITE_SECRET") or os.environ.get("BOT_KEY") or "smartqueue").encode()
    return hmac.new(secret, code.encode(), hashlib.sha256).hexdigest()[:12]


@router.get("/queues/{code}/operators", tags=["бизнес-очередь"])
def operators(code: str, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> dict:
    """Операторы бизнес-очереди и ключ приглашения (только владельцу)."""
    with s.tx():
        q = s.queue(code)
        if user.id not in q.staff:
            raise Forbidden("Операторов видят владелец и операторы")
        people = [
            {
                "name": getattr(s.user(uid), "name", None) or "Оператор",
                "role": role.value,
                "is_me": uid == user.id,
            }
            for uid, role in q.staff.items()
        ]
        owner = q.staff[user.id].value == "owner"
        invite = invite_key(q.code.value) if owner else None
        bot = os.environ.get("BOT_USERNAME", "")
        link = f"https://t.me/{bot}?start=op_{q.code.value}_{invite}" if invite and bot else None
        return {"operators": people, "invite": invite, "invite_link": link}


@router.post("/queues/{code}/operators", status_code=201, tags=["бизнес-очередь"])
def become_operator(
    code: str, body: OperatorIn, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """Стать оператором по приглашению владельца."""
    with s.tx():
        q = s.queue(code)
        if q.type is not QueueType.BUSINESS:
            raise Conflict("Операторы есть только в бизнес-очереди")
        if not hmac.compare_digest(body.invite, invite_key(q.code.value)):
            raise Forbidden("Приглашение недействительно")
        if user.id not in q.staff:
            owner = next(uid for uid, r in q.staff.items() if r.value == "owner")
            q.add_staff(user.id, owner)
            s.sync(q)
        return queue_view(s, q, user)


# ---------------------------------------------------------------- уведомления
TEXTS = {
    "n_ahead": "Перед вами осталось {ahead}. Пора подходить к двери.",
    "next": "Человек перед вами зашёл — следующий заход ваш.",
    "first": "Ваша очередь — заходите. Когда выйдете, нажмите «Следующий».",
    "called": "Вас вызывают — подходите.",
    "removed": "Вас убрали из очереди.",
    "closed": "Очередь завершена.",
}


def people(n: int) -> str:
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} человека"
    return f"{n} человек"


def notification_view(s: MemoryStore, n: Notification) -> dict:
    q = s.queue(n.code)
    u = s.user(n.user_id)
    return {
        "id": n.id,
        "code": n.code,
        "title": q.title,
        "type": n.notice.type.value,
        "text": TEXTS[n.notice.type.value].format(ahead=people(q.notify_before.value)),
        "entry_id": n.entry_id,
        "telegram_id": u.telegram_id if u else None,
        "created_at": n.created_at.isoformat(),
        "attempts": n.attempts,
    }


@router.get("/notifications", tags=["уведомления"], dependencies=[Depends(bot_only)])
def pending_notifications(channel: Channel = Channel.TELEGRAM, s: MemoryStore = Depends(store)) -> list[dict]:
    """Неотправленные уведомления канала — для отправщика в боте. Отправку подтверждает PATCH."""
    with s.tx():
        return [notification_view(s, n) for n in s.pending(channel)]


@router.patch("/notifications/{notification_id}", tags=["уведомления"], dependencies=[Depends(bot_only)])
def mark_notification(notification_id: int, body: NotificationPatch, s: MemoryStore = Depends(store)) -> dict:
    """sent — доставлено; failed — попытка не удалась. После трёх неудач уведомление больше не шлётся."""
    with s.tx():
        n = s.mark(notification_id, body.status == "sent")
        return {"id": n.id, "status": n.status, "attempts": n.attempts}


@router.get("/me/notifications", tags=["уведомления"])
def my_notifications(user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> list[dict]:
    """Уведомления для сайта (без push): сайт показывает их и тем самым отмечает отправленными."""
    with s.tx():
        out = []
        for n in s.pending(Channel.SITE, user.id):
            out.append(notification_view(s, n))
            s.mark(n.id, True)
        return out


@router.post("/me/push", status_code=201, tags=["уведомления"])
def add_push(body: PushIn, user: User = Depends(current_user), s: MemoryStore = Depends(store)) -> dict:
    """Сайт включил push-уведомления: следующие уведомления пользователя идут в браузер."""
    with s.tx():
        s.add_push(user, body.subscription)
        return {"channel": Channel.PUSH.value}


# ---------------------------------------------------------------- отзывы
@router.post("/feedback", status_code=201, tags=["отзывы"])
def add_feedback(
    body: FeedbackIn, user: User = Depends(current_user), s: MemoryStore = Depends(store)
) -> dict:
    """Отзыв о сервисе: оценка 1–5 и пара слов. Сводка отзывов — на странице /stats."""
    with s.tx():
        f = s.add_feedback(user, body.rating, body.text, body.source)
    return {"id": f.id, "rating": f.rating, "text": f.text}


# ---------------------------------------------------------------- WebSocket
@router.websocket("/ws/queues/{code}")
async def queue_events(ws: WebSocket, code: str) -> None:
    """Сообщает, что очередь изменилась: {event: position | closed, waiting}.
    Личных данных нет — клиент после события сам запрашивает своё место."""
    s: MemoryStore = ws.app.state.store
    await ws.accept()
    seen = -1
    try:
        while True:
            with s.read():
                q = s.queue(code)
                version, closed, waiting = (
                    s.version.get(q.code.value, 0),
                    q.status.value == "closed",
                    len(q.waiting()),
                )
            if version != seen:
                seen = version
                await ws.send_json({"event": "closed" if closed else "position", "waiting": waiting})
                if closed:
                    await ws.close()
                    return
            await asyncio.sleep(0.3)
    except NotFound as e:
        await ws.send_json({"event": "error", "message": str(e)})
        await ws.close()
    except WebSocketDisconnect:
        return


__all__ = ["router", "Unauthorized", "Forbidden"]
