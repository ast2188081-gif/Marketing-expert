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
    if brand.get("design", {}).get("template") == "editorial":
        hl = ("highlight — НАЧАЛО title (1–2 слова), оно пишется курсивом, остальное — второй строкой; "
              "для quote title — сама цитата.")
    else:
        hl = "highlight — 1–2 слова ИЗ title, которые выделить цветом."
    prompt = f"""Сделай карусель для Instagram на тему «{topic}», {slides} слайдов.
{ctx}
Структура: 1 — cover (сильный заголовок-хук + подзаголовок), далее польза
(content / list / quote), последний — cta. Один слайд = одна мысль.
Текст крупный и короткий: заголовок до 8 слов, body до 35 слов.
{hl}
Подпись: первая строка — хук, затем 3–5 абзацев, CTA. Хештегов не больше {brand.get('posting', {}).get('hashtags_max', 5)}."""
    return ask(system_prompt(brand), prompt.replace("{hl}", hl), Carousel)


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


def _title_parts(title: str, highlight: str) -> tuple[str, str]:
    """Заголовок в фирменном стиле: первая часть — курсивная антиква, вторая — гротеск строчными."""
    t, h = title.strip(), (highlight or "").strip()
    if h and t.lower().startswith(h.lower()) and len(h) < len(t):
        a, b = t[:len(h)], t[len(h):]
    else:
        w = t.split()
        k = 1 if len(w) <= 3 else len(w) // 2
        a, b = " ".join(w[:k]), " ".join(w[k:])
    a, b = a.strip(), b.strip()
    # знаки препинания в начале второй строки («, которые…») переносим к первой части
    while b and b[0] in ",.:;!?…":
        a, b = a + b[0], b[1:].lstrip()
    return a, b


def _render_slide(tpl_main, tpl_ed, d: dict, s, i: int, total: int, cta: str, webfonts: bool,
                  num: int | None = None) -> str:
    if d.get("template") == "editorial":
        a, b = _title_parts(s.title, s.highlight)
        items = [x.strip().lstrip("-•0123456789.) ") for x in s.body.split("\n") if x.strip()]
        return tpl_ed.render(s=s, d=d, idx=i, total=total, cta=cta, webfonts=webfonts, a=a, b=b, items=items,
                             num=num)
    return tpl_main.render(s=s, d=d, idx=i, total=total, cta=cta, webfonts=webfonts,
                           title_html=_title_html(s.title, s.highlight))


def slides_html(brand: dict, car: Carousel, webfonts: bool = False) -> list[str]:
    """HTML каждого слайда (используется веб-версией: картинки делает браузер)."""
    d = brand.get("design", {})
    cta = brand.get("expert", {}).get("cta_default", "")
    t1, t2 = TPL.get_template("slide.html.j2"), TPL.get_template("slide_editorial.html.j2")
    nums = _content_numbers(car)
    return [_render_slide(t1, t2, d, s, i, len(car.slides), cta, webfonts, nums[i - 1])
            for i, s in enumerate(car.slides, 1)]


def _content_numbers(car: Carousel) -> list[int]:
    """Номер «( 01 )» идёт подряд только по текстовым слайдам."""
    out, n = [], 0
    for s in car.slides:
        n += s.kind == "content"
        out.append(n)
    return out


def render_carousel(brand: dict, carousel_json: str | Path) -> list[Path]:
    from playwright.sync_api import sync_playwright

    path = Path(carousel_json)
    car = Carousel.model_validate_json(path.read_text(encoding="utf-8"))
    d = brand.get("design", {})
    cta = brand.get("expert", {}).get("cta_default", "")
    t1, t2 = TPL.get_template("slide.html.j2"), TPL.get_template("slide_editorial.html.j2")
    out = path.parent
    files: list[Path] = []

    launch = {}
    if os.environ.get("CHROMIUM_PATH"):
        launch["executable_path"] = os.environ["CHROMIUM_PATH"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
        nums = _content_numbers(car)
        for i, s in enumerate(car.slides, 1):
            page.set_content(_render_slide(t1, t2, d, s, i, len(car.slides), cta, webfonts=True, num=nums[i - 1]))
            page.wait_for_load_state("networkidle")
            page.evaluate("document.fonts.ready")
            # Instagram API принимает только JPEG
            f = out / f"slide_{i:02d}.jpg"
            page.screenshot(path=str(f), type="jpeg", quality=95)
            files.append(f)
        browser.close()

    (out / "caption.txt").write_text(car.caption + "\n\n" + " ".join(car.hashtags), encoding="utf-8")
    return files
