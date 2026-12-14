"""Хранение в PostgreSQL: после перезапуска сервера очереди, места и журнал уведомлений на месте.

Нужна пустая тестовая база: TEST_DATABASE_URL=postgresql://... (в GitHub Actions — сервис postgres).
Без переменной тесты пропускаются.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="нет TEST_DATABASE_URL")

if URL:
    import importlib.util

    import psycopg

    from app.main import create_app
    from app.pg import PgStore, plain_url

    def migration(name):
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(os.path.dirname(__file__), "..", "migrations", "versions", f"{name}.py")
        )
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module

    MIGRATIONS = [migration("0001_init"), migration("0002_feedback")]


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        self.t += timedelta(milliseconds=1)
        return self.t

    def wait(self, minutes):
        self.t += timedelta(minutes=minutes)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def fresh_db():
    with psycopg.connect(plain_url(URL), autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        for m in MIGRATIONS:
            c.execute(m.UPGRADE)
    return URL


@pytest.fixture
def server(fresh_db, clock, monkeypatch):
    """Фабрика «запустить сервер заново» поверх одной и той же базы."""
    monkeypatch.setenv("BOT_KEY", "test-bot-key")

    def start():
        return TestClient(create_app(PgStore(fresh_db, clock)))

    return start


def guest(c, name):
    return {"X-Guest-Token": c.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def tg(telegram_id, name):
    return {"X-Bot-Key": "test-bot-key", "X-Telegram-Id": str(telegram_id), "X-Telegram-Name": quote(name)}


def me(c, code, who):
    return c.get(f"/api/v1/queues/{code}/entries/me", headers=who).json()


def test_queue_survives_restart(server):
    c = server()
    egor, igor = guest(c, "Егор"), guest(c, "Игорь")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)
    anna = tg(1001, "Анна")
    c.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=anna)
    before = me(c, code, anna)

    c2 = server()  # перезапуск: всё читается из базы
    after = me(c2, code, anna)  # токены гостей и Telegram — те же
    assert (after["id"], after["position"], after["number"]) == (before["id"], 3, before["number"])
    assert me(c2, code, igor)["position"] == 2
    names = [e["name"] for e in c2.get(f"/api/v1/queues/{code}/entries", headers=egor).json()]
    assert names == ["Егор", "Игорь", "Анна"]


def test_actions_after_restart_keep_order_and_rights(server):
    c = server()
    egor, igor = guest(c, "Егор"), guest(c, "Игорь")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)

    c2 = server()
    first = me(c2, code, egor)["id"]
    assert c2.patch(f"/api/v1/entries/{first}", json={"status": "served"}, headers=igor).status_code == 403
    assert c2.patch(f"/api/v1/entries/{first}", json={"status": "served"}, headers=egor).status_code == 200
    late = guest(c2, "Анна")
    c2.post(f"/api/v1/queues/{code}/entries", json={}, headers=late)

    c3 = server()
    assert me(c3, code, igor)["position"] == 1 and me(c3, code, late)["position"] == 2


def test_t8_restart_does_not_repeat_notification(server):
    """Т8: перезапуск отправщика — уведомление не приходит второй раз."""
    bot = {"X-Bot-Key": "test-bot-key"}
    c = server()
    egor = guest(c, "Егор")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=tg(1001, "Анна"))
    c.patch(f"/api/v1/entries/{me(c, code, egor)['id']}", json={"status": "served"}, headers=egor)
    [n] = c.get("/api/v1/notifications", headers=bot).json()
    c.patch(f"/api/v1/notifications/{n['id']}", json={"status": "sent"}, headers=bot)

    c2 = server()
    assert c2.get("/api/v1/notifications", headers=bot).json() == []
    c2.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=tg(1001, "Анна"))
    assert c2.get("/api/v1/notifications", headers=bot).json() == []


def test_pending_notification_is_sent_after_restart(server):
    bot = {"X-Bot-Key": "test-bot-key"}
    c = server()
    egor = guest(c, "Егор")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=tg(1001, "Анна"))
    c.patch(f"/api/v1/entries/{me(c, code, egor)['id']}", json={"status": "served"}, headers=egor)

    c2 = server()  # отправщик упал до отправки — после перезапуска уведомление всё ещё ждёт
    assert [n["type"] for n in c2.get("/api/v1/notifications", headers=bot).json()] == ["first"]


def test_take_over_timer_survives_restart(server, clock):
    c = server()
    egor, igor = guest(c, "Егор"), guest(c, "Игорь")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)
    clock.wait(10)
    c2 = server()
    first = me(c2, code, egor)["id"]
    assert c2.patch(f"/api/v1/entries/{first}", json={"status": "removed"}, headers=igor).status_code == 200


def test_business_queue_staff_and_manual_entry(server):
    c = server()
    owner = guest(c, "Кофейня")
    code = c.post("/api/v1/queues", json={"title": "Кофейня", "type": "business"}, headers=owner).json()[
        "code"
    ]
    c.post(f"/api/v1/queues/{code}/entries", json={"name": "Гость у стойки"}, headers=owner)

    c2 = server()
    called = c2.post(f"/api/v1/queues/{code}/calls", headers=owner)
    assert called.status_code == 201 and called.json()["name"] == "Гость у стойки"


def test_closed_queue_answers_closed_after_restart(server):
    c = server()
    egor = guest(c, "Егор")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.patch(f"/api/v1/queues/{code}", json={"status": "closed"}, headers=egor)
    c2 = server()
    assert c2.get(f"/api/v1/queues/{code}").json()["status"] == "closed"


def test_database_constraint_rolls_back_memory(server, monkeypatch):
    """Ошибка базы отменяет операцию целиком: в памяти не остаётся записи, которой нет в базе."""
    c = server()
    egor, igor = guest(c, "Егор"), guest(c, "Игорь")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    store = c.app.state.store

    def broken(*_):
        raise psycopg.errors.CheckViolation("проверка")

    monkeypatch.setattr(store, "_record", broken)
    monkeypatch.setattr(store, "entry_id", broken)
    with pytest.raises(psycopg.Error):
        c.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)
    monkeypatch.undo()
    assert c.get(f"/api/v1/queues/{code}").json()["waiting"] == 1


def test_feedback_and_stats_from_database(server, clock):
    """Отзывы хранятся в базе; статистика считает всю историю, в том числе давно завершённые очереди."""
    c = server()
    egor, anna = guest(c, "Егор"), tg(1001, "Анна")
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    first = c.post(f"/api/v1/queues/{code}/entries", json={}, headers=egor).json()
    c.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=anna)
    clock.wait(4)
    c.patch(f"/api/v1/entries/{first['id']}", json={"status": "served"}, headers=egor)
    c.patch(f"/api/v1/queues/{code}", json={"status": "closed"}, headers=egor)
    assert c.post("/api/v1/feedback", json={"rating": 5, "text": "Удобно"}, headers=egor).status_code == 201

    clock.wait(60 * 48)  # через двое суток очередь уже не загружается в память
    st = server().get("/api/v1/stats").json()
    assert st["queues"] == 1 and st["joins"] == 2 and st["served"] == 1
    assert st["by_source"] == {"site": 1, "bot": 1}
    assert st["avg_wait_minutes"] == 4.0
    assert st["feedback"]["count"] == 1 and st["feedback"]["last"][0]["text"] == "Удобно"


def test_telegram_login_token_survives_restart(server, monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "sq_test_bot")
    c = server()
    code = c.post("/api/v1/queues", json={"title": "Зачёт", "source": "bot"}, headers=tg(7, "Егор")).json()[
        "code"
    ]
    key = c.post("/api/v1/auth/telegram").json()["key"]
    c.post(f"/api/v1/auth/telegram/{key}/confirm", headers=tg(7, "Егор"))
    token = c.get(f"/api/v1/auth/telegram/{key}").json()["token"]

    c2 = server()  # после перезапуска сайт остаётся в аккаунте Telegram
    mine = c2.get("/api/v1/me/queues", headers={"X-Guest-Token": token}).json()
    assert [q["code"] for q in mine] == [code]
