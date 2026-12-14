"""Отзывы (POST /feedback) и статистика активности (GET /api/v1/stats, страница /stats)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)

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
    return TestClient(create_app(MemoryStore(clock)))


def guest(c, name):
    return {"X-Guest-Token": c.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def tg(telegram_id, name):
    return {"X-Bot-Key": "test-bot-key", "X-Telegram-Id": str(telegram_id), "X-Telegram-Name": quote(name)}


def test_feedback_needs_login_and_valid_rating(client):
    assert client.post("/api/v1/feedback", json={"rating": 5}).status_code == 401
    egor = guest(client, "Егор")
    assert client.post("/api/v1/feedback", json={"rating": 0}, headers=egor).status_code == 422
    assert client.post("/api/v1/feedback", json={"rating": 6}, headers=egor).status_code == 422
    assert (
        client.post("/api/v1/feedback", json={"rating": 4, "text": "x" * 1001}, headers=egor).status_code
        == 422
    )
    r = client.post("/api/v1/feedback", json={"rating": 4, "text": "  удобно  "}, headers=egor)
    assert r.status_code == 201 and r.json()["text"] == "удобно"


def test_stats_counts_activity_and_feedback(client, clock):
    egor, anna = guest(client, "Егор"), tg(1001, "Анна")
    code = client.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    first = client.post(f"/api/v1/queues/{code}/entries", json={}, headers=egor).json()
    client.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=anna)
    clock.wait(6)
    client.patch(f"/api/v1/entries/{first['id']}", json={"status": "served"}, headers=egor)
    client.post("/api/v1/feedback", json={"rating": 5, "text": "Не стоял под дверью"}, headers=egor)
    client.post("/api/v1/feedback", json={"rating": 3, "source": "bot"}, headers=anna)

    st = client.get("/api/v1/stats").json()
    assert st["queues"] == 1 and st["joins"] == 2 and st["users"] == 2
    assert st["served"] == 1 and st["waiting"] == 1
    assert st["by_source"] == {"site": 1, "bot": 1}
    assert st["avg_wait_minutes"] == 6.0
    assert st["notifications"]  # уведомления о подходе очереди попали в журнал
    assert sum(d["joins"] for d in st["days"]) == 2 and len(st["days"]) == 14
    fb = st["feedback"]
    assert fb["count"] == 2 and fb["avg_rating"] == 4.0 and fb["ratings"]["5"] == 1
    assert [q["text"] for q in fb["last"]] == ["Не стоял под дверью"]  # без текста в цитаты не попадает


def test_stats_page_shows_numbers_without_names(client):
    egor = guest(client, "Егор Секретный")
    code = client.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    client.post(f"/api/v1/queues/{code}/entries", json={}, headers=egor)
    client.post("/api/v1/feedback", json={"rating": 5, "text": "<b>супер</b>"}, headers=egor)
    page = client.get("/stats")
    assert page.status_code == 200
    html = page.text
    assert "Статистика сервиса" in html and "Сайт" in html
    assert "&lt;b&gt;супер&lt;/b&gt;" in html  # текст отзыва экранирован
    assert "Секретный" not in html


def test_empty_stats(client):
    st = client.get("/api/v1/stats").json()
    assert st["joins"] == 0 and st["avg_wait_minutes"] is None and st["feedback"]["avg_rating"] is None
    assert "Отзывов пока нет" in client.get("/stats").text


def test_qr_page_links_to_feedback(client):
    egor = guest(client, "Егор")
    code = client.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    assert "t.me/smartqueue_test_bot?start=feedback" in client.get(f"/q/{code}").text
