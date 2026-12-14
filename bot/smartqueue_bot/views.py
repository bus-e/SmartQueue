"""Тексты и кнопки бота. Чистые функции — без Telegram и сети, поэтому проверяются модульными тестами.

Кнопка — пара (подпись, callback_data). callback_data короткая: «действие:аргумент».
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from html import escape

Button = tuple[str, str]
Keyboard = list[list[Button]]


def people(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} человек"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} человека"
    return f"{n} человек"


def _due(iso: str | None, now: datetime) -> bool:
    return bool(iso) and datetime.fromisoformat(iso) <= now  # type: ignore[arg-type]


ORDINAL = {
    1: "первый",
    2: "второй",
    3: "третий",
    4: "четвёртый",
    5: "пятый",
    6: "шестой",
    7: "седьмой",
    8: "восьмой",
    9: "девятый",
    10: "десятый",
}
FEW = {1: "один", 2: "двое", 3: "трое", 4: "четверо", 5: "пятеро"}

# что нарисовать на карточке:
#   ("num", цифры, заголовок, пояснение, состояние) — номер из точек;
#   ("ring", минуты, заголовок) — «первый молчит»;
#   ("qr", код) — QR и код новой очереди
Picture = tuple[str, ...]
Card = tuple[Picture, str, Keyboard]

STAFF_CREATED = "Готово, ты оператор. Повесь QR у стойки — пульт в кнопках ниже."
REGULAR_CREATED = (
    "Готово! Повесь QR у двери — по нему встают в очередь. "
    "Ты первый: зайди, а когда выйдешь — нажми «Следующий»."
)


def _room(title: str) -> str:
    """«Очередь к 304 ауд.» → « 304» — для «Подходи к двери 304»."""
    m = re.search(r"\d{2,4}", title)
    return f" {m.group()}" if m else ""


def _minutes_since(iso: str, now: datetime) -> int:
    """Сколько минут первый молчит: 10 минут до take_over_at и сколько прошло после."""
    return 10 + max(0, int((now - datetime.fromisoformat(iso)).total_seconds() // 60))


def card(queue: dict, me: dict | None, now: datetime | None = None, created: bool = False) -> Card:
    """Карточка очереди по макету бота: картинка, подпись под ней и кнопки."""
    now = now or datetime.now(timezone.utc)
    code, raw = queue["code"], queue["title"]
    title = escape(raw)
    head = title if title.endswith((".", "!", "?")) else title + "."  # «Очередь к 304 ауд.» без второй точки
    waiting = queue.get("waiting", 0)

    if queue["status"] == "closed":
        return ("num", "--", "Очередь завершена", raw, "closed"), f"{head} Очередь завершена.", []

    if queue.get("role") in ("owner", "operator"):
        text = STAFF_CREATED if created else f"{head} В очереди — {people(waiting)}. Пульт — в кнопках ниже."
        kb: Keyboard = [
            [("Вызвать следующего", f"c:{code}")],
            [("+ Вручную", f"m:{code}"), ("Операторы", f"o:{code}")],
            [("Закрыть очередь", f"x:{code}")]
            if queue["role"] == "owner"
            else [("Кто в очереди", f"w:{code}")],
        ]
        return ("qr", code), text, kb

    if me is None:
        pic: Picture = (
            "num",
            f"{waiting % 100:02d}",
            "Встанешь?",
            f"{raw} · в очереди {people(waiting)}",
            "wait",
        )
        return pic, f"{head} В очереди — {people(waiting)}.", [[("Встать в очередь", f"j:{code}")]]

    eid, pos = me["id"], me["position"] or 1
    kb = [[("Кто в очереди", f"w:{code}"), ("Обновить", f"r:{code}")], [("Выйти", f"l:{eid}")]]

    if me["status"] == "called":
        pic = ("num", f"{me.get('number', pos) % 100:02d}", "Тебя вызывают", "подходи", "next")
        return pic, f"{head} Тебя вызывают — подходи.", kb

    if pos == 1 and me.get("can_next"):
        kb = [[("Следующий", f"n:{eid}")], [("Кто в очереди", f"w:{code}"), ("Выйти", f"l:{eid}")]]
        if created:
            return ("qr", code), REGULAR_CREATED, kb
        return (
            ("num", "01", "Твоя очередь", "ты управляешь", "lead"),
            "Зайди. Когда выйдешь — нажми «Следующий».",
            kb,
        )

    if pos == 1:
        return ("num", "01", "Ты первый", "скоро вызовут", "lead"), f"{head} Тебя вызовут следующим.", kb

    take = me.get("take_over_at")
    if take and _due(take, now):
        first = queue.get("now_serving") or "Первый"
        pic = ("ring", str(_minutes_since(take, now)), f"{first} молчит\n{_minutes_since(take, now)} минут")
        kb = [[("Забрать управление", f"t:{me['first_id']}"), ("Подождать", f"r:{code}")]]
        return pic, "Если он уже прошёл — забери управление.", kb

    if pos == 2:
        where = f"к двери{_room(raw)}" if queue.get("type", "regular") == "regular" else "к стойке"
        return ("num", "02", "Ты следующий", "", "next"), f"Подходи {where}.", kb

    if queue.get("now_serving") and queue.get("then"):
        sub = f"у двери {queue['now_serving']},\nпотом {queue['then']}"
    else:
        sub = f"перед тобой {people(me['ahead'])}"
    n = queue.get("notify_before") or 1
    text = f"{head} Напишу, когда перед тобой останется {FEW.get(n, people(n))}."
    pic = ("num", f"{pos % 100:02d}", f"Ты {ORDINAL.get(pos, f'{pos}-й')}", sub, "wait")
    return pic, text, kb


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
TITLE_ASK = "Как назвать очередь?"
TYPE_KB: Keyboard = [[("Обычная", "nt:regular"), ("Бизнес", "nt:business")]]


def type_chosen(kind: str) -> Keyboard:
    """Кнопки вида очереди после выбора: выбранная с галочкой, как в макете."""
    return [
        [
            (t + (" ✓" if v == kind else ""), "ok:" if v == kind else "ok:-")
            for t, v in (("Обычная", "regular"), ("Бизнес", "business"))
        ]
    ]


def operators_text(queue: dict, info: dict, link: str | None) -> str:
    lines = [f"<b>{escape(queue['title'])}</b> · операторы:"]
    for o in info["operators"]:
        role = " — владелец" if o["role"] == "owner" else ""
        lines.append(f"• {escape(o['name'])}{role}{' (ты)' if o.get('is_me') else ''}")
    if link:
        lines.append(f"\nЧтобы добавить оператора, перешли ему ссылку:\n{link}")
    return "\n".join(lines)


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
