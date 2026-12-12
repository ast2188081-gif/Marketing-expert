"""Контент-план."""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

from .llm import ask
from .models import ContentPlan
from .prompts import system_prompt
from .config import out_dir


def generate_plan(brand: dict, days: int = 30, start: str | None = None, focus: str = "") -> ContentPlan:
    start_date = dt.date.fromisoformat(start) if start else dt.date.today() + dt.timedelta(days=1)
    p = brand.get("posting", {})
    prompt = f"""Составь контент-план для Instagram на {days} дней, начиная с {start_date.isoformat()}.
Публикаций в неделю: {p.get('posts_per_week', 5)} (распредели по дням, не каждый день).
Доля рилс: ~{p.get('reels_share', 50)}%, остальное — карусели.
Соблюдай доли рубрик из content_mix. Выстрой прогрев: польза → доверие (кейсы) → оффер,
продающие публикации ближе к концу каждой недели.
{('Фокус периода: ' + focus) if focus else ''}
Темы не должны повторяться; хуки — конкретные и разные по механике (ошибка, цифра, миф, история, вопрос)."""
    return ask(system_prompt(brand), prompt, ContentPlan)


def make_plan(brand: dict, days: int = 30, start: str | None = None, focus: str = "") -> Path:
    start_date = dt.date.fromisoformat(start) if start else dt.date.today() + dt.timedelta(days=1)
    plan = generate_plan(brand, days, start_date.isoformat(), focus)
    d = out_dir("plans")
    stamp = start_date.isoformat()
    json_path = d / f"plan_{stamp}.json"
    json_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    # CSV открывается в Excel / Google Таблицах
    with open(d / f"plan_{stamp}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["ID", "Дата", "Формат", "Рубрика", "Тема", "Хук", "Цель", "Тезисы", "CTA"])
        for i, it in enumerate(plan.items, 1):
            w.writerow([i, it.date, it.format, it.pillar, it.topic, it.hook, it.goal,
                        " | ".join(it.key_points), it.cta])

    md = [f"# Контент-план с {stamp}\n", plan.strategy_summary, "",
          "| # | Дата | Формат | Рубрика | Тема | Хук |", "|---|---|---|---|---|---|"]
    for i, it in enumerate(plan.items, 1):
        md.append(f"| {i} | {it.date} | {it.format} | {it.pillar} | {it.topic} | {it.hook} |")
    (d / f"plan_{stamp}.md").write_text("\n".join(md), encoding="utf-8")
    return json_path


def load_item(plan_path: str | Path, item_id: int) -> dict:
    data = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    items = data["items"]
    if not 1 <= item_id <= len(items):
        raise SystemExit(f"В плане {len(items)} публикаций, ID {item_id} нет")
    return items[item_id - 1]
