"""Тексты и кнопки бота. Чистые функции — без Telegram и сети, поэтому проверяются модульными тестами.

Кнопка — пара (подпись, callback_data). callback_data короткая: «действие:аргумент».
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape

Button = tuple[str, str]
Keyboard = list[list[Button]]


def ordinal(n: int) -> str:
    return f"{n}-й"


def people(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} человек"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} человека"
    return f"{n} человек"


def _due(iso: str | None, now: datetime) -> bool:
    return bool(iso) and datetime.fromisoformat(iso) <= now  # type: ignore[arg-type]


def wait_hint(me: dict) -> str:
    eta = me.get("eta_minutes")
    return f"\nПримерно {eta} мин." if eta else ""


ORDINAL = {
    3: "третий",
    4: "четвёртый",
    5: "пятый",
    6: "шестой",
    7: "седьмой",
    8: "восьмой",
    9: "девятый",
    10: "десятый",
}


def card(queue: dict, me: dict | None, now: datetime | None = None) -> tuple[str, Keyboard]:
    """Подпись к картинке-карточке и кнопки — как в макете бота."""
    now = now or datetime.now(timezone.utc)
    code, title = queue["code"], escape(queue["title"])
    head = f"<b>{title}</b> · <code>{code}</code>"

    if queue["status"] == "closed":
        return f"{head}\n\nОчередь завершена.", []

    if queue.get("role") in ("owner", "operator"):
        text = f"{head}\n\nТы оператор. В очереди — {people(queue['waiting'])}. Пульт — в кнопках ниже."
        kb: Keyboard = [
            [("Вызвать следующего", f"c:{code}")],
            [("+ Вручную", f"m:{code}"), ("Кто в очереди", f"w:{code}")],
        ]
        if queue["role"] == "owner":
            kb.append([("Закрыть очередь", f"x:{code}")])
        else:
            kb.append([("Обновить", f"r:{code}")])
        return text, kb

    if me is None:
        text = f"{head}\n\nВ очереди — {people(queue['waiting'])}. Встанешь?"
        return text, [[("Встать в очередь", f"j:{code}")]]

    eid, pos = me["id"], me["position"]
    kb = [[("Кто в очереди", f"w:{code}"), ("Обновить", f"r:{code}")], [("Выйти", f"l:{eid}")]]
    if me["status"] == "called":
        text = f"{head}\n\n🔔 <b>Тебя вызывают.</b> Подходи."
    elif pos == 1 and me.get("can_next"):
        text = f"{head}\n\n<b>Твоя очередь.</b> Зайди. Когда выйдешь — нажми «Следующий»."
        kb = [[("Следующий", f"n:{eid}")], [("Кто в очереди", f"w:{code}"), ("Выйти", f"l:{eid}")]]
    elif pos == 1:
        text = f"{head}\n\n<b>Ты первый.</b> Тебя скоро вызовут."
    else:
        ahead = me["ahead"]
        text = f"{head}\n\nТы <b>{ordinal(pos)}</b>. Перед тобой — {people(ahead)}.{wait_hint(me)}"
        if queue.get("now_serving"):
            text += f"\nСейчас у двери: {escape(queue['now_serving'])}."
        if pos == 2:
            text += "\nПодходи к двери."
        else:
            text += f"\nНапишу, когда перед тобой останется {people(queue.get('notify_before') or 1)}."
        if _due(me.get("take_over_at"), now):
            text += (
                "\n\nПервый не нажимает «Следующий» больше 10 минут. Если он уже прошёл — забери управление."
            )
            kb.insert(0, [("Забрать управление", f"t:{me['first_id']}"), ("Подождать", f"r:{code}")])
    return text, kb


def picture(queue: dict, me: dict | None, now: datetime | None = None) -> tuple[str, str, str, str]:
    """Что нарисовать на карточке: цифры, заголовок, пояснение, состояние (цвет)."""
    now = now or datetime.now(timezone.utc)
    title, waiting = queue["title"], queue.get("waiting", 0)
    if queue["status"] == "closed":
        return "--", "Очередь завершена", title, "closed"
    if queue.get("role") in ("owner", "operator"):
        return f"{waiting:02d}", "Пульт оператора", f"{title} · в очереди {people(waiting)}", "operator"
    if me is None:
        return f"{waiting:02d}", "Встанешь?", f"{title} · в очереди {people(waiting)}", "wait"
    pos = me["position"] or 1
    if me["status"] == "called":
        return f"{me.get('number', pos) % 100:02d}", "Тебя вызывают", f"{title} · подходи", "next"
    if pos == 1 and me.get("can_next"):
        return "01", "Твоя очередь", "ты управляешь", "lead"
    if pos == 1:
        return "01", "Ты первый", f"{title} · скоро вызовут", "lead"
    if _due(me.get("take_over_at"), now):
        return f"{pos:02d}", "Первый молчит 10 минут", "если он уже прошёл — забери управление", "next"
    if pos == 2:
        return "02", "Ты следующий", f"{title} · подходи к двери", "next"
    eta = f" · примерно {me['eta_minutes']} мин" if me.get("eta_minutes") else ""
    name = ORDINAL.get(pos, f"{pos}-й")
    return f"{pos % 100:02d}", f"Ты {name}", f"{title} · перед тобой {people(me['ahead'])}{eta}", "wait"


def who(queue: dict, entries: list[dict]) -> str:
    """Список очереди. Имена других видят только управляющие — остальным «участник»."""
    lines = [f"<b>{escape(queue['title'])}</b> · кто в очереди:"]
    for e in entries:
        name = escape(e["name"]) if e.get("name") else "участник"
        mark = " ← ты" if e.get("is_me") else ""
        state = " (вызван)" if e["status"] == "called" else ""
        lines.append(f"{e['position'] or '·'}. {name}{state}{mark}")
    if len(lines) == 1:
        lines.append("пока никого")
    return "\n".join(lines)


def remove_buttons(manager: bool, entries: list[dict]) -> Keyboard:
    """Управляющий может убрать из очереди не пришедшего — по кнопке на человека, кроме себя."""
    if not manager:
        return []
    return [
        [(f"Убрать: {e['position'] or '·'}. {e.get('name') or 'участник'}", f"d:{e['id']}")]
        for e in entries
        if not e.get("is_me")
    ]


MENU_JOIN, MENU_NEW, MENU_MY, MENU_FEEDBACK = (
    "Встать по коду",
    "Создать очередь",
    "Мои очереди",
    "Оставить отзыв",
)
MENU = [[MENU_JOIN, MENU_NEW], [MENU_MY, MENU_FEEDBACK]]

HELP = (
    "Я помогаю стоять в очереди, не стоя под дверью.\n\n"
    "• Чтобы встать — отсканируй QR у двери или просто пришли мне код очереди сообщением: "
    "6 символов, например <code>K7M2QX</code>.\n"
    "• Чтобы создать свою очередь — кнопка «Создать очередь».\n"
    "• Твои очереди и отзыв — тоже кнопками внизу."
)
JOIN_ASK = "Пришли код очереди — 6 символов, он написан на двери рядом с QR. Например: <code>K7M2QX</code>"
NOTIFY_ASK = "За сколько человек до очереди предупреждать участников?"
NOTIFY_KB: Keyboard = [[(str(n), f"nb:{n}") for n in (1, 2, 3, 5)]]
MANUAL_ASK = "Как записать человека? Пришли имя, например «Мария Петровна»."

FEEDBACK_ASK = "Как тебе SmartQueue? Оцени от 1 до 5."
FEEDBACK_KB: Keyboard = [[(str(n), f"fb:{n}") for n in range(1, 6)]]
FEEDBACK_SKIP_KB: Keyboard = [[("Без текста", "fs:")]]


def feedback_text_ask(rating: int) -> str:
    stars = "★" * rating + "☆" * (5 - rating)
    return (
        f"Оценка: {stars}\n\nНапиши одним сообщением, что понравилось и что мешало. Или нажми «Без текста»."
    )


FEEDBACK_THANKS = "Спасибо! Отзыв записан — мы его прочитаем."
