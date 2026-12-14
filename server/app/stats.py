"""Статистика активности и сводка отзывов: GET /api/v1/stats (JSON) и страница /stats.

Данные берутся из нашей базы: сколько создано очередей, сколько человек встали и через что,
сколько дождались своей очереди и за какое время, сколько ушло уведомлений, что пишут в отзывах.
Личных данных на странице нет: только числа и тексты отзывов без имён.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from app.api import store
from app.store import Activity, MemoryStore

router = APIRouter()

MSK = timezone(timedelta(hours=3))
DAYS = 14  # сколько последних дней показывать по дням
SOURCES = {"bot": "Telegram-бот", "site": "Сайт", "app": "Приложение", "operator": "Вручную оператором"}


def summarize(a: Activity, now: datetime) -> dict:
    done = [(joined, end) for _, status, joined, end in a.members if status in ("served", "called") and end]
    waits = [(end - joined).total_seconds() / 60 for joined, end in done]
    statuses = Counter(status for _, status, _, _ in a.members)

    first = now.astimezone(MSK).date() - timedelta(days=DAYS - 1)
    days = {first + timedelta(days=i): {"queues": 0, "joins": 0} for i in range(DAYS)}
    for created, _ in a.queues:
        if created and (d := created.astimezone(MSK).date()) in days:
            days[d]["queues"] += 1
    for _, _, joined, _ in a.members:
        if (d := joined.astimezone(MSK).date()) in days:
            days[d]["joins"] += 1

    ratings = Counter(f.rating for f in a.feedback)
    texts = [f for f in a.feedback if f.text][-20:]
    return {
        "users": a.users,
        "queues": len(a.queues),
        "business_queues": sum(1 for _, t in a.queues if t == "business"),
        "joins": len(a.members),
        "served": statuses["served"] + statuses["called"],
        "waiting": statuses["waiting"],
        "left": statuses["left"],
        "removed": statuses["removed"],
        "by_source": dict(Counter(source for source, _, _, _ in a.members)),
        "avg_wait_minutes": round(sum(waits) / len(waits), 1) if waits else None,
        "notifications": dict(Counter(a.notifications)),
        "days": [{"date": d.isoformat(), **v} for d, v in days.items()],
        "feedback": {
            "count": len(a.feedback),
            "avg_rating": round(sum(f.rating for f in a.feedback) / len(a.feedback), 2)
            if a.feedback
            else None,
            "ratings": {str(r): ratings[r] for r in range(1, 6)},
            "last": [
                {
                    "rating": f.rating,
                    "text": f.text,
                    "source": f.source.value,
                    "date": f.created_at.astimezone(MSK).strftime("%d.%m %H:%M"),
                }
                for f in reversed(texts)
            ],
        },
    }


def collect(s: MemoryStore) -> dict:
    with s.read():
        return summarize(s.activity(), s.clock())


@router.get("/api/v1/stats", tags=["статистика"])
def stats(s: MemoryStore = Depends(store)) -> dict:
    """Сводка активности пользователей и отзывов — для страницы /stats и отчёта."""
    return collect(s)


PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Статистика — SmartQueue</title>
<style>
  :root {{ --page:#eef1f6; --card:#fff; --ink:#1c2238; --soft:#6b7189; --accent:#4b5bd6; --line:#dfe3ee; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --page:#0e1220; --card:#171c2e; --ink:#e6e9f4; --soft:#8a91aa; --accent:#8b95ff; --line:#2a3048; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--page); color:var(--ink); padding:20px 16px 40px;
         font:16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width:860px; margin:0 auto; }}
  .brand {{ font-weight:800; color:var(--soft); font-size:14px; letter-spacing:.02em; }}
  h1 {{ font-size:28px; margin:6px 0 18px; }}
  h2 {{ font-size:18px; margin:0 0 12px; }}
  .tiles {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-bottom:16px; }}
  .tile, section {{ background:var(--card); border-radius:18px; padding:16px 18px;
                   box-shadow:0 14px 30px -24px rgba(0,0,0,.35); }}
  section {{ margin-bottom:16px; }}
  .num {{ font-size:30px; font-weight:800; line-height:1.1; }}
  .lbl {{ color:var(--soft); font-size:14px; }}
  .row {{ display:grid; grid-template-columns:150px 1fr 48px; gap:10px; align-items:center; margin:6px 0; }}
  .bar {{ height:12px; border-radius:6px; background:var(--accent); min-width:2px; }}
  .track {{ background:var(--line); border-radius:6px; }}
  .val {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .chart {{ display:flex; align-items:flex-end; gap:6px; height:140px; border-bottom:1px solid var(--line); }}
  .col {{ flex:1; display:flex; flex-direction:column; justify-content:flex-end; align-items:center; height:100%; }}
  .col .bar {{ width:100%; border-radius:6px 6px 0 0; }}
  .col small {{ color:var(--soft); font-size:12px; }}
  .dates {{ display:flex; gap:6px; color:var(--soft); font-size:11px; margin-top:4px; }}
  .dates span {{ flex:1; text-align:center; }}
  .quote {{ border-left:3px solid var(--accent); padding:4px 12px; margin:10px 0; }}
  .quote .lbl {{ font-size:13px; }}
  .empty {{ color:var(--soft); }}
</style></head>
<body><main>
  <div class="brand">SmartQueue</div>
  <h1>Статистика сервиса</h1>
  <div class="tiles">{tiles}</div>
  <section><h2>Встали в очередь по дням (последние {days} дней)</h2>{chart}</section>
  <section><h2>Через что встают в очередь</h2>{sources}</section>
  <section><h2>Чем закончилось</h2>{outcomes}</section>
  <section><h2>Отзывы</h2>{feedback}</section>
  <p class="lbl">Обновлено {updated} (МСК). Данные из базы SmartQueue, без имён пользователей.</p>
</main></body></html>"""


def tile(value: object, label: str) -> str:
    return f'<div class="tile"><div class="num">{value}</div><div class="lbl">{label}</div></div>'


def bars(items: list[tuple[str, int]]) -> str:
    top = max([n for _, n in items] + [1])
    return "".join(
        f'<div class="row"><span>{escape(label)}</span><div class="track">'
        f'<div class="bar" style="width:{100 * n / top:.0f}%"></div></div><span class="val">{n}</span></div>'
        for label, n in items
    )


def render(st: dict, now: datetime) -> str:
    avg = st["avg_wait_minutes"]
    fb = st["feedback"]
    sent = st["notifications"].get("sent", 0)
    tiles = "".join(
        [
            tile(st["queues"], "очередей создано"),
            tile(st["joins"], "раз встали в очередь"),
            tile(st["users"], "пользователей"),
            tile(f"{avg} мин" if avg is not None else "—", "в среднем до своей очереди"),
            tile(sent, "уведомлений отправлено"),
            tile(
                f"{fb['avg_rating']} / 5" if fb["avg_rating"] is not None else "—",
                f"оценка, отзывов: {fb['count']}",
            ),
        ]
    )
    top = max([d["joins"] for d in st["days"]] + [1])
    chart = '<div class="chart">' + "".join(
        f'<div class="col"><small>{d["joins"] or ""}</small>'
        f'<div class="bar" style="height:{100 * d["joins"] / top:.0f}%"></div></div>'
        for d in st["days"]
    )
    chart += '</div><div class="dates">' + "".join(
        f"<span>{d['date'][8:]}.{d['date'][5:7]}</span>" for d in st["days"]
    )
    chart += "</div>"
    sources = bars([(SOURCES.get(k, k), v) for k, v in sorted(st["by_source"].items(), key=lambda x: -x[1])])
    outcomes = bars(
        [
            ("Дождались", st["served"]),
            ("Ещё ждут", st["waiting"]),
            ("Вышли сами", st["left"]),
            ("Убраны", st["removed"]),
        ]
    )
    if fb["count"]:
        feedback = bars([(f"{'★' * int(r)}", n) for r, n in reversed(fb["ratings"].items())])
        feedback += "".join(
            f'<div class="quote">{escape(q["text"])}<div class="lbl">{"★" * q["rating"]} · '
            f"{SOURCES.get(q['source'], q['source'])} · {q['date']}</div></div>"
            for q in fb["last"]
        )
    else:
        feedback = '<p class="empty">Отзывов пока нет. Оставить отзыв — команда /feedback в боте.</p>'
    return PAGE.format(
        tiles=tiles,
        days=DAYS,
        chart=chart,
        sources=sources or '<p class="empty">Пока никто не вставал в очередь.</p>',
        outcomes=outcomes,
        feedback=feedback,
        updated=now.astimezone(MSK).strftime("%d.%m.%Y %H:%M"),
    )


@router.get("/stats", response_class=HTMLResponse, include_in_schema=False)
def stats_page(s: MemoryStore = Depends(store)) -> HTMLResponse:
    """Наглядная статистика для команды и преподавателя."""
    return HTMLResponse(render(collect(s), s.clock()))
