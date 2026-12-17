"""Push-уведомления сайта (З21): подписка, отправка во все браузеры пользователя, повтор и отказ."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import push
from app.main import create_app
from app.store import MemoryStore

SUB = '{"endpoint": "https://push.example/abc", "keys": {"p256dh": "x", "auth": "y"}}'


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    return TestClient(create_app(MemoryStore()))


def guest(c, name):
    return {"X-Guest-Token": c.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def queue_where_igor_becomes_first(c):
    egor, igor = guest(c, "Егор"), guest(c, "Игорь")
    c.post("/api/v1/me/push", json={"subscription": SUB}, headers=igor)
    code = c.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    c.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)
    first = c.get(f"/api/v1/queues/{code}/entries/me", headers=egor).json()["id"]
    c.patch(f"/api/v1/entries/{first}", json={"status": "served"}, headers=egor)
    return code


def test_public_key_only_when_configured(client, monkeypatch):
    assert client.get("/api/v1/push/key").json() == {"key": None}
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "BPub")
    assert client.get("/api/v1/push/key").json() == {"key": "BPub"}


def test_push_goes_to_browser_once(client):
    code = queue_where_igor_becomes_first(client)
    store = client.app.state.store
    got = []
    assert (
        push.send_pending(store, lambda sub, payload: got.append((sub, payload)), "https://sq.example") == 1
    )
    assert got == [
        (
            SUB,
            {
                "title": "Зачёт",
                "body": "Ваша очередь — заходите. Когда выйдете, нажмите «Следующий».",
                "url": f"https://sq.example/#/q/{code}",
            },
        )
    ]
    assert push.send_pending(store, lambda *_: got.append(None), "https://sq.example") == 0


def test_push_failure_is_retried_then_dropped(client):
    queue_where_igor_becomes_first(client)
    store = client.app.state.store

    def broken(*_):
        raise RuntimeError("410 Gone: подписка устарела")

    for _ in range(3):
        assert push.send_pending(store, broken, "https://sq.example") == 0
    assert [n.status for n in store.outbox] == ["failed"]


def test_sender_starts_only_with_keys(monkeypatch):
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    assert push.start(MemoryStore()) is None


def test_generated_keys_work_for_webpush():
    """Ключи из python -m app.push принимает библиотека отправки (py_vapid) — подпись проходит."""
    from py_vapid import Vapid

    from app.push import generate_keys

    private, public = generate_keys()
    assert len(public) == 87 and public.startswith("B")  # несжатая точка P-256: 65 байт
    token = Vapid.from_string(private).sign(
        {"aud": "https://push.example", "sub": "https://smartqueue.example"}
    )
    assert token["Authorization"].startswith("vapid t=")
