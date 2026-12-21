"""Бот: тексты и кнопки (модульно) и обращения к настоящему API в одном процессе (интеграционно)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore
from smartqueue_bot.client import Api, ApiError
from smartqueue_bot.picture import draw, is_dark
from smartqueue_bot.views import card, people, who

NOW = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
Q = {"code": "K7M2QX", "title": "Очередь к 304 ауд.", "status": "open", "waiting": 4, "now_serving": "Максим"}


def entry(**kw):
    base = {"id": 7, "position": 3, "ahead": 2, "status": "waiting", "can_next": False, "take_over_at": None}
    return base | kw


# ---------------------------------------------------------------- тексты
def test_people_forms():
    assert [people(n) for n in (1, 2, 5, 11, 22)] == [
        "1 человек",
        "2 человека",
        "5 человек",
        "11 человек",
        "22 человека",
    ]


def test_card_waiting_like_mockup():
    pic, text, kb = card(Q | {"then": "Дарья", "notify_before": 1}, entry(), NOW)
    assert pic == ("num", "03", "Ты третий", "у двери Максим,\nпотом Дарья", "wait")
    assert (
        text
        == "Очередь к 304 ауд. Напишу, когда перед тобой останется один.\nКод для новых: <code>K7M2QX</code>"
    )
    assert ("QR-код", "q:K7M2QX") in kb[1]
    assert kb == [
        [("Кто в очереди", "w:K7M2QX"), ("Обновить", "r:K7M2QX")],
        [("QR-код", "q:K7M2QX"), ("Выйти", "l:7")],
    ]


def test_card_shows_wait_minutes():
    _, text, _ = card(Q | {"notify_before": 2}, entry(eta_minutes=12), NOW)
    assert text.startswith("Очередь к 304 ауд. Ждать примерно <b>12 мин.</b> Напишу, когда")
    _, text, _ = card(Q, entry(position=2, ahead=1, eta_minutes=4), NOW)
    assert "Ждать примерно <b>4 мин.</b>" in text
    _, text, _ = card(Q, entry(eta_minutes=None), NOW)  # данных мало — не показываем
    assert "Ждать" not in text


def test_card_next_and_first():
    pic, text, _ = card(Q, entry(position=2, ahead=1), NOW)
    assert pic[2:4] == ("Ты следующий", "") and text.startswith("Подходи к двери 304.")
    pic, text, kb = card(Q, entry(position=1, ahead=0, can_next=True), NOW)
    assert pic == ("num", "01", "Твоя очередь", "ты управляешь", "lead")
    assert text.startswith("Зайди. Когда выйдешь — нажми «Следующий».")
    assert kb == [
        [("Следующий", "n:7")],
        [("Кто в очереди", "w:K7M2QX"), ("QR-код", "q:K7M2QX")],
        [("Выйти", "l:7")],
    ]
    assert "Код для новых: <code>K7M2QX</code>" in text  # стоит один — новому человеку нужен код


def test_take_over_card_only_after_ten_minutes():
    later = (NOW + timedelta(minutes=3)).isoformat()
    pic, _, kb = card(Q, entry(position=2, ahead=1, take_over_at=later, first_id=5), NOW)
    assert pic[0] == "num" and all("t:" not in d for row in kb for _, d in row)
    due = (NOW - timedelta(minutes=2)).isoformat()
    pic, text, kb = card(Q, entry(position=2, ahead=1, take_over_at=due, first_id=5), NOW)
    assert (
        pic == ("ring", "12", "Максим молчит\n12 минут")
        and text == "Если первый уже прошёл — забери управление."
    )
    assert kb == [[("Забрать управление", "t:5"), ("Подождать", "r:K7M2QX")]]


def test_operator_card_has_qr_and_console():
    pic, text, kb = card(Q | {"role": "owner"}, None, NOW, created=True)
    assert pic == ("qr", "K7M2QX") and text.startswith("Готово, ты оператор")
    assert kb == [
        [("Вызвать следующего", "c:K7M2QX")],
        [("+ Вручную", "m:K7M2QX"), ("Операторы", "o:K7M2QX")],
        [("Закрыть очередь", "x:K7M2QX")],
    ]
    pic, text, kb = card(Q | {"status": "closed"}, None, NOW)
    assert "завершена" in text and kb == [] and pic[-1] == "closed"


def test_console_shows_current_and_next():
    es = [
        {"id": 1, "number": 1, "status": "called", "name": "Камень"},
        {"id": 2, "number": 2, "status": "waiting", "name": "Булыга"},
        {"id": 3, "number": 3, "status": "waiting", "name": "Иван"},
    ]
    pic, text, _ = card(Q | {"role": "owner"}, None, NOW, entries=es)
    assert pic == ("num", "01", "Сейчас: Камень", "следующий — Булыга", "next")
    assert "Сейчас: <b>№1 Камень</b>" in text and "Следующий: <b>№2 Булыга</b>" in text and "№3 Иван" in text
    pic, text, _ = card(Q | {"role": "owner"}, None, NOW, entries=es[1:])
    assert pic[2] == "Следующий: Булыга" and "Сейчас" not in text


def test_first_sees_who_is_next():
    _, text, _ = card(Q | {"then": "Анна"}, entry(position=1, ahead=0, can_next=True), NOW)
    assert "Следующий — <b>Анна</b>" in text


def test_card_not_joined_and_escaping():
    _, text, kb = card(Q | {"title": "<b>Зачёт</b>"}, None, NOW)
    assert "&lt;b&gt;Зачёт" in text and kb == [[("Встать в очередь", "j:K7M2QX")]]


def test_pictures_are_png():
    for pic in (
        card(Q, entry(), NOW)[0],
        ("ring", "10", "Максим молчит\n10 минут"),
        ("qr", "B3XR8N"),
    ):
        png = draw(pic, "https://t.me/sq_bot?start=K7M2QX", NOW)
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000
        assert png != draw(pic, "https://t.me/sq_bot?start=K7M2QX", NOW.replace(hour=20))  # вечером тёмная


def test_theme_by_moscow_sun():
    # 15 декабря в Москве восход около 08:56, закат около 16:00 (по МСК)
    day = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)  # 12:00 МСК
    assert not is_dark(day)
    assert is_dark(day.replace(hour=14))  # 17:00 МСК — уже темно
    assert is_dark(day.replace(hour=4))  # 07:00 МСК — ещё темно


def test_who_hides_other_names():
    es = [entry(id=1, position=1, name=None), entry(id=2, position=2, name="Егор", is_me=True)]
    text = who(Q, es)
    assert "1. участник" in text and "2. Егор ← ты" in text


# ---------------------------------------------------------------- бот + настоящий API
@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    return create_app(MemoryStore())


def bot_api(server, key="k"):
    return Api("http://test", key, transport=httpx.ASGITransport(app=server))


def test_t4_site_and_bot_share_one_queue(server):
    site = TestClient(server)
    token = site.post("/api/v1/auth/guest", json={"name": "Егор"}).json()["token"]
    egor = {"X-Guest-Token": token}
    code = site.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]

    async def scenario():
        a = bot_api(server)
        anna = await a.join(code, 1001, "Анна")  # Анна встаёт через бота
        ilya = await a.join(code, 1002, "Илья")
        assert (anna["position"], ilya["position"]) == (2, 3)
        await a.set_status(anna["id"], "left", 1001, "Анна")  # Анна выходит в боте
        me = await a.me(code, 1002, "Илья")
        assert me["position"] == 2
        assert await a.me(code, 1001, "Анна") is None
        await a.close()

    asyncio.run(scenario())
    # сайт видит ту же очередь
    seen = site.get(f"/api/v1/queues/{code}/entries", headers=egor).json()
    assert [(e["name"], e["source"]) for e in seen] == [("Егор", "site"), ("Илья", "bot")]


def test_bot_creates_queue_and_calls(server):
    async def scenario():
        a = bot_api(server)
        q = await a.create("Кофейня", "business", 1, "Оператор")
        await a.join(q["code"], 2, "Гость")
        called = await a.call_next(q["code"], 1, "Оператор")
        assert called["status"] == "called"
        with pytest.raises(ApiError) as e:
            await a.call_next(q["code"], 2, "Гость")
        assert e.value.status == 403
        await a.close()

    asyncio.run(scenario())


def test_wrong_bot_key_is_rejected(server):
    async def scenario():
        a = bot_api(server, key="wrong")
        with pytest.raises(ApiError) as e:
            await a.create("Зачёт", "regular", 1, "Егор")
        assert e.value.status == 401
        await a.close()

    asyncio.run(scenario())
