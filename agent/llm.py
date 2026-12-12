"""Обёртка над Claude API."""
from __future__ import annotations

from typing import Type, TypeVar

import anthropic
from pydantic import BaseModel

from .config import env

MODEL = env("CLAUDE_MODEL", "claude-opus-5-5")
T = TypeVar("T", bound=BaseModel)

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # Ключ берётся из ANTHROPIC_API_KEY или из профиля `ant auth login`
        _client = anthropic.Anthropic()
    return _client


def _msg(e: anthropic.APIStatusError) -> str:
    body = e.body if isinstance(e.body, dict) else {}
    m = (body.get("error") or {}).get("message") or e.message
    print(f"Claude API error {e.status_code}: {m}", flush=True)  # видно в журналах Vercel
    return m


def ask(system: str, prompt: str, schema: Type[T], effort: str = "high") -> T:
    """Запрос к Claude со структурированным ответом в виде Pydantic-модели."""
    try:
        # Стриминг: длинные ответы (план на месяц) не упираются в таймауты HTTP
        with client().beta.messages.stream(
            model=MODEL,
            max_tokens=64000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            output_config={"effort": effort},
            # Если модель откажет по соображениям безопасности, API сам повторит
            # запрос на подходящей резервной модели.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            resp = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise SystemExit("Claude: неверный ключ. Выполните `ant auth login` или задайте ANTHROPIC_API_KEY.")
    except anthropic.PermissionDeniedError as e:
        raise SystemExit(f"Claude: у ключа нет доступа к модели {MODEL}. {_msg(e)}")
    except anthropic.RateLimitError:
        raise SystemExit("Claude: превышен лимит запросов, попробуйте через минуту.")
    except anthropic.BadRequestError as e:
        m = _msg(e)
        if "credit" in m.lower() or "balance" in m.lower() or "billing" in m.lower():
            raise SystemExit("Claude: на балансе нет средств. Пополните его в консоли Claude: Billing → Buy credits. "
                             f"(Ответ Claude: {m})")
        raise SystemExit(f"Claude отклонил запрос: {m}")
    except anthropic.APIStatusError as e:
        raise SystemExit(f"Claude: ошибка {e.status_code}. {_msg(e)}")
    except anthropic.APIConnectionError:
        raise SystemExit("Claude: нет соединения с API.")

    if resp.stop_reason == "refusal":
        raise SystemExit("Claude отказался выполнять запрос. Переформулируйте тему.")
    if resp.stop_reason == "max_tokens":
        raise SystemExit("Ответ не поместился в лимит токенов — уменьшите объём (например, число дней плана).")
    if resp.parsed_output is None:
        raise SystemExit("Не удалось разобрать ответ Claude.")
    return resp.parsed_output
