"""Картинка-карточка очереди, как в макете: номер из крупных точек, как на табло, цвет — состояние.

Ждёшь — лавандовый, ты следующий или тебя вызывают — изумрудный, ты управляешь — индиго,
пульт оператора — графитовый. После 17:00 и до 8:00 по Москве карточка тёмная.
Шрифт Manrope (лицензия SIL OFL) лежит в fonts/.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = Path(__file__).parent / "fonts" / "Manrope.ttf"
MSK = timezone(timedelta(hours=3))
W, H = 960, 360

# цифры 5×7 точек, как на табло
DIGITS = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
}


@dataclass(frozen=True)
class Palette:
    bg: str
    dot: str
    faint: str
    title: str
    text: str


LIGHT = {
    "wait": Palette("#ECE9FB", "#1C2238", "#D3D0EA", "#1C2238", "#5B6180"),
    "next": Palette("#DDF2EA", "#16A37F", "#BFE3D6", "#16A37F", "#3F5C55"),
    "lead": Palette("#E1E5FB", "#4B5BD6", "#C6CCF2", "#1C2238", "#4A5070"),
    "operator": Palette("#1C2238", "#3CC9A0", "#2D3452", "#FFFFFF", "#AEB4CC"),
    "closed": Palette("#ECEEF3", "#9AA0B4", "#DADDE6", "#5B6180", "#7A8098"),
}
DARK = {
    "wait": Palette("#221F3A", "#F2F0FF", "#3A3658", "#F2F0FF", "#A9A5C8"),
    "next": Palette("#0F2A22", "#3CC9A0", "#1F4237", "#3CC9A0", "#9CC7B8"),
    "lead": Palette("#1E2350", "#8B95FF", "#323A72", "#F2F0FF", "#AEB4E0"),
    "operator": Palette("#12162A", "#3CC9A0", "#252B45", "#FFFFFF", "#9AA0B8"),
    "closed": Palette("#1A1E2C", "#5D6380", "#262B3D", "#AEB4CC", "#7A8098"),
}


def is_dark(now: datetime | None = None) -> bool:
    hour = (now or datetime.now(timezone.utc)).astimezone(MSK).hour
    return hour >= 17 or hour < 8


def _font(size: int, weight: str) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass  # без вариаций — обычное начертание
    return f


def _wrap(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int, lines: int
) -> list[str]:
    out: list[str] = []
    for word in text.split():
        if out and draw.textlength(out[-1] + " " + word, font=font) <= width:
            out[-1] += " " + word
        else:
            out.append(word)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1].rstrip(".,") + "…"
    return out


def render(digits: str, title: str, subtitle: str, state: str, now: datetime | None = None) -> bytes:
    """PNG карточки: слева номер из точек, справа заголовок и пояснение."""
    pal = (DARK if is_dark(now) else LIGHT).get(state, LIGHT["wait"])
    img = Image.new("RGB", (W, H), pal.bg)
    d = ImageDraw.Draw(img)

    digits = (digits or "--")[-2:].rjust(2, "0")
    step, r = 26, 9
    cols, rows = 12, 9  # сетка табло: 2 цифры по 5 точек, промежуток и поля
    x0, y0 = 48, (H - rows * step) // 2 + step // 2
    lit = set()
    for i, ch in enumerate(digits):
        for y, row in enumerate(DIGITS.get(ch, DIGITS["-"])):
            for x, bit in enumerate(row):
                if bit == "1":
                    lit.add((1 + x + i * 6, 1 + y))
    for gy in range(rows):
        for gx in range(cols):
            cx, cy = x0 + gx * step, y0 + gy * step
            on = (gx, gy) in lit
            rr = r if on else 4
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=pal.dot if on else pal.faint)

    left = x0 + cols * step + 24
    width = W - left - 44
    tf, sf = _font(58, "ExtraBold"), _font(30, "Medium")
    t_lines = _wrap(d, title, tf, width, 2)
    s_lines = _wrap(d, subtitle, sf, width, 3)
    block = len(t_lines) * 66 + 10 + len(s_lines) * 40
    y = (H - block) // 2
    for line in t_lines:
        d.text((left, y), line, font=tf, fill=pal.title)
        y += 66
    y += 10
    for line in s_lines:
        d.text((left, y), line, font=sf, fill=pal.text)
        y += 40

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
