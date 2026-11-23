"""WebSocket очереди (З11): сервер сообщает об изменении, клиент после события сам запрашивает своё место."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "test-bot-key")
    return TestClient(create_app(MemoryStore()))


def guest(client, name):
    return {"X-Guest-Token": client.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def create(client, who):
    return client.post("/api/v1/queues", json={"title": "Зачёт"}, headers=who).json()["code"]


def test_websocket_reports_changes(client):
    egor, igor = guest(client, "Егор"), guest(client, "Игорь")
    code = create(client, egor)
    with client.websocket_connect(f"/api/v1/ws/queues/{code}") as ws:
        assert ws.receive_json() == {"event": "position", "waiting": 1}  # текущее состояние сразу
        client.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)
        assert ws.receive_json() == {"event": "position", "waiting": 2}
        client.patch(f"/api/v1/queues/{code}", json={"status": "closed"}, headers=egor)
        assert ws.receive_json()["event"] == "closed"


def test_websocket_unknown_queue(client):
    with client.websocket_connect("/api/v1/ws/queues/K7M2QX") as ws:
        assert ws.receive_json()["event"] == "error"
