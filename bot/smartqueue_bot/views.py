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
SHARE = (
    "Покажи этот QR тем, кто подходит, — или назови код <code>{code}</code>. "
    "По нему встают в очередь в боте или на сайте."
)


def share(code: str) -> str:
    """Строка с кодом под карточкой участника: подошёл новый человек — назови ему код."""
    return f"\nКод для новых: <code>{code}</code>"


REGULAR_CREATED = (
    "Готово! Повесь QR у двери — по нему встают в очередь. "
    "Ты в начале очереди: зайди, а когда выйдешь — нажми «Следующий»."
)


def _room(title: str) -> str:
    """«Очередь к 304 ауд.» → « 304» — для «Подходи к двери 304»."""
    m = re.search(r"\d{2,4}", title)
    return f" {m.group()}" if m else ""


def _minutes_since(iso: str, now: datetime) -> int:
    """Сколько минут первый молчит: 10 минут до take_over_at и сколько прошло после."""
    return 10 + max(0, int((now - datetime.fromisoformat(iso)).total_seconds() // 60))


def _eta(me: dict) -> str:
    """Сколько примерно ждать (замечание #17); сервер считает по последним проходам."""
    eta = me.get("eta_minutes")
    return f" Ждать примерно <b>{eta} мин.</b>" if eta else ""


def _who(e: dict) -> str:
    return f"№{e['number']} {escape(e.get('name') or 'участник')}"


def console(queue: dict, entries: list[dict], created: bool) -> tuple[Picture, str]:
    """Пульт бизнес-очереди: кто вызван, кто следующий и кто дальше — с именами, в том числе ручными."""
    code = queue["code"]
    called = [e for e in entries if e["status"] == "called"]
    waiting = [e for e in entries if e["status"] == "waiting"]
    now_e = called[-1] if called else None
    nxt = waiting[0] if waiting else None
    lines = [f"<b>{escape(queue['title'])}</b>"]
    if created:
        lines = [STAFF_CREATED]
    if now_e:
        lines.append(f"Сейчас: <b>{_who(now_e)}</b>")
    lines.append(f"Следующий: <b>{_who(nxt)}</b>" if nxt else "Следующего нет — очередь пуста.")
    rest = waiting[1:6]
    if rest:
        more = f" и ещё {people(len(waiting) - 6)}" if len(waiting) > 6 else ""
        lines.append("Дальше: " + ", ".join(_who(e) for e in rest) + more)
    lines.append(f"В очереди — {people(len(waiting))}.")
    text = "\n".join(lines)
    if created or (now_e is None and nxt is None):
        return ("qr", code), text
    if now_e:
        sub = f"следующий — {nxt.get('name') or 'участник'}" if nxt else "больше никого"
        return (
            "num",
            f"{now_e['number'] % 100:02d}",
            f"Сейчас: {now_e.get('name') or 'участник'}",
            sub,
            "next",
        ), text
    assert nxt is not None
    sub = f"в очереди {people(len(waiting))}"
    return (
        "num",
        f"{nxt['number'] % 100:02d}",
        f"Следующий: {nxt.get('name') or 'участник'}",
        sub,
        "wait",
    ), text


def card(
    queue: dict,
    me: dict | None,
    now: datetime | None = None,
    created: bool = False,
    entries: list[dict] | None = None,
) -> Card:
    """Карточка очереди по макету бота: картинка, подпись под ней и кнопки."""
    now = now or datetime.now(timezone.utc)
    code, raw = queue["code"], queue["title"]
    title = escape(raw)
    head = title if title.endswith((".", "!", "?")) else title + "."  # «Очередь к 304 ауд.» без второй точки
    waiting = queue.get("waiting", 0)

    if queue["status"] == "closed":
        return ("num", "--", "Очередь завершена", raw, "closed"), f"{head} Очередь завершена.", []

    if queue.get("role") in ("owner", "operator"):
        board, text = console(queue, entries or [], created)
        kb: Keyboard = [
            [("Вызвать следующего", f"c:{code}")],
            [("+ Вручную", f"m:{code}"), ("Операторы", f"o:{code}")],
            [("Закрыть очередь", f"x:{code}")]
            if queue["role"] == "owner"
            else [("Кто в очереди", f"w:{code}")],
        ]
        return board, text, kb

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
    kb = [
        [("Кто в очереди", f"w:{code}"), ("Обновить", f"r:{code}")],
        [("QR-код", f"q:{code}"), ("Выйти", f"l:{eid}")],
    ]

    if me["status"] == "called":
        pic = ("num", f"{me.get('number', pos) % 100:02d}", "Тебя вызывают", "подходи", "next")
        return pic, f"{head} Тебя вызывают — подходи." + share(code), kb

    if pos == 1 and me.get("can_next"):
        kb = [
            [("Следующий", f"n:{eid}")],
            [("Кто в очереди", f"w:{code}"), ("QR-код", f"q:{code}")],
            [("Выйти", f"l:{eid}")],
        ]
        if created:
            return ("qr", code), REGULAR_CREATED, kb
        after = (
            f"\nСледующий — <b>{escape(queue['then'])}</b>."
            if queue.get("then")
            else "\nЗа тобой пока никого."
        )
        lead: Picture = ("num", "01", "Твоя очередь", "ты управляешь", "lead")
        return lead, "Зайди. Когда выйдешь — нажми «Следующий»." + after + share(code), kb

    if pos == 1:
        text = f"{head} Тебя вызовут следующим."
        if queue.get("now_called"):
            text += f" Сейчас вызван №{queue['now_called']}."
        return ("num", "01", "Ты первый", "скоро вызовут", "lead"), text + share(code), kb

    take = me.get("take_over_at")
    if take and _due(take, now):
        first = queue.get("now_serving") or "Первый"
        pic = ("ring", str(_minutes_since(take, now)), f"{first} молчит\n{_minutes_since(take, now)} минут")
        kb = [[("Забрать управление", f"t:{me['first_id']}"), ("Подождать", f"r:{code}")]]
        return pic, "Если первый уже прошёл — забери управление.", kb

    if pos == 2:
        if queue.get("type", "regular") == "regular":
            text = f"Подходи к двери{_room(raw)}."
            if queue.get("now_serving"):
                text += f" Сейчас у двери — {escape(queue['now_serving'])}, потом ты."
        else:
            text = "Подходи к стойке — ты следующий."
            if queue.get("now_called"):
                text += f" Сейчас вызван №{queue['now_called']}."
        return ("num", "02", "Ты следующий", "", "next"), text + _eta(me) + share(code), kb

    if queue.get("now_serving") and queue.get("then"):
        sub = f"у двери {queue['now_serving']},\nпотом {queue['then']}"
    elif queue.get("now_called"):
        sub = f"сейчас вызван №{queue['now_called']},\nперед тобой {people(me['ahead'])}"
    else:
        sub = f"перед тобой {people(me['ahead'])}"
    n = queue.get("notify_before") or 1
    text = f"{head}{_eta(me)} Напишу, когда перед тобой останется {FEW.get(n, people(n))}."
    pic = ("num", f"{pos % 100:02d}", f"Ты {ORDINAL.get(pos, f'{pos}-й')}", sub, "wait")
    return pic, text + share(code), kb


def who(queue: dict, entries: list[dict]) -> str:
    """Список очереди. Имена видят управляющие и участники; если имени нет — «участник»."""
    lines = [f"<b>{escape(queue['title'])}</b> · кто в очереди:"]
    for e in entries:
        name = escape(e["name"]) if e.get("name") else "участник"
        mark = " ← ты" if e.get("is_me") else ""
        state = " (вызвали)" if e["status"] == "called" else ""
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
LOGIN_DONE = (
    "✅ Готово, {name}! Вход на сайт SmartQueue через Telegram выполнен — вернись во вкладку с сайтом.\n"
    "Там те же очереди, что здесь."
)
TYPE_KB: Keyboard = [[("Обычная", "nt:regular"), ("Бизнес", "nt:business")]]


def type_chosen(kind: str) -> Keyboard:
    """Кнопки вида очереди после выбора: выбранная с галочкой, как в макете."""
    return [
        [
            (t + (" ✓" if v == kind else ""), "ok:" if v == kind else "ok:-")
            for t, v in (("Обычная", "regular"), ("Бизнес", "business"))
        ]
    ]


NOTIFY_ASK = (
    "За сколько человек до тебя предупреждать участников?\n"
    "Если идти далеко — например, из столовой, — выбери побольше."
)
NOTIFY_CHOICES = (1, 2, 3, 5)


def notify_kb(kind: str, chosen: int | None = None) -> Keyboard:
    """Порог уведомления при создании очереди (замечание #15): «за N человек до тебя»."""
    return [
        [
            (str(n) + (" ✓" if n == chosen else ""), f"nb:{kind}:{n}" if chosen is None else "ok:")
            for n in NOTIFY_CHOICES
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
