"""Картинки-карточки бота по макету (docs/КТ3/04 Макет интерфейса.pdf, раздел «Telegram-бот»).

Тема — как на сайте: днём светлая, после заката тёмная (восход и закат по Москве).
Три вида карточек:
- номер — номер из точек, как на табло, справа заголовок и пояснение; цвет — состояние:
  ждёшь — лавандовый, ты следующий — изумрудный, ты управляешь — индиго;
- кольцо — «Максим молчит 10 минут»: кольцо с «10'», изумрудная;
- QR — QR-код из точек и код очереди точечным шрифтом.
Шрифт Manrope (лицензия SIL OFL) лежит в fonts/.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import segno
from PIL import Image, ImageDraw, ImageFont

FONT = Path(__file__).parent / "fonts" / "Manrope.ttf"
W, H = 1080, 330
SCALE = 2  # рисуем крупнее и уменьшаем — точки и буквы получаются гладкими

# знаки 5×7 точек, как на табло: цифры и буквы кода очереди
GLYPHS = {
    "0": "01110 10001 10011 10101 11001 10001 01110",
    "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111",
    "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010",
    "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110",
    "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110",
    "9": "01110 10001 10001 01111 00001 00010 01100",
    "-": "00000 00000 00000 11111 00000 00000 00000",
    "A": "01110 10001 10001 11111 10001 10001 10001",
    "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01110 10001 10000 10000 10000 10001 01110",
    "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111",
    "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01110 10001 10000 10111 10001 10001 01111",
    "H": "10001 10001 10001 11111 10001 10001 10001",
    "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001",
    "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001",
    "N": "10001 10001 11001 10101 10011 10001 10001",
    "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101",
    "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110",
    "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110",
    "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 10101 01010",
    "X": "10001 10001 01010 00100 01010 10001 10001",
    "Y": "10001 10001 01010 00100 00100 00100 00100",
    "Z": "11111 00001 00010 00100 01000 10000 11111",
}


@dataclass(frozen=True)
class Look:
    bg: str  # фон карточки
    dot: str  # горящие точки
    faint: str  # погасшие точки
    title: str
    text: str


INK, SOFT = "#F2F1FF", "#DCDAF3"
LIGHT_INK, LIGHT_SOFT = "#1C2238", "#3A3D52"
LIGHT = {
    "wait": Look("#EBE8FB", LIGHT_INK, "#D4D0EC", LIGHT_INK, LIGHT_SOFT),
    "next": Look("#DAF1EB", "#149881", "#BDE2D8", "#149881", LIGHT_SOFT),
    "lead": Look("#E0E5F9", "#3F4CC9", "#C5CCEF", LIGHT_INK, LIGHT_SOFT),
    "closed": Look("#ECEEF3", "#9AA0B4", "#DADDE6", "#5B6180", "#7A8098"),
}
LOOKS = {
    "wait": Look("#1D1A37", "#ECEBFF", "#3A365C", INK, SOFT),
    "next": Look("#0F2926", "#39D0AD", "#1E4A42", "#39D0AD", SOFT),
    "lead": Look("#191E44", "#8B95FF", "#2E3570", INK, SOFT),
    "closed": Look("#1A1E2C", "#5D6380", "#2A2F42", "#AEB4CC", "#8A91AA"),
}


MOSCOW = (55.75, 37.62)


def sun(day: datetime, lat: float = MOSCOW[0], lon: float = MOSCOW[1]) -> tuple[datetime, datetime]:
    """Восход и закат (UTC) по уравнению восхода — та же формула, что на сайте (lib/sun.dart)."""
    r = math.pi / 180
    j = day.timestamp() / 86400 + 2440587.5
    n = round(j - 2451545 + lon / 360)
    js = n - lon / 360
    m = (357.5291 + 0.98560028 * js) % 360
    c = 1.9148 * math.sin(m * r) + 0.02 * math.sin(2 * m * r) + 0.0003 * math.sin(3 * m * r)
    lam = (m + c + 180 + 102.9372) % 360
    jt = 2451545 + js + 0.0053 * math.sin(m * r) - 0.0069 * math.sin(2 * lam * r)
    sd = math.sin(lam * r) * math.sin(23.4397 * r)
    cw = (math.sin(-0.833 * r) - math.sin(lat * r) * sd) / (math.cos(lat * r) * math.cos(math.asin(sd)))
    w = math.acos(max(-1.0, min(1.0, cw))) / r / 360

    def at(jd: float) -> datetime:
        return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(days=jd - 2440587.5)

    return at(jt - w), at(jt + w)


def is_dark(now: datetime | None = None) -> bool:
    """После заката и до восхода — тёмная тема."""
    now = now or datetime.now(timezone.utc)
    rise, set_ = sun(now)
    return now < rise or now >= set_


def _theme(dark: bool) -> dict[str, Look]:
    return LOOKS if dark else LIGHT


def _font(size: int, weight: str) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size * SCALE)
    try:
        f.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass  # без вариаций — обычное начертание
    return f


def _wrap(
    d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: float, lines: int
) -> list[str]:
    out: list[str] = []
    for part in text.split("\n"):
        start = len(out)
        for word in part.split():
            if len(out) > start and d.textlength(out[-1] + " " + word, font=font) <= width:
                out[-1] += " " + word
            else:
                out.append(word)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1].rstrip(".,") + "…"
    return out


def _dots(
    d: ImageDraw.ImageDraw, text: str, x0: float, y0: float, step: float, r: float, look: Look, faint: float
) -> float:
    """Строка знаков из точек; погасшие точки — бледные. Возвращает ширину."""
    x = x0
    for i, ch in enumerate(text):
        for gy, row in enumerate(GLYPHS.get(ch, GLYPHS["-"]).split()):
            for gx, bit in enumerate(row):
                cx, cy = x + gx * step, y0 + gy * step
                rr = r if bit == "1" else faint
                if rr:
                    d.ellipse(
                        (cx - rr, cy - rr, cx + rr, cy + rr), fill=look.dot if bit == "1" else look.faint
                    )
        x += 5 * step
        if i < len(text) - 1:
            if faint:  # промежуток между знаками — тоже бледные точки, как на табло
                for gy in range(7):
                    cy = y0 + gy * step
                    d.ellipse((x - faint, cy - faint, x + faint, cy + faint), fill=look.faint)
            x += step
    return x - x0 - step


def _text(d: ImageDraw.ImageDraw, left: float, title: str, subtitle: str, look: Look, size: int = 54) -> None:
    """Заголовок и пояснение справа, по центру по высоте."""
    s = SCALE
    width = (W - 40) * s - left
    tf, sf = _font(size, "ExtraBold"), _font(33, "SemiBold")
    t = _wrap(d, title, tf, width, 2)
    sub = _wrap(d, subtitle, sf, width, 3) if subtitle else []
    th, sh, gap = int(size * 1.18) * s, 44 * s, 8 * s
    y = (H * s - (len(t) * th + (gap + len(sub) * sh if sub else 0))) // 2
    for line in t:
        d.text((left, y), line, font=tf, fill=look.title)
        y += th
    y += gap
    for line in sub:
        d.text((left, y), line, font=sf, fill=look.text)
        y += sh


def _canvas(look: Look) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W * SCALE, H * SCALE), look.bg)
    return img, ImageDraw.Draw(img)


def _finish(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.resize((W, H), Image.Resampling.LANCZOS).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render(digits: str, title: str, subtitle: str, state: str, dark: bool = True) -> bytes:
    """Карточка с номером: слева две цифры из точек, справа заголовок и пояснение."""
    looks = _theme(dark)
    look = looks.get(state, looks["wait"])
    img, d = _canvas(look)
    s = SCALE
    digits = (digits or "--")[-2:].rjust(2, "0")
    step = 31 * s
    y0 = (H * s - 6 * step) / 2
    width = _dots(d, digits, 64 * s, y0, step, 11.5 * s, look, 3 * s)
    _text(d, 64 * s + width + 72 * s, title, subtitle, look)
    return _finish(img)


def ring(minutes: int, title: str, subtitle: str = "", dark: bool = True) -> bytes:
    """Карточка «первый молчит»: изумрудное кольцо с минутами."""
    look = _theme(dark)["next"]
    ink, soft = (INK, SOFT) if dark else (LIGHT_INK, LIGHT_SOFT)
    img, d = _canvas(look)
    s = SCALE
    cx, cy, r = 150 * s, H * s // 2, 92 * s
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=look.dot, width=17 * s)
    d.text((cx, cy), f"{minutes}'", font=_font(46, "ExtraBold"), fill=ink, anchor="mm")
    _text(d, 300 * s, title, subtitle, Look(look.bg, look.dot, look.faint, ink, soft), size=46)
    return _finish(img)


def qr(link: str, code: str, label: str = "код очереди", dark: bool = True) -> bytes:
    """Карточка новой очереди: QR из точек (ведёт в бота с кодом) и код точечным шрифтом."""
    look = _theme(dark)["wait"]
    img, d = _canvas(look)
    s = SCALE
    matrix = segno.make(link, error="m").matrix
    size = (H - 56) * s
    step = size / len(matrix)
    x0, y0, r = 56 * s, 28 * s, step * 0.42
    for gy, row in enumerate(matrix):
        for gx, bit in enumerate(row):
            if bit:
                cx, cy = x0 + gx * step + step / 2, y0 + gy * step + step / 2
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=look.dot)
    left = x0 + size + 64 * s
    d.text((left, 108 * s), label, font=_font(32, "SemiBold"), fill=look.title)
    _dots(d, code.upper(), left, 172 * s, 11.5 * s, 4.3 * s, look, 0)
    return _finish(img)


def draw(pic: tuple[str, ...], link: str, now: datetime | None = None) -> bytes:
    """Нарисовать карточку по описанию из views.card(); link — ссылка для QR; тема — по солнцу."""
    dark = is_dark(now)
    kind, *args = pic
    if kind == "qr":
        return qr(link, args[0], dark=dark)
    if kind == "ring":
        return ring(int(args[0]), args[1], dark=dark)
    digits, title, subtitle, state = args
    return render(digits, title, subtitle, state, dark=dark)
