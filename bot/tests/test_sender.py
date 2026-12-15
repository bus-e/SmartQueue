"""Отправщик уведомлений (З17) и удаление не пришедшего (З16) — с настоящим API в том же процессе."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx

from app.main import create_app
from app.store import MemoryStore
from smartqueue_bot import main as bot
from smartqueue_bot import sender
from smartqueue_bot.client import Api


class FakeBot:
    def __init__(self, fail_for=()):
        self.sent: list[tuple[int, str]] = []
        self.fail_for = set(fail_for)

    async def send_message(self, chat_id, text, **kwargs):
        if chat_id in self.fail_for:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        self.sent.append((chat_id, text))


class Chat:
    def __init__(self):
        self.sent: list[tuple[str, object]] = []

    async def send_message(self, text, parse_mode=None, reply_markup=None):
        self.sent.append((text, reply_markup))


class Callback:
    def __init__(self, data):
        self.data, self.answers, self.edits = data, [], []

    async def answer(self, text=None, show_alert=False):
        self.answers.append(text)

    async def edit_message_text(self, text, parse_mode=None, reply_markup=None):
        self.edits.append((text, reply_markup))


def setup(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    server = create_app(MemoryStore())
    return server, Api("http://test", "k", transport=httpx.ASGITransport(app=server))


async def queue_with_two(api):
    q = await api.create("Зачёт", "regular", 1, "Егор")
    await api.join(q["code"], 2, "Анна")
    await api.join(q["code"], 3, "Илья")
    return q["code"]


def test_sender_delivers_once(monkeypatch):
    _, api = setup(monkeypatch)

    async def scenario():
        code = await queue_with_two(api)
        egor = await api.me(code, 1, "Егор")
        await api.set_status(egor["id"], "served", 1, "Егор")
        fake = FakeBot()
        assert await sender.send_pending(fake, api) == 1
        assert fake.sent[0][0] == 2 and "Ваша очередь" in fake.sent[0][1] and code in fake.sent[0][1]
        assert await sender.send_pending(fake, api) == 0  # подтверждённое не уходит второй раз

    asyncio.run(scenario())


def test_sender_retries_then_gives_up(monkeypatch):
    server, api = setup(monkeypatch)

    async def scenario():
        code = await queue_with_two(api)
        egor = await api.me(code, 1, "Егор")
        await api.set_status(egor["id"], "served", 1, "Егор")
        blocked = FakeBot(fail_for={2})
        for _ in range(3):
            assert await sender.send_pending(blocked, api) == 0
        assert await api.pending_notifications() == []
        assert [n.status for n in server.state.store.outbox] == ["failed"]

    asyncio.run(scenario())


def test_manager_removes_no_show(monkeypatch):
    _, api = setup(monkeypatch)
    app = SimpleNamespace(bot_data={"api": api})

    async def scenario():
        code = await queue_with_two(api)
        chat = Chat()
        cb = Callback(f"w:{code}")
        egor = SimpleNamespace(id=1, full_name="Егор", username=None)
        upd = SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=cb)
        await bot.button(upd, SimpleNamespace(application=app, user_data={}))
        text, markup = chat.sent[-1]
        buttons = [b.callback_data for row in markup.inline_keyboard for b in row]
        assert "Анна" in text and len(buttons) == 2  # себя убрать нельзя

        cb2 = Callback(buttons[0])
        upd2 = SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=cb2)
        await bot.button(upd2, SimpleNamespace(application=app, user_data={}))
        assert cb2.answers == ["Убрали из очереди"]
        assert (await api.me(code, 3, "Илья"))["position"] == 2

    asyncio.run(scenario())


def test_participant_sees_no_remove_buttons(monkeypatch):
    _, api = setup(monkeypatch)
    app = SimpleNamespace(bot_data={"api": api})

    async def scenario():
        code = await queue_with_two(api)
        chat, cb = Chat(), Callback(f"w:{code}")
        anna = SimpleNamespace(id=2, full_name="Анна", username=None)
        await bot.button(
            SimpleNamespace(effective_user=anna, effective_chat=chat, callback_query=cb),
            SimpleNamespace(application=app, user_data={}),
        )
        assert chat.sent[-1][1] is None

    asyncio.run(scenario())
