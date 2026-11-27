"""Журнал уведомлений и отправка (З17), время ожидания, страница очереди по QR (З18)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore

BOT = {"X-Bot-Key": "test-bot-key"}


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
def client(clock, monkeypatch):
    monkeypatch.setenv("BOT_KEY", "test-bot-key")
    monkeypatch.setenv("BOT_USERNAME", "smartqueue_test_bot")
    monkeypatch.setenv("PUBLIC_URL", "https://sq.example")
    return TestClient(create_app(MemoryStore(clock)))


def guest(c, name):
    return {"X-Guest-Token": c.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def tg(telegram_id, name):
    return BOT | {"X-Telegram-Id": str(telegram_id), "X-Telegram-Name": quote(name)}


def create(c, who, type="regular"):
    return c.post("/api/v1/queues", json={"title": "Зачёт", "type": type}, headers=who).json()["code"]


def join(c, code, who, source="site"):
    return c.post(f"/api/v1/queues/{code}/entries", json={"source": source}, headers=who).json()


def me(c, code, who):
    return c.get(f"/api/v1/queues/{code}/entries/me", headers=who).json()


def next_(c, code, who):
    return c.patch(f"/api/v1/entries/{me(c, code, who)['id']}", json={"status": "served"}, headers=who)


def pending(c, channel="telegram"):
    return c.get(f"/api/v1/notifications?channel={channel}", headers=BOT).json()


# ---------------------------------------------------------------- журнал и каналы
def test_bot_participant_gets_telegram_notification_with_text(client):
    egor = guest(client, "Егор")
    code = create(client, egor)
    anna, ilya = tg(1001, "Анна"), tg(1002, "Илья")
    join(client, code, anna, "bot")
    join(client, code, ilya, "bot")
    next_(client, code, egor)  # Анна стала первой
    items = pending(client)
    assert [(n["telegram_id"], n["type"]) for n in items] == [(1001, "first")]
    assert items[0]["title"] == "Зачёт" and "Следующий" in items[0]["text"]


def test_n_ahead_text_uses_threshold(client):
    egor = guest(client, "Егор")
    code = create(client, egor)
    for i in range(4):
        join(client, code, tg(2000 + i, f"Участник {i}"), "bot")
    next_(client, code, egor)
    texts = {n["telegram_id"]: n["text"] for n in pending(client)}
    assert texts[2002] == "Перед вами осталось 2 человека. Пора подходить к двери."


def test_sent_notification_is_not_returned_again(client):
    egor = guest(client, "Егор")
    code = create(client, egor)
    join(client, code, tg(1001, "Анна"), "bot")
    next_(client, code, egor)
    [n] = pending(client)
    r = client.patch(f"/api/v1/notifications/{n['id']}", json={"status": "sent"}, headers=BOT)
    assert r.json()["status"] == "sent"
    assert pending(client) == []


def test_failed_three_times_stops_retrying(client):
    egor = guest(client, "Егор")
    code = create(client, egor)
    join(client, code, tg(1001, "Анна"), "bot")
    next_(client, code, egor)
    [n] = pending(client)
    for attempt in (1, 2):
        r = client.patch(f"/api/v1/notifications/{n['id']}", json={"status": "failed"}, headers=BOT)
        assert r.json() == {"id": n["id"], "status": "pending", "attempts": attempt}
    r = client.patch(f"/api/v1/notifications/{n['id']}", json={"status": "failed"}, headers=BOT)
    assert r.json()["status"] == "failed" and pending(client) == []


def test_site_participant_reads_own_notifications_once(client):
    egor, igor = guest(client, "Егор"), guest(client, "Игорь")
    code = create(client, egor)
    join(client, code, igor)
    next_(client, code, egor)
    first = client.get("/api/v1/me/notifications", headers=igor).json()
    assert [n["type"] for n in first] == ["first"]
    assert client.get("/api/v1/me/notifications", headers=igor).json() == []
    assert pending(client) == []  # в Telegram не уходит


def test_push_switches_channel(client):
    egor, igor = guest(client, "Егор"), guest(client, "Игорь")
    r = client.post(
        "/api/v1/me/push", json={"subscription": '{"endpoint": "https://push.example/1"}'}, headers=igor
    )
    assert r.status_code == 201 and r.json() == {"channel": "push"}
    code = create(client, egor)
    join(client, code, igor)
    next_(client, code, egor)
    assert [n["type"] for n in pending(client, "push")] == ["first"]


def test_t8_each_notification_once(client):
    """Т8: повтор действия не создаёт второго уведомления того же вида для той же записи."""
    egor = guest(client, "Егор")
    code = create(client, egor)
    anna = tg(1001, "Анна")
    join(client, code, anna, "bot")
    join(client, code, tg(1002, "Илья"), "bot")
    next_(client, code, egor)
    join(client, code, anna, "bot")  # повторный вход Анны
    assert [n["type"] for n in pending(client) if n["telegram_id"] == 1001] == ["first"]


def test_manual_entry_gets_no_notification(client):
    owner = guest(client, "Кофейня")
    code = create(client, owner, "business")
    client.post(f"/api/v1/queues/{code}/entries", json={"name": "Гость у стойки"}, headers=owner)
    client.post(f"/api/v1/queues/{code}/calls", headers=owner)
    assert client.app.state.store.outbox == []


def test_notifications_need_bot_key(client):
    assert client.get("/api/v1/notifications").status_code == 401
    assert client.get("/api/v1/notifications", headers={"X-Bot-Key": "wrong"}).status_code == 401
    r = client.patch("/api/v1/notifications/999", json={"status": "sent"}, headers=BOT)
    assert r.status_code == 404


# ---------------------------------------------------------------- время ожидания
def test_eta_from_recent_passes(client, clock):
    first = guest(client, "Первый")
    code = create(client, first)
    people = [guest(client, f"У{i}") for i in range(4)]
    for p in people:
        join(client, code, p)
    assert me(client, code, people[3])["eta_minutes"] is None  # проходов ещё не было
    next_(client, code, first)
    clock.wait(4)
    next_(client, code, people[0])
    clock.wait(6)
    next_(client, code, people[1])  # два интервала: 4 и 6 минут — в среднем 5
    q = client.get(f"/api/v1/queues/{code}").json()
    assert q["avg_minutes"] == 5.0
    assert me(client, code, people[3])["eta_minutes"] == 5  # перед ним один человек


# ---------------------------------------------------------------- страница по QR
def test_qr_page_offers_bot_and_site(client):
    code = create(client, guest(client, "Егор"))
    r = client.get(f"/q/{code.lower()}")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert f"https://t.me/smartqueue_test_bot?start={code}" in r.text
    assert f"https://sq.example/#/q/{code}" in r.text
    assert "Сейчас в очереди 1 человек" in r.text


def test_qr_page_unknown_and_closed(client):
    assert client.get("/q/K7M2QX").status_code == 404
    egor = guest(client, "Егор")
    code = create(client, egor)
    client.patch(f"/api/v1/queues/{code}", json={"status": "closed"}, headers=egor)
    r = client.get(f"/q/{code}")
    assert "Очередь завершена" in r.text and "t.me" not in r.text


def test_qr_page_escapes_title(client):
    egor = guest(client, "Егор")
    code = client.post("/api/v1/queues", json={"title": "<script>x</script>"}, headers=egor).json()["code"]
    assert "<script>x" not in client.get(f"/q/{code}").text


def test_qr_images(client):
    code = create(client, guest(client, "Егор"))
    svg = client.get(f"/api/v1/queues/{code}/qr.svg")
    assert svg.status_code == 200 and svg.headers["content-type"] == "image/svg+xml"
    png = client.get(f"/api/v1/queues/{code}/qr.png")
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/api/v1/queues/{code}/qr.gif").status_code == 404
