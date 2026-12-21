#!/usr/bin/env python3
"""TTM (time to market) — сколько проходит от замечания до работающей версии у пользователей.

    python3 deploy/ttm.py НОМЕР_PR [НОМЕР_PR ...]

Маркеры берутся из GitHub и с сервера, без ручных записей:
  1. замечание создано      — issue, на которое ссылается PR («Closes #N»)
  2. первый коммит          — первый коммит PR
  3. PR открыт              — запрос на слияние
  4. влито в main           — merged_at
  5. сайт собран            — /version.json на сервере (built_at, commit)
  6. сервер запущен         — /api/v1/health на сервере (started_at, commit)
TTM = 6 − 1 (от замечания до пользователя), время поставки = 6 − 4 (от слияния до пользователя).
Маркеры 5–6 есть, только пока на сервере работает именно этот коммит (или более поздний — тогда
это время до версии, которая его включает); поэтому замер делают сразу после развёртывания.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

REPO = os.environ.get("REPO", "bus-e/SmartQueue")
SITE = os.environ.get("SITE", "https://144-31-252-160.sslip.io")


def get(url: str) -> object:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "ttm"})
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "token " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def when(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def span(a: datetime, b: datetime) -> str:
    m = int((b - a).total_seconds() // 60)
    d, h = divmod(m // 60, 24)
    return (f"{d} дн " if d else "") + (f"{h} ч " if m >= 60 else "") + f"{m % 60} мин"


def is_deployed(sha: str, running: str) -> bool:
    if running.startswith(sha[:7]):
        return True
    cmp = get(f"https://api.github.com/repos/{REPO}/compare/{sha}...{running}")
    return cmp["status"] in ("ahead", "identical")  # работающий коммит включает этот


def main(numbers: list[str]) -> None:
    health = get(f"{SITE}/api/v1/health")
    version = get(f"{SITE}/version.json")
    for n in numbers:
        pr = get(f"https://api.github.com/repos/{REPO}/pulls/{n}")
        commits = get(f"https://api.github.com/repos/{REPO}/pulls/{n}/commits")
        marks: list[tuple[str, datetime]] = []
        issue = re.search(r"(?:Closes|Fixes|Resolves)\s+#(\d+)", pr.get("body") or "", re.I)
        if issue:
            it = get(f"https://api.github.com/repos/{REPO}/issues/{issue.group(1)}")
            marks.append((f"замечание #{issue.group(1)} создано", when(it["created_at"])))
        marks.append(("первый коммит", when(commits[0]["commit"]["author"]["date"])))
        marks.append(("PR открыт", when(pr["created_at"])))
        if not pr.get("merged_at"):
            print(f"PR #{n}: ещё не влит")
            continue
        merged = when(pr["merged_at"])
        marks.append(("влито в main", merged))
        sha = pr["merge_commit_sha"]
        if is_deployed(sha, version["commit"]):
            marks.append((f"сайт собран ({version['commit']})", when(version["built_at"])))
        if is_deployed(sha, health["commit"]):
            marks.append((f"сервер запущен ({health['commit']})", when(health["started_at"])))
        print(f"PR #{n} «{pr['title']}»")
        for name, t in marks:
            print(f"  {t.astimezone().strftime('%d.%m %H:%M')}  {name}")
        if marks[-1][0].startswith("сервер"):
            print(f"  TTM: {span(marks[0][1], marks[-1][1])}; от слияния до пользователя: {span(merged, marks[-1][1])}")
        else:
            print(f"  на сервере пока другая версия ({health['commit']}) — развёртывания ещё не было")


if __name__ == "__main__":
    main(sys.argv[1:] or sys.exit(__doc__))
