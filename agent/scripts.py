"""Сценарии рилс."""
from __future__ import annotations

import re
from pathlib import Path

from .llm import ask
from .models import VideoScript
from .prompts import system_prompt
from .config import out_dir


def slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower(), flags=re.U)
    return re.sub(r"[\s_]+", "-", s).strip("-")[:50] or "item"


def generate_script(brand: dict, topic: str, item: dict | None = None, duration: int = 40) -> VideoScript:
    ctx = ""
    if item:
        ctx = (f"Хук из плана: {item['hook']}\nЦель: {item['goal']}\n"
               f"Тезисы: {'; '.join(item['key_points'])}\nCTA: {item['cta']}")
    prompt = f"""Напиши сценарий рилс на тему «{topic}», длительность ~{duration} сек.
{ctx}
Требования:
- Сцена 1 — хук до 3 секунд, без приветствий.
- Сцены по 3–8 секунд, смена плана/ракурса каждые 2–4 сек (укажи в visual).
- voiceover — как говорит живой человек, короткими фразами; суммарно ~2.5 слова в секунду.
- on_screen_text — 2–5 слов, усиливает мысль сцены.
- Последняя сцена — CTA.
- Подпись: 3–6 коротких абзацев, первая строка — хук, в конце CTA. Хештегов не больше {brand.get('posting', {}).get('hashtags_max', 5)}.
- filming_tips — практичные советы для съёмки на телефон."""
    return ask(system_prompt(brand), prompt, VideoScript)


def make_script(brand: dict, topic: str, item: dict | None = None, duration: int = 40) -> Path:
    script = generate_script(brand, topic, item, duration)
    d = out_dir("scripts")
    base = d / slug(script.title)
    base.with_suffix(".json").write_text(script.model_dump_json(indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(script_to_md(script), encoding="utf-8")
    return base.with_suffix(".json")


def script_to_md(s: VideoScript) -> str:
    lines = [f"# {s.title}", f"**Хук:** {s.hook}  ", f"**Длительность:** ~{s.duration_sec} сек  ",
             f"**Обложка:** {s.cover_text}  ", f"**Музыка:** {s.music_mood}", "",
             "| # | Сек | В кадре | Текст (говорить) | Надпись |", "|---|---|---|---|---|"]
    for sc in s.scenes:
        lines.append(f"| {sc.n} | {sc.duration_sec:g} | {sc.visual} | {sc.voiceover} | {sc.on_screen_text} |")
    lines += ["", "## Советы по съёмке", *[f"- {t}" for t in s.filming_tips],
              "", "## Подпись", s.caption, "", " ".join(s.hashtags)]
    return "\n".join(lines)
