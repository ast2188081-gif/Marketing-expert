from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_brand


def publish_folder(brand: dict, kind: str, folder: str, confirm: bool = True) -> str:
    from .instagram import IG

    d = Path(folder)
    cap_file = d / "caption.txt"
    caption = cap_file.read_text(encoding="utf-8") if cap_file.exists() else ""
    if kind == "carousel":
        files = sorted(d.glob("slide_*.jpg"))
        what = f"карусель из {len(files)} слайдов"
    else:
        files = [d / "reel.mp4"]
        what = "рилс " + str(files[0])
    print(f"\nК публикации: {what}\nПодпись:\n{caption[:600]}\n")
    if confirm and input("Публикуем в Instagram? (да/нет): ").strip().lower() not in ("да", "д", "y", "yes"):
        return "Публикация отменена пользователем"
    ig = IG()
    if kind == "carousel":
        link = ig.post_carousel(files, caption)
    else:
        link = ig.post_reel(files[0], caption, d / "cover.jpg")
    return f"Опубликовано: {link}"


def main():
    ap = argparse.ArgumentParser(prog="insta-agent", description="ИИ-агент контента для Instagram")
    ap.add_argument("--brand", help="путь к brand.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="контент-план")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--start", help="дата начала ГГГГ-ММ-ДД")
    p.add_argument("--focus", default="", help="фокус периода, напр. «запуск наставничества 20 января»")

    p = sub.add_parser("script", help="сценарий рилс")
    p.add_argument("--topic")
    p.add_argument("--plan"); p.add_argument("--id", type=int)
    p.add_argument("--duration", type=int, default=40)

    p = sub.add_parser("carousel", help="тексты + дизайн карусели")
    p.add_argument("--topic")
    p.add_argument("--plan"); p.add_argument("--id", type=int)
    p.add_argument("--slides", type=int, default=8)

    p = sub.add_parser("render", help="перерисовать карусель из отредактированного carousel.json")
    p.add_argument("json")

    p = sub.add_parser("edit", help="монтаж рилс")
    p.add_argument("clips", nargs="+", help="исходные видео по порядку")
    p.add_argument("--script", help="JSON сценария (для субтитров, хука, обложки, подписи)")
    p.add_argument("--music", help="фоновая музыка mp3/wav")

    p = sub.add_parser("publish", help="публикация в Instagram")
    p.add_argument("kind", choices=["carousel", "reel"])
    p.add_argument("folder", help="папка с материалом из output/")
    p.add_argument("--yes", action="store_true", help="без подтверждения")

    sub.add_parser("quota", help="сколько публикаций осталось на сутки")
    sub.add_parser("chat", help="диалоговый режим агента")

    a = ap.parse_args()
    brand = load_brand(a.brand)

    def item():
        if a.plan and a.id:
            from .planner import load_item
            return load_item(a.plan, a.id)
        return None

    if a.cmd == "plan":
        from .planner import make_plan
        path = make_plan(brand, a.days, a.start, a.focus)
        print(f"Готово: {path.with_suffix('.md')}\n       {path.with_suffix('.csv')} (для Excel/Google Таблиц)")
    elif a.cmd == "script":
        from .scripts import make_script
        it = item()
        topic = a.topic or (it and it["topic"]) or ap.error("нужен --topic или --plan + --id")
        path = make_script(brand, topic, it, a.duration)
        print(f"Готово: {path.with_suffix('.md')}")
    elif a.cmd == "carousel":
        from .carousel import write_carousel, render_carousel
        it = item()
        topic = a.topic or (it and it["topic"]) or ap.error("нужен --topic или --plan + --id")
        j = write_carousel(brand, topic, it, a.slides)
        files = render_carousel(brand, j)
        print(f"Готово: {len(files)} слайдов в {j.parent}\nТексты можно поправить в {j} и выполнить `render`.")
    elif a.cmd == "render":
        from .carousel import render_carousel
        files = render_carousel(brand, a.json)
        print(f"Готово: {len(files)} слайдов в {Path(a.json).parent}")
    elif a.cmd == "edit":
        from .video import edit_reel
        print(f"Готово: {edit_reel(brand, a.clips, a.script, a.music)}")
    elif a.cmd == "publish":
        print(publish_folder(brand, a.kind, a.folder, confirm=not a.yes))
    elif a.cmd == "quota":
        from .instagram import IG
        print(IG().quota())
    elif a.cmd == "chat":
        from .chat import run_chat
        run_chat(brand)
