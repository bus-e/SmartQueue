"""Telegram-бот SmartQueue.

Вход по ссылке из QR: t.me/<бот>?start=K7M2QX → /start K7M2QX. Код можно прислать и просто текстом.
Карточка очереди — картинка с номером из точек и кнопки под ней (как в макете); кнопки обновляют
ту же карточку, а не присылают новую. Главное меню — кнопки внизу экрана, команды не нужны.

Отзыв: /feedback (или ссылка t.me/<бот>?start=feedback со страницы очереди) → оценка 1–5 → текст или /skip.

Уведомления: отправщик (sender.py) раз в секунду забирает с сервера неотправленные и шлёт их в чат.

Переменные окружения: TELEGRAM_BOT_TOKEN, BOT_KEY (тот же, что у сервера), API_URL (по умолчанию http://api:8000).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from html import escape

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    ReplyKeyboardMarkup,
    Update,
    User,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from smartqueue_bot import sender
from smartqueue_bot.client import Api, ApiError
from smartqueue_bot.picture import draw
from smartqueue_bot.views import (
    FEEDBACK_ASK,
    FEEDBACK_KB,
    FEEDBACK_SKIP_KB,
    FEEDBACK_THANKS,
    HELP,
    JOIN_ASK,
    LOGIN_DONE,
    MANUAL_ASK,
    MENU,
    MENU_FEEDBACK,
    MENU_JOIN,
    MENU_MY,
    MENU_NEW,
    NOTIFY_ASK,
    SHARE,
    TITLE_ASK,
    TYPE_KB,
    Keyboard,
    card,
    feedback_text_ask,
    notify_kb,
    operators_text,
    remove_buttons,
    type_chosen,
    who,
)

log = logging.getLogger("smartqueue.bot")
CODE = re.compile(r"^\s*([A-HJ-NP-Za-hj-np-z2-9]{6})\s*$")


# цвета кнопок, как в макете: «Следующий» — синяя, «Вызвать следующего» и «Забрать управление» — зелёные
STYLE = {"n": "primary", "c": "success", "t": "success", "ok": "success", "xx": "danger"}


def button_of(text: str, data: str) -> InlineKeyboardButton:
    style = STYLE.get(data.partition(":")[0]) if data != "ok:-" else None
    return InlineKeyboardButton(text, callback_data=data, api_kwargs={"style": style} if style else None)


def markup(kb: Keyboard) -> InlineKeyboardMarkup | None:
    if not kb:
        return None
    return InlineKeyboardMarkup([[button_of(t, d) for t, d in row] for row in kb])


def bot_link(ctx: ContextTypes.DEFAULT_TYPE, start: str) -> str:
    """Ссылка «открыть бота с параметром» — в QR и в приглашении операторов."""
    username = (
        os.environ.get("BOT_USERNAME")
        or getattr(getattr(ctx, "bot", None), "username", None)
        or "SmartQueueBot"
    )
    return f"https://t.me/{username}?start={start}"


def ident(update: Update) -> tuple[int, str]:
    u: User | None = update.effective_user
    assert u is not None
    return u.id, u.full_name or u.username or "Гость"


def state(ctx: ContextTypes.DEFAULT_TYPE) -> dict:
    assert ctx.user_data is not None
    return ctx.user_data


async def say(update: Update, text: str, kb: Keyboard | None = None) -> None:
    chat = update.effective_chat
    assert chat is not None
    await chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=markup(kb or []))


def api(ctx: ContextTypes.DEFAULT_TYPE) -> Api:
    return ctx.application.bot_data["api"]


async def show(
    update: Update, ctx: ContextTypes.DEFAULT_TYPE, code: str, join: bool = False, created: bool = False
) -> None:
    """Карточка очереди: картинка, подпись и кнопки. Кнопки обновляют ту же карточку."""
    tg_id, name = ident(update)
    a = api(ctx)
    try:
        if join:
            await a.join(code, tg_id, name)
        q = await a.queue(code, tg_id, name)
        q.update(next((x for x in await a.my_queues(tg_id, name) if x["code"] == q["code"]), {}))
        me = await a.me(code, tg_id, name)
        staff = q.get("role") in ("owner", "operator")
        entries = await a.entries(code, tg_id, name) if staff and q["status"] == "open" else []
    except ApiError as e:
        if update.callback_query:
            await update.callback_query.answer(e.message, show_alert=True)
        else:
            await say(update, f"⚠️ {e.message}")
        return
    pic, text, kb = card(q, me, created=created, entries=entries)
    png = draw(pic, bot_link(ctx, q["code"]))
    if update.callback_query and not created:
        try:
            await update.callback_query.edit_message_media(
                InputMediaPhoto(png, caption=text, parse_mode=ParseMode.HTML), reply_markup=markup(kb)
            )
            return
        except BadRequest as e:
            if "not modified" in str(e):
                return
            # прежнее сообщение было текстом — присылаем карточку заново
    chat = update.effective_chat
    assert chat is not None
    await chat.send_photo(png, caption=text, parse_mode=ParseMode.HTML, reply_markup=markup(kb))


# ---------------------------------------------------------------- команды
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if ctx.args and CODE.match(ctx.args[0]):
        await show(update, ctx, ctx.args[0].upper(), join=True)
    elif ctx.args and ctx.args[0].startswith("login_"):
        tg_id, name = ident(update)
        try:
            who = await api(ctx).confirm_login(ctx.args[0][6:], tg_id, name)
        except ApiError as e:
            await say(update, f"⚠️ {e.message}")
            return
        await menu(update, LOGIN_DONE.format(name=escape(who["name"])))
    elif ctx.args and ctx.args[0].startswith("op_") and ctx.args[0].count("_") == 2:
        _, code, invite = ctx.args[0].split("_")
        tg_id, name = ident(update)
        try:
            await api(ctx).become_operator(code.upper(), invite, tg_id, name)
        except ApiError as e:
            await say(update, f"⚠️ {e.message}")
            return
        await show(update, ctx, code.upper())
    elif ctx.args and ctx.args[0] == "feedback":
        await feedback(update, ctx)
    else:
        await menu(update, HELP)


async def menu(update: Update, text: str) -> None:
    """Сообщение с главным меню кнопками внизу экрана."""
    chat = update.effective_chat
    assert chat is not None
    kb = ReplyKeyboardMarkup(MENU, resize_keyboard=True, is_persistent=True)
    await chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=kb)


async def new(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    state(ctx)["await"] = "title"
    await say(update, TITLE_ASK)


async def feedback(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    state(ctx)["await"] = None
    await say(update, FEEDBACK_ASK, FEEDBACK_KB)


async def send_feedback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, comment: str) -> None:
    st = state(ctx)
    rating = st.pop("rating", None)
    st["await"] = None
    if rating is None:
        await say(update, FEEDBACK_ASK, FEEDBACK_KB)
        return
    tg_id, name = ident(update)
    try:
        await api(ctx).feedback(rating, comment.strip()[:1000], tg_id, name)
    except ApiError as e:
        await say(update, f"⚠️ {e.message}")
        return
    await say(update, FEEDBACK_THANKS)


async def skip(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if state(ctx).get("await") == "feedback":
        await send_feedback(update, ctx, "")
    else:
        await say(update, HELP)


async def my(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    tg_id, name = ident(update)
    qs = await api(ctx).my_queues(tg_id, name)
    if not qs:
        await say(update, "Ты пока не в очереди. Пришли код или /new.")
        return
    kb = [[(f"{q['title']} · {q['code']}", f"r:{q['code']}")] for q in qs]
    await say(update, "Твои очереди:", kb)


async def text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message.text if update.message and update.message.text else ""
    st = state(ctx)
    if msg == MENU_JOIN:
        st["await"] = None
        await say(update, JOIN_ASK)
    elif msg == MENU_NEW:
        await new(update, ctx)
    elif msg == MENU_MY:
        st["await"] = None
        await my(update, ctx)
    elif msg == MENU_FEEDBACK:
        await feedback(update, ctx)
    elif st.get("await") == "feedback":
        await send_feedback(update, ctx, msg)
    elif st.get("await") == "manual":
        st["await"] = None
        tg_id, name = ident(update)
        try:
            await api(ctx).add_manual(st["code"], msg.strip()[:50], tg_id, name)
        except ApiError as e:
            await say(update, f"⚠️ {e.message}")
            return
        await show(update, ctx, st["code"])
    elif st.get("await") == "title":
        st["await"], st["title"] = None, msg.strip()[:50]
        await say(
            update,
            "Какая очередь?\n• Обычная — управляет первый в очереди.\n• Бизнес — вызывает оператор.",
            TYPE_KB,
        )
    elif m := CODE.match(msg):
        await show(update, ctx, m.group(1).upper(), join=True)
    else:
        await menu(update, HELP)


# ---------------------------------------------------------------- кнопки
async def button(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    cq = update.callback_query
    assert cq is not None
    action, _, arg = (cq.data or "").partition(":")
    tg_id, name = ident(update)
    a = api(ctx)
    try:
        if action == "ok":  # уже выбранный вид очереди
            await cq.answer()
            return
        if action == "nt":  # вид очереди выбран — спросить порог уведомления
            await cq.answer()
            await cq.edit_message_reply_markup(markup(type_chosen(arg)))
            await say(update, NOTIFY_ASK, notify_kb(arg))
            return
        if action == "nb":  # порог выбран — создать очередь
            kind, _, n = arg.partition(":")
            st = state(ctx)
            q = await a.create(st.get("title") or "Очередь", kind, tg_id, name, notify_before=int(n))
            st["await"] = None
            await cq.answer("Очередь создана")
            await cq.edit_message_reply_markup(markup(notify_kb(kind, int(n))))
            await show(update, ctx, q["code"], created=True)
            return
        if action == "o":
            q = await a.queue(arg, tg_id, name)
            info = await a.operators(arg, tg_id, name)
            link = bot_link(ctx, f"op_{arg}_{info['invite']}") if info.get("invite") else None
            await cq.answer()
            await say(update, operators_text(q, info, link))
            return
        if action == "q":  # QR очереди — показать тем, кто подходит
            await cq.answer()
            chat = update.effective_chat
            assert chat is not None
            png = draw(("qr", arg), bot_link(ctx, arg))
            await chat.send_photo(png, caption=SHARE.format(code=arg), parse_mode=ParseMode.HTML)
            return
        if action == "fb":
            st = state(ctx)
            st["rating"], st["await"] = max(1, min(5, int(arg))), "feedback"
            await cq.answer()
            await cq.edit_message_text(
                feedback_text_ask(st["rating"]),
                parse_mode=ParseMode.HTML,
                reply_markup=markup(FEEDBACK_SKIP_KB),
            )
            return
        if action == "fs":
            await cq.answer()
            await send_feedback(update, ctx, "")
            return
        if action == "m":
            st = state(ctx)
            st["await"], st["code"] = "manual", arg
            await cq.answer()
            await say(update, MANUAL_ASK)
            return
        if action == "w":
            q = await a.queue(arg, tg_id, name)
            q.update(next((x for x in await a.my_queues(tg_id, name) if x["code"] == q["code"]), {}))
            entries = await a.entries(arg, tg_id, name)
            mine = next((e for e in entries if e.get("is_me")), None)
            manager = q.get("role") in ("owner", "operator") or bool(mine and mine.get("can_next"))
            await cq.answer()
            await say(update, who(q, entries), remove_buttons(manager, entries))
            return
        if action == "d":
            entry = await a.set_status(int(arg), "removed", tg_id, name)
            await cq.answer("Убрали из очереди")
            await cq.edit_message_text(f"Убрали из очереди: №{entry['number']}.")
            return
        if action in ("l", "n", "t"):
            status = {"l": "left", "n": "served", "t": "removed"}[action]
            entry = await a.set_status(int(arg), status, tg_id, name)
            await cq.answer(
                {"l": "Ты больше не в очереди", "n": "Очередь сдвинулась", "t": "Управление у тебя"}[action]
            )
            code = entry["code"]
        elif action == "c":
            # «Вызвать следующего»: предыдущий вызванный обслужен, вызываем первого ждущего
            for e in await a.entries(arg, tg_id, name):
                if e["status"] == "called":
                    await a.set_status(e["id"], "served", tg_id, name)
            called = await a.call_next(arg, tg_id, name)
            await cq.answer(f"Вызвали №{called['number']} {called.get('name') or ''}".strip())
            code = arg
        elif action == "x":  # сначала подтверждение — чтобы не закрыть очередь случайным нажатием
            await cq.answer("Точно закрыть? Все в очереди получат уведомление.", show_alert=True)
            sure = [[("Да, закрыть очередь", f"xx:{arg}"), ("Отмена", f"r:{arg}")]]
            await cq.edit_message_reply_markup(markup(sure))
            return
        elif action == "xx":
            await a.close_queue(arg, tg_id, name)
            await cq.answer("Очередь закрыта")
            code = arg
        else:  # r, j
            await cq.answer()
            code = arg
        await show(update, ctx, code, join=action == "j")
    except ApiError as e:
        await cq.answer(e.message, show_alert=True)


def open_button(code: str) -> InlineKeyboardMarkup | None:
    return markup([[("Открыть очередь", f"r:{code}")]])


async def start_sender(app: Application) -> None:
    app.bot_data["sender"] = asyncio.create_task(sender.run(app.bot, app.bot_data["api"], open_button))


async def stop_sender(app: Application) -> None:
    task = app.bot_data.get("sender")
    if task:
        task.cancel()


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Любая неожиданная ошибка (например, сервер не отвечает) — человеку понятный ответ, а не тишина."""
    log.error("ошибка обработки: %s", ctx.error, exc_info=ctx.error)
    if not isinstance(update, Update):
        return
    text = "⚠️ Сервер SmartQueue сейчас не отвечает. Попробуй через минуту."
    try:
        if update.callback_query:
            await update.callback_query.answer(text, show_alert=True)
        elif update.effective_chat:
            await update.effective_chat.send_message(text)
    except Exception:  # noqa: BLE001 — сообщить не удалось, остаётся запись в журнале
        pass


def build(token: str, api_url: str, bot_key: str) -> Application:
    app = Application.builder().token(token).post_init(start_sender).post_shutdown(stop_sender).build()
    app.bot_data["api"] = Api(api_url, bot_key)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("new", new))
    app.add_handler(CommandHandler("my", my))
    app.add_handler(CommandHandler("feedback", feedback))
    app.add_handler(CommandHandler("skip", skip))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text))
    app.add_error_handler(on_error)
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # адреса запросов к Telegram содержат токен бота
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = build(token, os.environ.get("API_URL", "http://api:8000"), os.environ["BOT_KEY"])
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
