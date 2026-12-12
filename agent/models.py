"""Структуры данных, которые возвращает Claude (валидируются Pydantic)."""
from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field


class PlanItem(BaseModel):
    day: int = Field(description="Номер дня публикации, начиная с 1")
    date: str = Field(description="Дата в формате ГГГГ-ММ-ДД")
    format: Literal["reels", "carousel"]
    pillar: str = Field(description="Рубрика из content_mix")
    topic: str
    hook: str = Field(description="Первая фраза/заголовок, цепляющий за 1–2 секунды")
    goal: Literal["охват", "доверие", "вовлечение", "продажа"]
    key_points: List[str]
    cta: str


class ContentPlan(BaseModel):
    strategy_summary: str = Field(description="3–5 предложений: логика плана и прогрев")
    items: List[PlanItem]


class Scene(BaseModel):
    n: int
    duration_sec: float
    visual: str = Field(description="Что в кадре: план, жест, b-roll, локация")
    voiceover: str = Field(description="Текст, который эксперт произносит в кадре")
    on_screen_text: str = Field(description="Короткая надпись на экране, может быть пустой")


class VideoScript(BaseModel):
    title: str
    hook: str
    duration_sec: int
    scenes: List[Scene]
    cover_text: str = Field(description="Текст обложки рилс, до 6 слов")
    music_mood: str
    caption: str = Field(description="Подпись к посту с абзацами и CTA, без хештегов")
    hashtags: List[str]
    filming_tips: List[str]


class Slide(BaseModel):
    kind: Literal["cover", "content", "list", "quote", "cta"]
    title: str = Field(description="Заголовок слайда, до 8 слов")
    body: str = Field(description="Основной текст, до 35 слов; для list — пункты через \\n")
    highlight: str = Field(description="Слово/фраза из title для акцентного цвета, или пусто")


class Carousel(BaseModel):
    topic: str
    slides: List[Slide] = Field(description="От 6 до 10 слайдов: cover → польза → cta")
    caption: str
    hashtags: List[str]
