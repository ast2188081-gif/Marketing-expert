"""Веб-версия агента для Vercel: контент-план, сценарии рилс, карусели.
Доступ закрыт паролем из переменной окружения APP_PASSWORD."""
from __future__ import annotations

import hmac
import os
from pathlib import Path

import yaml
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from agent.carousel import generate_carousel, slides_html
from agent.config import ROOT
from agent.planner import generate_plan
from agent.scripts import generate_script

app = FastAPI(title="Marketing expert")
INDEX = Path(__file__).with_name("index.html")


def _check(password: str | None):
    expected = os.environ.get("APP_PASSWORD", "")
    if not expected:
        raise HTTPException(503, "На сервере не задан APP_PASSWORD (Vercel → Settings → Environment Variables).")
    if not password or not hmac.compare_digest(password.encode(), expected.encode()):
        raise HTTPException(401, "Неверный пароль")


def _brand(text: str) -> dict:
    try:
        data = yaml.safe_load(text) if text.strip() else None
    except yaml.YAMLError as e:
        raise HTTPException(400, f"Ошибка в профиле (YAML): {e}")
    if not isinstance(data, dict):
        data = yaml.safe_load((ROOT / "brand.yaml").read_text(encoding="utf-8"))
    return data


def _run(fn, *args):
    try:
        return fn(*args)
    except SystemExit as e:  # агент сообщает об ошибках через SystemExit
        raise HTTPException(400, str(e))


class PlanReq(BaseModel):
    brand: str = ""
    days: int = 14
    start: str = ""
    focus: str = ""


class TopicReq(BaseModel):
    brand: str = ""
    topic: str
    item: dict | None = None
    duration: int = 40
    slides: int = 8


@app.get("/", response_class=HTMLResponse)
def index():
    return INDEX.read_text(encoding="utf-8")


@app.get("/static/modern-screenshot.js")
def screenshot_lib():
    # MIT-библиотека для сохранения слайдов в JPG прямо в браузере
    return FileResponse(Path(__file__).with_name("static") / "modern-screenshot.js", media_type="text/javascript")


@app.get("/api/brand")
def default_brand():
    return {"brand": (ROOT / "brand.yaml").read_text(encoding="utf-8")}


@app.post("/api/login")
def login(x_app_password: str | None = Header(default=None)):
    _check(x_app_password)
    return {"ok": True}


@app.post("/api/plan")
def plan(req: PlanReq, x_app_password: str | None = Header(default=None)):
    _check(x_app_password)
    days = max(1, min(req.days, 31))
    return _run(generate_plan, _brand(req.brand), days, req.start or None, req.focus).model_dump()


@app.post("/api/script")
def script(req: TopicReq, x_app_password: str | None = Header(default=None)):
    _check(x_app_password)
    return _run(generate_script, _brand(req.brand), req.topic, req.item, req.duration).model_dump()


@app.post("/api/carousel")
def carousel(req: TopicReq, x_app_password: str | None = Header(default=None)):
    _check(x_app_password)
    brand = _brand(req.brand)
    car = _run(generate_carousel, brand, req.topic, req.item, max(3, min(req.slides, 10)))
    return {"carousel": car.model_dump(), "html": slides_html(brand, car, webfonts=True)}
