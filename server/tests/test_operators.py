"""Операторы бизнес-очереди: приглашение владельца (кнопка «Операторы» в боте) и имя второго в очереди."""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "test-bot-key")
    return TestClient(create_app(MemoryStore()))


def tg(telegram_id, name):
    return {"X-Bot-Key": "test-bot-key", "X-Telegram-Id": str(telegram_id), "X-Telegram-Name": quote(name)}


def test_owner_invites_operator(client):
    owner, olga, ivan = tg(1, "Егор"), tg(2, "Ольга"), tg(3, "Иван")
    code = client.post("/api/v1/queues", json={"title": "Кофейня", "type": "business"}, headers=owner).json()[
        "code"
    ]
    info = client.get(f"/api/v1/queues/{code}/operators", headers=owner).json()
    assert info["operators"] == [{"name": "Егор", "role": "owner", "is_me": True}] and info["invite"]

    # без ключа или с чужим ключом оператором не стать
    assert (
        client.post(f"/api/v1/queues/{code}/operators", json={"invite": "x"}, headers=olga).status_code == 403
    )
    r = client.post(f"/api/v1/queues/{code}/operators", json={"invite": info["invite"]}, headers=olga)
    assert r.status_code == 201 and r.json()["role"] == "operator"

    # оператор видит список, но не ключ; вызывает следующего
    seen = client.get(f"/api/v1/queues/{code}/operators", headers=olga).json()
    assert seen["invite"] is None and [p["name"] for p in seen["operators"]] == ["Егор", "Ольга"]
    client.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=ivan)
    assert client.post(f"/api/v1/queues/{code}/calls", headers=olga).status_code == 201
    assert client.get(f"/api/v1/queues/{code}").json()["now_called"] == 1  # табло «сейчас №1»
    assert client.get(f"/api/v1/queues/{code}/operators", headers=ivan).status_code == 403


def test_queue_shows_who_is_next_at_the_door(client):
    code = client.post(
        "/api/v1/queues", json={"title": "304", "type": "regular"}, headers=tg(1, "Максим")
    ).json()["code"]
    for i, name in ((2, "Дарья"), (3, "Илья")):
        client.post(f"/api/v1/queues/{code}/entries", json={"source": "bot"}, headers=tg(i, name))
    q = client.get(f"/api/v1/queues/{code}").json()
    assert (q["now_serving"], q["then"]) == ("Максим", "Дарья")
