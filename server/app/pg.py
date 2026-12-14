"""Хранение в PostgreSQL по схеме миграции 0001.

Правила очереди остаются в доменной модели, рабочее состояние — в памяти процесса (MemoryStore),
а каждое изменение в той же операции записывается в базу. После перезапуска сервер читает из базы
открытые очереди и журнал уведомлений — место в очереди не теряется, уведомление не уходит второй раз.
Если запись в базу не удалась, операция отменяется целиком: состояние в памяти перечитывается из базы.

Сервер запускается одним процессом (uvicorn без --workers): блокировка MemoryStore общая для всех запросов.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

import psycopg
from psycopg.rows import dict_row

from app.domain.model import (
    Entry,
    EntryStatus,
    Notice,
    NoticeType,
    NotifyThreshold,
    Queue,
    QueueCode,
    QueueStatus,
    QueueType,
    Role,
    Source,
    utcnow,
)
from app.store import Activity, Channel, Feedback, MemoryStore, Notification, User, _hash

KEEP_CLOSED = timedelta(hours=24)  # завершённые очереди ещё сутки отвечают «Очередь завершена»


def plain_url(url: str) -> str:
    """psycopg не понимает префикс SQLAlchemy postgresql+psycopg://."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


class PgStore(MemoryStore):
    def __init__(self, url: str, clock: Callable[[], datetime] = utcnow):
        super().__init__(clock)
        self._db = psycopg.connect(plain_url(url), row_factory=dict_row, autocommit=True)
        self._qid: dict[str, int] = {}  # код очереди -> queues.id
        self._saved: dict[str, Queue] = {}  # какой объект очереди записан в базу под этим кодом
        self._load()

    # ---------------------------------------------------------------- транзакция
    @contextmanager
    def tx(self) -> Iterator[MemoryStore]:
        with self._lock:
            try:
                with self._db.transaction():
                    yield self
            except psycopg.Error:
                self._load()  # база откатилась — возвращаем память к её состоянию
                raise

    def _sql(self, query: str, *args) -> list[dict]:
        cur = self._db.execute(query, args)
        return cur.fetchall() if cur.description else []

    # ---------------------------------------------------------------- загрузка
    def _load(self) -> None:
        for part in (self._users, self._by_token, self._by_telegram, self._queues, self._qid, self._gid):
            part.clear()
        for other in (self._local, self.journal, self.subscriptions, self._saved):
            other.clear()
        self.has_push.clear()

        for u in self._sql("SELECT id, full_name, telegram_id, guest_token_hash FROM users"):
            user = User(str(u["id"]), u["full_name"], u["telegram_id"])
            self._users[user.id] = user
            if u["telegram_id"] is not None:
                self._by_telegram[u["telegram_id"]] = user.id
            if u["guest_token_hash"]:
                self._by_token[u["guest_token_hash"]] = user.id
        for d in self._sql("SELECT user_id, push_token FROM devices WHERE platform = 'web' ORDER BY id"):
            self.has_push.add(str(d["user_id"]))
            self.subscriptions.setdefault(str(d["user_id"]), []).append(d["push_token"])

        since = self.clock() - KEEP_CLOSED
        rows = self._sql("SELECT * FROM queues WHERE status = 'open' OR finished_at > %s ORDER BY id", since)
        for r in rows:
            q = Queue(
                QueueCode(r["code"]),
                r["title"],
                QueueType(r["type"]),
                str(r["creator_id"]),
                NotifyThreshold(r["notify_before"]),
                self.clock,
                QueueStatus(r["status"]),
            )
            # код уникален среди открытых очередей; из нескольких очередей с одним кодом берём последнюю
            self._qid[q.code.value], self._queues[q.code.value] = r["id"], q
        self._saved = dict(self._queues)
        by_qid = {self._qid[code]: q for code, q in self._queues.items()}
        if not by_qid:
            return
        ids = list(by_qid)

        for s in self._sql("SELECT * FROM queue_staff WHERE queue_id = ANY(%s)", ids):
            by_qid[s["queue_id"]].staff[str(s["user_id"])] = Role(s["role"])

        for m in self._sql("SELECT * FROM queue_members WHERE queue_id = ANY(%s) ORDER BY number", ids):
            q = by_qid[m["queue_id"]]
            q.entries.append(
                Entry(
                    id=m["number"],
                    number=m["number"],
                    participant=str(m["user_id"]) if m["user_id"] is not None else None,
                    guest_name=m["guest_name"],
                    source=Source(m["source"]),
                    joined_at=m["joined_at"],
                    status=EntryStatus(m["status"]),
                    called_at=m["called_at"],
                    served_at=m["served_at"],
                    left_at=m["left_at"],
                )
            )
            key = (q.code.value, m["number"])
            self._gid[key], self._local[m["id"]] = m["id"], key

        for q in by_qid.values():
            self._restore_first(q)

        notes = self._sql(
            """SELECT n.*, m.queue_id, m.number, m.user_id FROM notifications n
               JOIN queue_members m ON m.id = n.member_id WHERE m.queue_id = ANY(%s) ORDER BY n.id""",
            ids,
        )
        for n in notes:
            q = by_qid[n["queue_id"]]
            notice = Notice(n["number"], NoticeType(n["type"]))
            q._sent.add((notice.entry_id, notice.type))  # отправленное не повторится
            self.journal[n["id"]] = Notification(
                n["id"],
                str(n["user_id"]) if n["user_id"] is not None else None,
                q.code.value,
                n["member_id"],
                notice,
                Channel(n["channel"]),
                n["created_at"],
                n["status"],
                n["attempts"],
                n["sent_at"],
            )

    @staticmethod
    def _restore_first(q: Queue) -> None:
        """С какого момента нынешний первый стоит первым — для передачи управления через 10 минут."""
        first = q.first_waiting()
        if first is None:
            return
        finished = [t for e in q.entries for t in (e.served_at, e.left_at, e.called_at) if t is not None]
        q._first, q._first_since = first.id, max([first.joined_at, *finished])

    # ---------------------------------------------------------------- пользователи
    def _new_user(self, name: str, telegram_id: int | None = None) -> User:
        row = self._sql(
            "INSERT INTO users (full_name, telegram_id) VALUES (%s, %s) RETURNING id", name, telegram_id
        )[0]
        user = User(str(row["id"]), name, telegram_id)
        self._users[user.id] = user
        return user

    def new_guest(self, name: str) -> tuple[User, str]:
        user, token = super().new_guest(name)
        self._sql("UPDATE users SET guest_token_hash = %s WHERE id = %s", _hash(token), int(user.id))
        return user, token

    def issue_token(self, user: User) -> str:
        token = super().issue_token(user)
        self._sql("UPDATE users SET guest_token_hash = %s WHERE id = %s", _hash(token), int(user.id))
        return token

    def telegram_user(self, telegram_id: int, name: str) -> User:
        known = telegram_id in self._by_telegram
        user = super().telegram_user(telegram_id, name)
        if known:
            self._sql(
                "UPDATE users SET full_name = %s, last_active_at = now() WHERE id = %s",
                user.name,
                int(user.id),
            )
        return user

    def add_push(self, user: User, subscription: str) -> None:
        self._sql(
            """INSERT INTO devices (user_id, platform, push_token) VALUES (%s, 'web', %s)
               ON CONFLICT (push_token) DO UPDATE SET user_id = EXCLUDED.user_id, updated_at = now()""",
            int(user.id),
            subscription,
        )
        super().add_push(user, subscription)

    # ---------------------------------------------------------------- очереди и записи
    def sync(self, q: Queue) -> None:
        self._save_queue(q)
        super().sync(q)

    def _save_queue(self, q: Queue) -> None:
        code = q.code.value
        finished = self.clock() if q.status is QueueStatus.CLOSED else None
        if self._saved.get(code) is not q:  # новая очередь (в том числе с кодом завершённой)
            self._qid[code] = self._sql(
                """INSERT INTO queues (code, title, type, status, creator_id, notify_before)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                code,
                q.title,
                q.type.value,
                q.status.value,
                int(q.creator),
                q.notify_before.value,
            )[0]["id"]
            self._saved[code] = q
            for key in [k for k in self._gid if k[0] == code]:  # записи прежней очереди с этим кодом
                self._local.pop(self._gid.pop(key), None)
        else:
            self._sql(
                "UPDATE queues SET status = %s, finished_at = COALESCE(finished_at, %s) WHERE id = %s",
                q.status.value,
                finished,
                self._qid[code],
            )
        qid = self._qid[code]
        for uid, role in q.staff.items():
            self._sql(
                """INSERT INTO queue_staff (queue_id, user_id, role) VALUES (%s, %s, %s)
                   ON CONFLICT (queue_id, user_id) DO UPDATE SET role = EXCLUDED.role""",
                qid,
                int(uid),
                role.value,
            )
        for e in q.entries:
            gid = self._gid.get((code, e.id))
            if gid is not None:
                self._sql(
                    """UPDATE queue_members SET status = %s, called_at = %s, served_at = %s, left_at = %s
                       WHERE id = %s""",
                    e.status.value,
                    e.called_at,
                    e.served_at,
                    e.left_at,
                    gid,
                )

    def entry_id(self, q: Queue, e: Entry) -> int:
        key = (q.code.value, e.id)
        if key not in self._gid:
            gid = self._sql(
                """INSERT INTO queue_members
                   (queue_id, user_id, guest_name, number, source, status,
                    joined_at, called_at, served_at, left_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                self._qid[q.code.value],
                int(e.participant) if e.participant is not None else None,
                e.guest_name,
                e.number,
                e.source.value,
                e.status.value,
                e.joined_at,
                e.called_at,
                e.served_at,
                e.left_at,
            )[0]["id"]
            self._gid[key], self._local[gid] = gid, key
        return self._gid[key]

    # ---------------------------------------------------------------- журнал уведомлений
    def _record(self, q: Queue, e: Entry, n: Notice) -> Notification | None:
        if e.participant is None:
            return None
        channel = self.channel_for(self.user(e.participant))
        row = self._sql(
            """INSERT INTO notifications (member_id, type, channel) VALUES (%s, %s, %s)
               ON CONFLICT (member_id, type) DO NOTHING RETURNING id, created_at""",
            self.entry_id(q, e),
            n.type.value,
            channel.value,
        )
        if not row:
            return None  # такое уведомление уже есть в журнале
        item = Notification(
            row[0]["id"], e.participant, q.code.value, self.entry_id(q, e), n, channel, row[0]["created_at"]
        )
        self.journal[item.id] = item
        return item

    def mark(self, notification_id: int, sent: bool) -> Notification:
        n = super().mark(notification_id, sent)
        self._sql(
            "UPDATE notifications SET status = %s, attempts = %s, sent_at = %s WHERE id = %s",
            n.status,
            n.attempts,
            n.sent_at,
            n.id,
        )
        return n

    # ---------------------------------------------------------------- отзывы и статистика
    def add_feedback(self, user: User, rating: int, text: str, source: Source) -> Feedback:
        row = self._sql(
            """INSERT INTO feedback (user_id, rating, text, source) VALUES (%s, %s, %s, %s)
               RETURNING id, created_at""",
            int(user.id),
            rating,
            text.strip(),
            source.value,
        )[0]
        return Feedback(row["id"], user.id, rating, text.strip(), source, row["created_at"])

    def activity(self) -> Activity:
        """Вся история из базы, а не только открытые очереди в памяти."""
        members = self._sql(
            """SELECT source, status, joined_at, COALESCE(called_at, served_at) AS done_at
               FROM queue_members"""
        )
        feedback = self._sql("SELECT * FROM feedback ORDER BY id")
        return Activity(
            users=self._sql("SELECT count(*) AS n FROM users")[0]["n"],
            queues=[(r["created_at"], r["type"]) for r in self._sql("SELECT created_at, type FROM queues")],
            members=[(m["source"], m["status"], m["joined_at"], m["done_at"]) for m in members],
            notifications=[r["status"] for r in self._sql("SELECT status FROM notifications")],
            feedback=[
                Feedback(
                    f["id"],
                    str(f["user_id"]) if f["user_id"] is not None else None,
                    f["rating"],
                    f["text"],
                    Source(f["source"]),
                    f["created_at"],
                )
                for f in feedback
            ],
        )
