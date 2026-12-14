"""Страница очереди по QR и картинка QR-кода.

QR у двери ведёт на {PUBLIC_URL}/q/КОД — лёгкую страницу без установки и входа. На ней название очереди,
сколько ждут и выбор, где стоять: в Telegram-боте или на сайте. Приложение добавится в спринте 4.

Переменные окружения: PUBLIC_URL (адрес сайта, например https://smartqueue.example), BOT_USERNAME.
"""

from __future__ import annotations

import io
import os
from html import escape

import segno
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from app.api import store
from app.domain.model import QueueCode
from app.store import MemoryStore, NotFound

router = APIRouter()


def public_url(request: Request) -> str:
    return os.environ.get("PUBLIC_URL", str(request.base_url)).rstrip("/")


def join_url(request: Request, code: str) -> str:
    return f"{public_url(request)}/q/{code}"


def pretty(code: str) -> str:
    return f"{code[:3]} {code[3:]}"


@router.get("/api/v1/queues/{code}/qr.{fmt}", tags=["очереди"])
def qr_image(code: str, fmt: str, request: Request, s: MemoryStore = Depends(store)) -> Response:
    """QR-код очереди: svg — для сайта и печати, png — для бота."""
    with s.read():
        q = s.queue(code)
    if fmt not in ("svg", "png"):
        raise NotFound("Формат QR: svg или png")
    qr = segno.make(join_url(request, q.code.value), error="m")
    buf = io.BytesIO()
    if fmt == "svg":
        qr.save(buf, kind="svg", scale=8, border=2, dark="#1c2238")
        return Response(buf.getvalue(), media_type="image/svg+xml")
    qr.save(buf, kind="png", scale=10, border=2)
    return Response(buf.getvalue(), media_type="image/png")


PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — SmartQueue</title>
<style>
  :root {{ --page:#eef1f6; --card:#fff; --ink:#1c2238; --soft:#6b7189; --accent:#4b5bd6; --green:#16a37f; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --page:#0e1220; --card:#171c2e; --ink:#e6e9f4; --soft:#8a91aa; --accent:#8b95ff; --green:#3cc9a0; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; min-height:100vh; display:grid; place-items:center; background:var(--page); color:var(--ink);
         font:16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; padding:16px; }}
  main {{ width:100%; max-width:420px; background:var(--card); border-radius:24px; padding:28px 22px;
         box-shadow:0 20px 40px -24px rgba(0,0,0,.35); }}
  .brand {{ font-weight:800; letter-spacing:.02em; color:var(--soft); font-size:14px; }}
  h1 {{ font-size:26px; margin:10px 0 4px; line-height:1.2; }}
  .code {{ font:700 20px/1 ui-monospace, Menlo, monospace; letter-spacing:.12em; color:var(--accent); }}
  .meta {{ color:var(--soft); margin:14px 0 22px; }}
  a.btn {{ display:flex; justify-content:space-between; align-items:center; min-height:56px; padding:0 20px;
          border-radius:16px; text-decoration:none; font-weight:700; margin-top:10px; color:#fff; }}
  .tg {{ background:linear-gradient(180deg,#5b8def,#3b6fd8); }}
  .site {{ background:linear-gradient(180deg,#5d6be8,#4351c9); }}
  .off {{ background:transparent; color:var(--soft) !important; border:1px dashed var(--soft); pointer-events:none; }}
  .closed {{ color:#d0453b; font-weight:700; }}
  .fb {{ display:block; text-align:center; margin-top:18px; color:var(--soft); font-size:14px; }}
</style></head>
<body><main>
  <div class="brand">SmartQueue</div>
  <h1>{title}</h1>
  <div class="code">{pretty}</div>
  {body}
</main></body></html>"""


@router.get("/q/{code}", response_class=HTMLResponse, include_in_schema=False)
def queue_page(code: str, request: Request, s: MemoryStore = Depends(store)) -> HTMLResponse:
    """Страница из QR: где встать в очередь."""
    try:
        with s.read():
            q = s.queue(code)
            title, waiting, closed = q.title, len(q.waiting()), q.status.value == "closed"
    except NotFound:
        body = '<p class="meta">Очередь с таким кодом не найдена. Проверьте код на двери.</p>'
        safe = escape(code.upper()[:6])
        return HTMLResponse(PAGE.format(title="Очередь не найдена", pretty=safe, body=body), status_code=404)

    c = QueueCode.parse(code).value
    if closed:
        body = '<p class="meta closed">Очередь завершена.</p>'
    else:
        bot = os.environ.get("BOT_USERNAME", "")
        links = []
        if bot:
            links.append(
                f'<a class="btn tg" href="https://t.me/{escape(bot)}?start={c}">Встать через Telegram<span>→</span></a>'
            )
        links.append(
            f'<a class="btn site" href="{public_url(request)}/#/q/{c}">Встать на сайте<span>→</span></a>'
        )
        links.append('<a class="btn off">Приложение — скоро</a>')
        word = "человек" if waiting % 10 not in (2, 3, 4) or waiting % 100 in (12, 13, 14) else "человека"
        body = f'<p class="meta">Сейчас в очереди {waiting} {word}. Регистрация не нужна.</p>' + "".join(
            links
        )
        if bot:
            body += f'<a class="fb" href="https://t.me/{escape(bot)}?start=feedback">Оставить отзыв о SmartQueue</a>'
    return HTMLResponse(PAGE.format(title=escape(title), pretty=pretty(c), body=body))
