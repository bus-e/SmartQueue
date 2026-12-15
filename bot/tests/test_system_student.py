"""Системные тесты сценария студента (З22): сервер, бот с отправщиком и сайт как клиент API — вместе.

Сценарий: QR у двери → страница очереди → встать через бота или сайт → видеть место →
уведомление «пора подходить» → первый нажимает «Следующий» → очередь сдвигается у всех.
Номера — тест-кейсы плана тестирования: Т4, Т5, Т6, Т8, Т9, Т17.
"""

from __future__ import annotations

import asyncio
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import MemoryStore
from smartqueue_bot import sender
from smartqueue_bot.client import Api, ApiError


class Clock:
    """Время сервера: идёт вперёд по-настоящему, но можно «подождать» 10 минут мгновенно."""

    def __init__(self):
        self.shift = timedelta()

    def __call__(self):
        return datetime.now(timezone.utc) + self.shift

    def wait(self, minutes):
        self.shift += timedelta(minutes=minutes)


class Telegram:
    """Вместо Telegram: запоминает, кому и когда ушло сообщение."""

    def __init__(self):
        self.sent: list[tuple[int, str, float]] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text, time.monotonic()))


@pytest.fixture
def system(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    monkeypatch.setenv("BOT_USERNAME", "smartqueue_bot")
    clock = Clock()
    server = create_app(MemoryStore(clock))
    site = TestClient(server)
    bot_api = Api("http://test", "k", transport=httpx.ASGITransport(app=server))
    return site, bot_api, clock


def guest(site, name):
    return {"X-Guest-Token": site.post("/api/v1/auth/guest", json={"name": name}).json()["token"]}


def me(site, code, who):
    return site.get(f"/api/v1/queues/{code}/entries/me", headers=who).json()


def test_student_scenario_end_to_end(system):
    site, bot_api, _ = system
    tg = Telegram()

    async def scenario():
        # Егор создаёт очередь на сайте и вешает QR
        egor = guest(site, "Егор")
        code = site.post("/api/v1/queues", json={"title": "Зачёт 304"}, headers=egor).json()["code"]
        page = site.get(f"/q/{code}")
        assert "https://t.me/smartqueue_bot?start=" + code in page.text

        # по QR: двое через бота, Игорь на сайте
        await bot_api.join(code, 11, "Анна")
        await bot_api.join(code, 12, "Илья")
        igor = guest(site, "Игорь")
        site.post(f"/api/v1/queues/{code}/entries", json={"source": "site"}, headers=igor)
        assert me(site, code, igor)["position"] == 4
        assert (await bot_api.me(code, 12, "Илья"))["position"] == 3

        # Егор прошёл: Анна первая, Игорю (перед ним двое) — «пора подходить» на сайте
        site.patch(f"/api/v1/entries/{me(site, code, egor)['id']}", json={"status": "served"}, headers=egor)
        await sender.send_pending(tg, bot_api)
        assert [(chat, "Ваша очередь" in text) for chat, text, _ in tg.sent] == [(11, True)]
        site_notes = site.get("/api/v1/me/notifications", headers=igor).json()
        assert [n["type"] for n in site_notes] == ["n_ahead"]

        # Анна нажимает «Следующий» в боте — у Игоря на сайте место сдвигается
        anna = await bot_api.me(code, 11, "Анна")
        await bot_api.set_status(anna["id"], "served", 11, "Анна")
        assert me(site, code, igor)["position"] == 2
        await sender.send_pending(tg, bot_api)
        assert tg.sent[-1][0] == 12 and "Ваша очередь" in tg.sent[-1][1]

    asyncio.run(scenario())


def test_t4_bot_leave_reaches_site_within_2_seconds(system):
    site, bot_api, _ = system
    egor = guest(site, "Егор")
    code = site.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    asyncio.run(bot_api.join(code, 11, "Анна"))
    igor = guest(site, "Игорь")
    site.post(f"/api/v1/queues/{code}/entries", json={}, headers=igor)

    with site.websocket_connect(f"/api/v1/ws/queues/{code}") as ws:
        ws.receive_json()  # текущее состояние
        anna = asyncio.run(bot_api.me(code, 11, "Анна"))
        start = time.monotonic()
        asyncio.run(bot_api.set_status(anna["id"], "left", 11, "Анна"))
        assert ws.receive_json()["event"] == "position"
        position = me(site, code, igor)["position"]  # сайт после события сам запрашивает место
        elapsed = time.monotonic() - start
    print(f"Т4: новая позиция на сайте через {elapsed:.2f} с")
    assert position == 2 and elapsed <= 2.0


def test_t5_not_first_cannot_press_next_from_bot(system):
    site, bot_api, _ = system
    egor = guest(site, "Егор")
    code = site.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]

    async def scenario():
        await bot_api.join(code, 11, "Анна")
        first = me(site, code, egor)["id"]
        with pytest.raises(ApiError) as e:
            await bot_api.set_status(first, "served", 11, "Анна")
        assert e.value.status == 403

    asyncio.run(scenario())


def test_t6_double_next_passes_one_person(system):
    site, _, _ = system
    egor = guest(site, "Егор")
    code = site.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]
    others = [guest(site, f"У{i}") for i in range(3)]
    for o in others:
        site.post(f"/api/v1/queues/{code}/entries", json={}, headers=o)
    first = me(site, code, egor)["id"]
    codes: list[int] = []
    barrier = threading.Barrier(2)

    def press():
        barrier.wait()
        codes.append(
            site.patch(f"/api/v1/entries/{first}", json={"status": "served"}, headers=egor).status_code
        )

    threads = [threading.Thread(target=press) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes)[0] == 200 and sorted(codes)[1] in (403, 409)
    assert site.get(f"/api/v1/queues/{code}").json()["waiting"] == 3  # прошёл один


def test_t9_95_percent_sent_within_5_seconds(system):
    """Т9: 100 событий «очередь сдвинулась» — 95% уведомлений отправлены не позже 5 с.
    Доставку Telegram (≤ 15 с) проверяем вручную после развёртывания."""
    site, bot_api, _ = system
    tg = Telegram()
    egor = guest(site, "Егор")
    code = site.post("/api/v1/queues", json={"title": "Нагрузка"}, headers=egor).json()["code"]

    async def scenario():
        for i in range(101):
            await bot_api.join(code, 1000 + i, f"Участник {i}")
        loop = asyncio.create_task(sender.run(tg, bot_api))
        created: dict[int, float] = {}
        first_id, first_tg = me(site, code, egor)["id"], None
        for _ in range(100):  # 100 раз «Следующий»: каждый раз новый первый получает уведомление
            if first_tg is None:
                site.patch(f"/api/v1/entries/{first_id}", json={"status": "served"}, headers=egor)
            else:
                await bot_api.set_status(first_id, "served", first_tg, "")
            now = time.monotonic()
            nxt = next(e for e in await bot_api.entries(code, 1000, "Участник 0") if e["position"] == 1)
            first_id = nxt["id"]
            first_tg = 1000 + nxt["number"] - 2  # номер 2 — первый участник из бота
            created.setdefault(first_tg, now)
            await asyncio.sleep(0.01)
        await asyncio.sleep(sender.INTERVAL * 2)
        loop.cancel()
        delays = [
            t - created[chat] for chat, text, t in tg.sent if "Ваша очередь" in text and chat in created
        ]
        assert len(delays) >= 95
        p95 = statistics.quantiles(delays, n=20)[18]  # 95-й процентиль
        print(f"Т9: {len(delays)} уведомлений, 95% отправлены за {p95:.2f} с, максимум {max(delays):.2f} с")
        assert p95 <= 5.0

    asyncio.run(scenario())


def test_t17_second_takes_control_after_10_minutes(system):
    site, bot_api, clock = system
    egor = guest(site, "Егор")
    code = site.post("/api/v1/queues", json={"title": "Зачёт"}, headers=egor).json()["code"]

    async def scenario():
        await bot_api.join(code, 11, "Анна")
        mine = await bot_api.me(code, 11, "Анна")
        assert mine["take_over_at"] is not None
        clock.wait(5)
        with pytest.raises(ApiError) as early:
            await bot_api.set_status(mine["first_id"], "removed", 11, "Анна")
        assert early.value.status == 403
        clock.wait(5)
        await bot_api.set_status(mine["first_id"], "removed", 11, "Анна")
        assert (await bot_api.me(code, 11, "Анна"))["can_next"] is True

    asyncio.run(scenario())
