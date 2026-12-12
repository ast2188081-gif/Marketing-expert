from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # python-dotenv необязателен
    pass


def load_brand(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "brand.yaml"
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.environ.get(name) or default
    if required and not val:
        raise SystemExit(f"Не задана переменная окружения {name} (см. .env.example)")
    return val


def out_dir(*parts: str) -> Path:
    p = OUT.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p
