"""Вход на сайт через Telegram: сайт берёт ключ, бот подтверждает, сайт получает токен пользователя."""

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
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(clock, monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    monkeypatch.setenv("BOT_USERNAME", "sq_test_bot")
    return TestClient(create_app(MemoryStore(clock)))


def bot(telegram_id, name):
    return {"X-Bot-Key": "k", "X-Telegram-Id": str(telegram_id), "X-Telegram-Name": quote(name)}


def test_site_sees_bot_queues_after_login(client):
    # в боте Егор создал очередь
    code = client.post(
        "/api/v1/queues", json={"title": "Зачёт", "source": "bot"}, headers=bot(7, "Егор")
    ).json()["code"]

    start = client.post("/api/v1/auth/telegram").json()
    key = start["key"]
    assert start["link"] == f"https://t.me/sq_test_bot?start=login_{key}"
    assert client.get(f"/api/v1/auth/telegram/{key}").json() == {"status": "waiting"}

    # гость не может подтвердить чужой вход — только бот
    guest = {"X-Guest-Token": client.post("/api/v1/auth/guest", json={"name": "Х"}).json()["token"]}
    assert client.post(f"/api/v1/auth/telegram/{key}/confirm", headers=guest).status_code == 403

    assert (
        client.post(f"/api/v1/auth/telegram/{key}/confirm", headers=bot(7, "Егор")).json()["name"] == "Егор"
    )
    done = client.get(f"/api/v1/auth/telegram/{key}").json()
    assert done["status"] == "ok" and done["user"]["name"] == "Егор"

    # с этим токеном на сайте — те же очереди, что в боте
    mine = client.get("/api/v1/me/queues", headers={"X-Guest-Token": done["token"]}).json()
    assert [q["code"] for q in mine] == [code]
    # ключ одноразовый
    assert client.get(f"/api/v1/auth/telegram/{key}").status_code == 404


def test_login_key_expires(client, clock):
    key = client.post("/api/v1/auth/telegram").json()["key"]
    clock.t += timedelta(minutes=11)
    assert client.post(f"/api/v1/auth/telegram/{key}/confirm", headers=bot(7, "Егор")).status_code == 404
    assert client.get(f"/api/v1/auth/telegram/{key}").status_code == 404


def test_login_needs_bot_username(client, monkeypatch):
    monkeypatch.delenv("BOT_USERNAME")
    assert client.post("/api/v1/auth/telegram").status_code == 409
