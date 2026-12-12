"""Тексты и дизайн каруселей: Claude пишет слайды, шаблон рендерится в JPEG 1080×1350."""
from __future__ import annotations

import html
import json
import os
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from .config import out_dir
from .llm import ask
from .models import Carousel
from .prompts import system_prompt
from .scripts import slug

TPL = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True)


def generate_carousel(brand: dict, topic: str, item: dict | None = None, slides: int = 8) -> Carousel:
    ctx = ""
    if item:
        ctx = f"Хук: {item['hook']}\nТезисы: {'; '.join(item['key_points'])}\nCTA: {item['cta']}"
    prompt = f"""Сделай карусель для Instagram на тему «{topic}», {slides} слайдов.
{ctx}
Структура: 1 — cover (сильный заголовок-хук + подзаголовок), далее польза
(content / list / quote), последний — cta. Один слайд = одна мысль.
Текст крупный и короткий: заголовок до 8 слов, body до 35 слов.
highlight — 1–2 слова ИЗ title, которые выделить цветом.
Подпись: первая строка — хук, затем 3–5 абзацев, CTA. Хештегов не больше {brand.get('posting', {}).get('hashtags_max', 5)}."""
    return ask(system_prompt(brand), prompt, Carousel)


def write_carousel(brand: dict, topic: str, item: dict | None = None, slides: int = 8) -> Path:
    car = generate_carousel(brand, topic, item, slides)
    d = out_dir("carousels", slug(car.topic))
    (d / "carousel.json").write_text(car.model_dump_json(indent=2), encoding="utf-8")
    return d / "carousel.json"


def _title_html(title: str, highlight: str) -> str:
    t = html.escape(title)
    h = html.escape(highlight or "").strip()
    if h and h in t:
        t = t.replace(h, f'<span class="hl">{h}</span>', 1)
    return t


def slides_html(brand: dict, car: Carousel, webfonts: bool = False) -> list[str]:
    """HTML каждого слайда (используется веб-версией: картинки делает браузер)."""
    d = brand.get("design", {})
    cta = brand.get("expert", {}).get("cta_default", "")
    tpl = TPL.get_template("slide.html.j2")
    return [tpl.render(s=s, d=d, idx=i, total=len(car.slides), cta=cta, webfonts=webfonts,
                       title_html=_title_html(s.title, s.highlight))
            for i, s in enumerate(car.slides, 1)]


def render_carousel(brand: dict, carousel_json: str | Path) -> list[Path]:
    from playwright.sync_api import sync_playwright

    path = Path(carousel_json)
    car = Carousel.model_validate_json(path.read_text(encoding="utf-8"))
    d = brand.get("design", {})
    cta = brand.get("expert", {}).get("cta_default", "")
    tpl = TPL.get_template("slide.html.j2")
    out = path.parent
    files: list[Path] = []

    launch = {}
    if os.environ.get("CHROMIUM_PATH"):
        launch["executable_path"] = os.environ["CHROMIUM_PATH"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
        for i, s in enumerate(car.slides, 1):
            page.set_content(tpl.render(s=s, d=d, idx=i, total=len(car.slides), cta=cta,
                                        title_html=_title_html(s.title, s.highlight)))
            page.wait_for_timeout(150)  # шрифты
            # Instagram API принимает только JPEG
            f = out / f"slide_{i:02d}.jpg"
            page.screenshot(path=str(f), type="jpeg", quality=95)
            files.append(f)
        browser.close()

    (out / "caption.txt").write_text(car.caption + "\n\n" + " ".join(car.hashtags), encoding="utf-8")
    return files
