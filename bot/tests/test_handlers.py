"""Обработчики бота целиком: /start с кодом из QR, создание очереди, кнопки «Следующий» и «Выйти».

Вместо Telegram — простые заглушки, вместо сети — настоящий API в том же процессе.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx

from app.main import create_app
from app.store import MemoryStore
from smartqueue_bot import main as bot
from smartqueue_bot.client import Api


class Chat:
    def __init__(self):
        self.sent: list[tuple[str, object]] = []

    async def send_message(self, text, parse_mode=None, reply_markup=None):
        self.sent.append((text, reply_markup))

    async def send_photo(self, photo, caption=None, parse_mode=None, reply_markup=None):
        self.sent.append((caption, reply_markup))


class Callback:
    def __init__(self, data):
        self.data, self.answers, self.edits = data, [], []

    async def answer(self, text=None, show_alert=False):
        self.answers.append(text)

    async def edit_message_text(self, text, parse_mode=None, reply_markup=None):
        self.edits.append((text, reply_markup))

    async def edit_message_reply_markup(self, reply_markup=None):
        self.edits.append((None, reply_markup))

    async def edit_message_media(self, media, reply_markup=None):
        assert media.media  # картинка-карточка
        self.edits.append((media.caption, reply_markup))


def user(uid, name):
    return SimpleNamespace(id=uid, full_name=name, username=None)


def buttons(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []


def setup(monkeypatch):
    monkeypatch.setenv("BOT_KEY", "k")
    server = create_app(MemoryStore())
    api = Api("http://test", "k", transport=httpx.ASGITransport(app=server))
    app = SimpleNamespace(bot_data={"api": api})
    return server, api, app


def ctx(app, args=None, data=None):
    return SimpleNamespace(application=app, args=args or [], user_data=data if data is not None else {})


def test_create_join_next_leave(monkeypatch):
    server, api, app = setup(monkeypatch)

    async def scenario():
        # Егор создаёт очередь: /new → название → «Обычная»
        egor, egor_chat, egor_data = user(1, "Егор"), Chat(), {}
        await bot.new(
            SimpleNamespace(effective_user=egor, effective_chat=egor_chat), ctx(app, data=egor_data)
        )
        msg = SimpleNamespace(text="Зачёт")
        await bot.text(
            SimpleNamespace(effective_user=egor, effective_chat=egor_chat, message=msg),
            ctx(app, data=egor_data),
        )
        cb = Callback("nt:regular")
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=egor_chat, callback_query=cb),
            ctx(app, data=egor_data),
        )
        assert cb.edits[0][1].inline_keyboard[0][0].text == "Обычная ✓"  # выбор отмечен, как в макете
        ask, ask_kb = egor_chat.sent[-1]  # порог уведомления (замечание #15)
        assert ask.startswith("За сколько человек") and buttons(ask_kb) == [
            "nb:regular:1",
            "nb:regular:2",
            "nb:regular:3",
            "nb:regular:5",
        ]
        cb = Callback("nb:regular:3")
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=egor_chat, callback_query=cb),
            ctx(app, data=egor_data),
        )
        assert cb.edits[0][1].inline_keyboard[0][2].text == "3 ✓"
        caption, kb = egor_chat.sent[-1]  # карточка с QR и пультом первого
        assert "Повесь QR" in caption and buttons(kb)[0].startswith("n:")
        code = (await api.my_queues(1, "Егор"))[0]["code"]
        assert (await api.queue(code, 1, "Егор"))["notify_before"] == 3

        # Анна переходит по ссылке из QR: /start CODE
        anna, anna_chat = user(2, "Анна"), Chat()
        await bot.start(
            SimpleNamespace(effective_user=anna, effective_chat=anna_chat, callback_query=None),
            ctx(app, [code]),
        )
        text, markup = anna_chat.sent[-1]
        assert text.startswith("Подходи к двери.") and any(d.startswith("l:") for d in buttons(markup))

        # Егор нажимает «Следующий» — Анна становится первой
        next_btn = next(d for d in buttons(kb) if d.startswith("n:"))
        cb2 = Callback(next_btn)
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=egor_chat, callback_query=cb2), ctx(app)
        )
        assert cb2.answers == ["Очередь сдвинулась"]
        me = await api.me(code, 2, "Анна")
        assert me["position"] == 1 and me["can_next"]

        # Анна выходит кнопкой
        cb3 = Callback(f"l:{me['id']}")
        await bot.button(
            SimpleNamespace(effective_user=anna, effective_chat=anna_chat, callback_query=cb3), ctx(app)
        )
        assert cb3.answers == ["Ты больше не в очереди"]
        await api.close()

    asyncio.run(scenario())


def test_plain_code_and_errors(monkeypatch):
    server, api, app = setup(monkeypatch)

    async def scenario():
        chat = Chat()
        u = SimpleNamespace(effective_user=user(5, "Илья"), effective_chat=chat, callback_query=None)
        await bot.text(SimpleNamespace(**vars(u), message=SimpleNamespace(text="K7M2QX")), ctx(app))
        assert "не найдена" in chat.sent[-1][0]  # такой очереди нет — понятный текст
        await bot.text(SimpleNamespace(**vars(u), message=SimpleNamespace(text="привет")), ctx(app))
        assert "QR" in chat.sent[-1][0]  # непонятный текст — подсказка и меню кнопками
        assert chat.sent[-1][1].keyboard[0][0].text == "Встать по коду"
        await bot.text(SimpleNamespace(**vars(u), message=SimpleNamespace(text="Встать по коду")), ctx(app))
        assert "6 символов" in chat.sent[-1][0]
        await api.close()

    asyncio.run(scenario())


def test_feedback_rating_and_text(monkeypatch):
    server, api, app = setup(monkeypatch)

    async def scenario():
        anna, chat, data = user(7, "Анна"), Chat(), {}
        upd = SimpleNamespace(effective_user=anna, effective_chat=chat, callback_query=None)
        await bot.start(upd, ctx(app, args=["feedback"], data=data))  # ссылка со страницы очереди
        assert buttons(chat.sent[-1][1]) == ["fb:1", "fb:2", "fb:3", "fb:4", "fb:5"]
        cb = Callback("fb:4")
        await bot.button(
            SimpleNamespace(effective_user=anna, effective_chat=chat, callback_query=cb), ctx(app, data=data)
        )
        assert "★★★★☆" in cb.edits[0][0]
        msg = SimpleNamespace(text="Удобно, но хочу видеть время ожидания")
        await bot.text(
            SimpleNamespace(effective_user=anna, effective_chat=chat, message=msg), ctx(app, data=data)
        )
        assert chat.sent[-1][0].startswith("Спасибо")
        # второй отзыв — только оценка, через /skip
        await bot.feedback(upd, ctx(app, data=data))
        cb = Callback("fb:5")
        await bot.button(
            SimpleNamespace(effective_user=anna, effective_chat=chat, callback_query=cb), ctx(app, data=data)
        )
        await bot.button(
            SimpleNamespace(effective_user=anna, effective_chat=chat, callback_query=Callback("fs:")),
            ctx(app, data=data),
        )
        assert chat.sent[-1][0].startswith("Спасибо")
        await api.close()

    asyncio.run(scenario())
    fb = server.state.store.feedback
    assert [(f.rating, f.text, f.source.value) for f in fb] == [
        (4, "Удобно, но хочу видеть время ожидания", "bot"),
        (5, "", "bot"),
    ]


def test_operator_adds_person_manually(monkeypatch):
    server, api, app = setup(monkeypatch)

    async def scenario():
        egor, chat, data = user(1, "Егор"), Chat(), {}
        q = await api.create("Кофейня", "business", 1, "Егор")
        cb = Callback(f"m:{q['code']}")
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=cb), ctx(app, data=data)
        )
        assert "имя" in chat.sent[-1][0]
        msg = SimpleNamespace(text="Мария Петровна")
        await bot.text(
            SimpleNamespace(effective_user=egor, effective_chat=chat, message=msg, callback_query=None),
            ctx(app, data=data),
        )
        names = [e["name"] for e in await api.entries(q["code"], 1, "Егор")]
        assert names == ["Мария Петровна"]
        await api.add_manual(q["code"], "Иван", 1, "Егор")
        for _ in range(2):  # два вызова подряд: Мария обслужена, вызван Иван
            cb = Callback(f"c:{q['code']}")
            await bot.button(
                SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=cb),
                ctx(app, data=data),
            )
        assert cb.answers[0] == "Вызвали №2 Иван"
        assert "Сейчас: <b>№2 Иван</b>" in cb.edits[-1][0]
        assert [e["status"] for e in await api.entries(q["code"], 1, "Егор")] == ["called"]
        assert "Следующий: <b>№1 Мария Петровна</b>" in chat.sent[-1][0]  # пульт показывает, кто следующий
        await api.close()

    asyncio.run(scenario())


def test_operator_invite_link(monkeypatch):
    server, api, app = setup(monkeypatch)
    monkeypatch.setenv("BOT_USERNAME", "sq_test_bot")

    async def scenario():
        egor, chat = user(1, "Егор"), Chat()
        q = await api.create("Кофейня", "business", 1, "Егор")
        await bot.button(
            SimpleNamespace(
                effective_user=egor, effective_chat=chat, callback_query=Callback(f"o:{q['code']}")
            ),
            ctx(app),
        )
        text = chat.sent[-1][0]
        assert "Егор — владелец" in text and "https://t.me/sq_test_bot?start=op_" in text
        start = text.split("start=")[1].strip()

        olga, olga_chat = user(2, "Ольга"), Chat()
        await bot.start(
            SimpleNamespace(effective_user=olga, effective_chat=olga_chat, callback_query=None),
            ctx(app, [start]),
        )
        assert "В очереди — 0 человек" in olga_chat.sent[-1][0]
        assert [x["role"] for x in await api.my_queues(2, "Ольга")] == ["operator"]
        await api.close()

    asyncio.run(scenario())


def test_site_login_through_bot(monkeypatch):
    server, api, app = setup(monkeypatch)
    monkeypatch.setenv("BOT_USERNAME", "sq_test_bot")

    async def scenario():
        site = httpx.AsyncClient(transport=httpx.ASGITransport(app=server), base_url="http://test/api/v1")
        key = (await site.post("/auth/telegram")).json()["key"]
        chat = Chat()
        await bot.start(
            SimpleNamespace(effective_user=user(9, "Егор"), effective_chat=chat, callback_query=None),
            ctx(app, [f"login_{key}"]),
        )
        assert "Вход на сайт" in chat.sent[-1][0]
        done = (await site.get(f"/auth/telegram/{key}")).json()
        assert done["status"] == "ok" and done["user"]["name"] == "Егор"
        await site.aclose()
        await api.close()

    asyncio.run(scenario())


def test_alone_first_can_share_code_and_qr(monkeypatch):
    """Обычная очередь, человек стоит один: в карточке есть код для новых и кнопка «QR-код»."""
    server, api, app = setup(monkeypatch)

    async def scenario():
        egor, chat, data = user(1, "Егор"), Chat(), {}
        q = await api.create("Зачёт", "regular", 1, "Егор")
        code = q["code"]
        refresh = Callback(f"r:{code}")
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=refresh),
            ctx(app, data=data),
        )
        caption, kb = refresh.edits[-1]  # карточка обновилась в том же сообщении
        assert f"Код для новых: <code>{code}</code>" in caption and f"q:{code}" in buttons(kb)

        cb = Callback(f"q:{code}")
        await bot.button(
            SimpleNamespace(effective_user=egor, effective_chat=chat, callback_query=cb), ctx(app)
        )
        caption, _ = chat.sent[-1]  # пришла картинка с QR и кодом
        assert f"<code>{code}</code>" in caption and "QR" in caption
        await api.close()

    asyncio.run(scenario())
