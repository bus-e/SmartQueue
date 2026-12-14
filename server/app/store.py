"""Хранилище очередей, пользователей и журнала уведомлений.

MemoryStore держит состояние в памяти процесса — так работают тесты и запуск без базы.
PgStore (app/pg.py) наследует его и в той же операции записывает каждое изменение в PostgreSQL.
Все изменения идут под одной блокировкой, поэтому одновременные запросы не ломают порядок (риск Р3).
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from app.domain.model import (
    DomainError,
    Entry,
    Notice,
    Queue,
    QueueCode,
    QueueStatus,
    QueueType,
    Source,
    clean_name,
    utcnow,
)


class NotFound(DomainError):
    """Очередь или запись не найдена (HTTP 404)."""


@dataclass
class User:
    id: str
    name: str
    telegram_id: int | None = None


class Channel(str, Enum):
    TELEGRAM = "telegram"
    PUSH = "push"
    SITE = "site"


MAX_ATTEMPTS = 3  # после трёх неудачных попыток уведомление помечается «failed»


@dataclass
class Notification:
    """Запись журнала уведомлений: кому, по какой очереди, что случилось и отправлено ли.
    Одно уведомление каждого вида на запись — повтор не создаётся (тест Т8)."""

    id: int
    user_id: str | None
    code: str
    entry_id: int
    notice: Notice
    channel: Channel
    created_at: datetime
    status: str = "pending"
    attempts: int = 0
    sent_at: datetime | None = None


@dataclass
class Feedback:
    """Отзыв пользователя: оценка 1–5 и необязательный текст."""

    id: int
    user_id: str | None
    rating: int
    text: str
    source: Source
    created_at: datetime


@dataclass
class Activity:
    """Сырые данные для статистики (app/stats.py): что происходило в сервисе за всё время."""

    users: int
    queues: list[tuple[datetime | None, str]]  # (когда создана, тип)
    members: list[tuple[str, str, datetime, datetime | None]]  # (источник, статус, вошёл, дождался)
    notifications: list[str]  # статусы уведомлений
    feedback: list[Feedback]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class MemoryStore:
    def __init__(self, clock: Callable[[], datetime] = utcnow):
        self.clock = clock
        self._lock = threading.RLock()
        self._users: dict[str, User] = {}
        self._by_token: dict[str, str] = {}
        self._by_telegram: dict[int, str] = {}
        self._queues: dict[str, Queue] = {}
        self._gid: dict[tuple[str, int], int] = {}  # (код, номер записи в очереди) -> id записи в API
        self._local: dict[int, tuple[str, int]] = {}
        self.journal: dict[int, Notification] = {}
        self.has_push: set[str] = set()  # у кого на сайте включены push-уведомления
        self.subscriptions: dict[str, list[str]] = {}  # подписки браузеров (Web Push) по пользователям
        self.version: dict[str, int] = {}  # счётчик изменений очереди — для рассылки по WebSocket
        self.feedback: list[Feedback] = []
        self.logins: dict[
            str, tuple[datetime, str | None]
        ] = {}  # вход на сайт через Telegram: ключ -> (когда, кто)

    @contextmanager
    def tx(self) -> Iterator[MemoryStore]:
        """Одна операция — одна «транзакция»: блокировка на время чтения и изменения."""
        with self._lock:
            yield self

    @contextmanager
    def read(self) -> Iterator[MemoryStore]:
        """Только чтение: блокировка без транзакции базы (опрос WebSocket)."""
        with self._lock:
            yield self

    @property
    def outbox(self) -> list[Notification]:
        return list(self.journal.values())

    # ---------------------------------------------------------------- пользователи
    def new_guest(self, name: str) -> tuple[User, str]:
        user = self._new_user(clean_name(name))
        token = secrets.token_urlsafe(24)
        self._by_token[_hash(token)] = user.id
        return user, token

    def by_token(self, token: str) -> User | None:
        uid = self._by_token.get(_hash(token))
        return self._users.get(uid) if uid else None

    def issue_token(self, user: User) -> str:
        """Новый токен сайта для существующего пользователя — после входа через Telegram."""
        token = secrets.token_urlsafe(24)
        self._by_token[_hash(token)] = user.id
        return token

    # вход на сайт через бота: сайт берёт ключ, человек открывает бота по ссылке, бот подтверждает ключ
    LOGIN_TTL = 600  # секунд

    def start_login(self) -> str:
        now = self.clock()
        self.logins = {k: v for k, v in self.logins.items() if (now - v[0]).total_seconds() < self.LOGIN_TTL}
        key = secrets.token_urlsafe(12)
        self.logins[key] = (now, None)
        return key

    def confirm_login(self, key: str, user: User) -> bool:
        pending = self.logins.get(key)
        if pending is None or (self.clock() - pending[0]).total_seconds() >= self.LOGIN_TTL:
            return False
        self.logins[key] = (pending[0], user.id)
        return True

    def finish_login(self, key: str) -> User | None | bool:
        """None — ещё не подтверждён; False — ключа нет или истёк; User — вошёл (ключ одноразовый)."""
        pending = self.logins.get(key)
        if pending is None or (self.clock() - pending[0]).total_seconds() >= self.LOGIN_TTL:
            return False
        if pending[1] is None:
            return None
        del self.logins[key]
        return self._users.get(pending[1]) or False

    def telegram_user(self, telegram_id: int, name: str) -> User:
        uid = self._by_telegram.get(telegram_id)
        if uid:
            user = self._users[uid]
            user.name = clean_name(name) if name and name.strip() else user.name
            return user
        user = self._new_user(clean_name(name or "Гость"), telegram_id)
        self._by_telegram[telegram_id] = user.id
        return user

    def user(self, uid: str | None) -> User | None:
        return self._users.get(uid) if uid else None

    def _new_user(self, name: str, telegram_id: int | None = None) -> User:
        user = User(f"u{len(self._users) + 1}", name, telegram_id)
        self._users[user.id] = user
        return user

    # ---------------------------------------------------------------- очереди
    def create_queue(
        self, title: str, type: QueueType, creator: User, source: Source, notify_before: int
    ) -> Queue:
        while True:  # код уникален среди открытых очередей
            code = QueueCode.generate()
            old = self._queues.get(code.value)
            if old is None or old.status is QueueStatus.CLOSED:
                break
        q = Queue.create(title, type, creator.id, source, notify_before, code=code, clock=self.clock)
        self._queues[code.value] = q
        self.sync(q)
        return q

    def queue(self, raw_code: str) -> Queue:
        try:
            code = QueueCode.parse(raw_code)
        except ValueError as e:
            raise NotFound(str(e)) from None
        q = self._queues.get(code.value)
        if q is None:
            raise NotFound("Очередь с таким кодом не найдена")
        return q

    def queues_of(self, user: User) -> list[Queue]:
        return [
            q
            for q in self._queues.values()
            if q.active_entry(user.id) or user.id in q.staff or q.creator == user.id
        ]

    # ---------------------------------------------------------------- записи
    def entry_id(self, q: Queue, e: Entry) -> int:
        key = (q.code.value, e.id)
        if key not in self._gid:
            gid = len(self._gid) + 1
            self._gid[key], self._local[gid] = gid, key
        return self._gid[key]

    def locate(self, gid: int) -> tuple[Queue, Entry]:
        key = self._local.get(gid)
        if key is None:
            raise NotFound("Запись не найдена")
        q = self._queues[key[0]]
        return q, q.get(key[1])

    def sync(self, q: Queue) -> None:
        """После изменения: выдать id новым записям, забрать уведомления в журнал, отметить новую версию."""
        self.version[q.code.value] = self.version.get(q.code.value, 0) + 1
        for e in q.entries:
            self.entry_id(q, e)
        for n in q.drain_notices():
            e = q.get(n.entry_id)
            self._record(q, e, n)

    # ---------------------------------------------------------------- журнал уведомлений
    def channel_for(self, user: User | None) -> Channel:
        """Куда слать: Telegram — если человек из бота; push — если включил их на сайте; иначе — на сайт."""
        if user and user.telegram_id is not None:
            return Channel.TELEGRAM
        if user and user.id in self.has_push:
            return Channel.PUSH
        return Channel.SITE

    def _record(self, q: Queue, e: Entry, n: Notice) -> Notification | None:
        if e.participant is None:
            return None  # ручная запись — человек без смартфона, его зовёт оператор
        user = self.user(e.participant)
        item = Notification(
            len(self.journal) + 1,
            e.participant,
            q.code.value,
            self.entry_id(q, e),
            n,
            self.channel_for(user),
            self.clock(),
        )
        self.journal[item.id] = item
        return item

    def add_push(self, user: User, subscription: str) -> None:
        """Сайт включил push-уведомления: подписка браузера сохраняется, канал пользователя — push."""
        self.has_push.add(user.id)
        self.subscriptions.setdefault(user.id, []).append(subscription)

    def pending(self, channel: Channel, user_id: str | None = None) -> list[Notification]:
        return [
            n
            for n in self.journal.values()
            if n.channel is channel and n.status == "pending" and (user_id is None or n.user_id == user_id)
        ]

    def mark(self, notification_id: int, sent: bool) -> Notification:
        n = self.journal.get(notification_id)
        if n is None:
            raise NotFound("Уведомление не найдено")
        if sent:
            n.status, n.sent_at = "sent", self.clock()
        else:
            n.attempts += 1
            n.status = "failed" if n.attempts >= MAX_ATTEMPTS else "pending"
        return n

    # ---------------------------------------------------------------- отзывы и статистика
    def add_feedback(self, user: User, rating: int, text: str, source: Source) -> Feedback:
        item = Feedback(len(self.feedback) + 1, user.id, rating, text.strip(), source, self.clock())
        self.feedback.append(item)
        return item

    def activity(self) -> Activity:
        """В памяти — только то, что сейчас держит процесс; PgStore читает всю историю из базы."""
        members = [
            (e.source.value, e.status.value, e.joined_at, e.called_at or e.served_at)
            for q in self._queues.values()
            for e in q.entries
        ]
        return Activity(
            users=len(self._users),
            queues=[(None, q.type.value) for q in self._queues.values()],
            members=members,
            notifications=[n.status for n in self.journal.values()],
            feedback=list(self.feedback),
        )
