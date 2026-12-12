"""Диалоговый режим: вы пишете задачу словами, агент сам вызывает нужные инструменты.
Публикация в Instagram всегда требует вашего подтверждения в терминале."""
from __future__ import annotations

import json
from pathlib import Path

import anthropic

from . import planner, scripts, carousel, video
from .config import OUT
from .llm import MODEL, client


def _tools():
    def t(name, desc, props, req):
        return {"name": name, "description": desc, "strict": True,
                "input_schema": {"type": "object", "properties": props, "required": req, "additionalProperties": False}}
    S, I = {"type": "string"}, {"type": "integer"}
    return [
        t("make_plan", "Создать контент-план. Возвращает путь к JSON плана и список публикаций.",
          {"days": I, "start": {"type": "string", "description": "ГГГГ-ММ-ДД или пусто"}, "focus": S},
          ["days", "start", "focus"]),
        t("write_script", "Написать сценарий рилс. plan_path и item_id — если тема из плана (иначе пусто и 0).",
          {"topic": S, "plan_path": S, "item_id": I, "duration": I}, ["topic", "plan_path", "item_id", "duration"]),
        t("make_carousel", "Написать тексты карусели и сверстать слайды JPEG 1080×1350.",
          {"topic": S, "plan_path": S, "item_id": I, "slides": I}, ["topic", "plan_path", "item_id", "slides"]),
        t("edit_video", "Смонтировать рилс из исходников: 9:16, вырезка пауз, субтитры, хук, музыка, обложка.",
          {"clips": {"type": "array", "items": S}, "script_json": S, "music": S},
          ["clips", "script_json", "music"]),
        t("list_files", "Показать готовые материалы в папке output.", {}, []),
        t("publish", "Опубликовать в Instagram. Пользователь подтверждает в терминале.",
          {"kind": {"type": "string", "enum": ["carousel", "reel"]}, "folder": S}, ["kind", "folder"]),
    ]


def _item(plan_path, item_id):
    return planner.load_item(plan_path, item_id) if plan_path and item_id else None


def _exec(name: str, a: dict, brand: dict) -> str:
    if name == "make_plan":
        p = planner.make_plan(brand, a["days"], a["start"] or None, a["focus"])
        items = json.loads(p.read_text(encoding="utf-8"))["items"]
        brief = [f"{i}. {x['date']} [{x['format']}] {x['topic']}" for i, x in enumerate(items, 1)]
        return f"План: {p}\n" + "\n".join(brief)
    if name == "write_script":
        p = scripts.make_script(brand, a["topic"], _item(a["plan_path"], a["item_id"]), a["duration"] or 40)
        return f"Сценарий: {p.with_suffix('.md')}\n\n" + p.with_suffix(".md").read_text(encoding="utf-8")
    if name == "make_carousel":
        j = carousel.write_carousel(brand, a["topic"], _item(a["plan_path"], a["item_id"]), a["slides"] or 8)
        files = carousel.render_carousel(brand, j)
        return f"Слайды готовы в {j.parent} ({len(files)} шт.)"
    if name == "edit_video":
        out = video.edit_reel(brand, a["clips"], a["script_json"] or None, a["music"] or None)
        return f"Видео: {out}"
    if name == "list_files":
        return "\n".join(str(p.relative_to(OUT)) for p in sorted(OUT.rglob("*")) if p.is_file()) or "пусто"
    if name == "publish":
        from .cli import publish_folder
        return publish_folder(brand, a["kind"], a["folder"], confirm=True)
    return f"Неизвестный инструмент {name}"


SYSTEM = """Ты — ассистент-продюсер Instagram эксперта. У тебя есть инструменты для контент-плана,
сценариев рилс, каруселей, монтажа и публикации. Выполняй просьбы пользователя, вызывая инструменты.
Перед публикацией кратко покажи, что именно будет опубликовано. Отвечай по-русски, коротко."""


def run_chat(brand: dict):
    tools = _tools()
    messages: list = []
    print("Агент готов. Опишите задачу (например: «сделай план на 2 недели и карусель по 1-й теме»). Выход — пустая строка.\n")
    while True:
        try:
            user = input("Вы: ").strip()
        except EOFError:
            break
        if not user:
            break
        messages.append({"role": "user", "content": user})
        while True:
            try:
                resp = client().beta.messages.create(
                    model=MODEL, max_tokens=16000, system=SYSTEM, tools=tools, messages=messages,
                    output_config={"effort": "medium"},
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                )
            except anthropic.APIError as e:
                print(f"Ошибка Claude API: {e}")
                messages.pop()
                break
            messages.append({"role": "assistant", "content": resp.content})
            for b in resp.content:
                if b.type == "text" and b.text.strip():
                    print(f"\nАгент: {b.text}\n")
            if resp.stop_reason != "tool_use":
                break
            results = []
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                print(f"  → {b.name}…")
                try:
                    out, err = _exec(b.name, b.input, brand), False
                except SystemExit as e:
                    out, err = str(e), True
                except Exception as e:  # отдаём ошибку модели, чтобы она могла поправиться
                    out, err = f"{type(e).__name__}: {e}", True
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out[:20000], "is_error": err})
            messages.append({"role": "user", "content": results})
