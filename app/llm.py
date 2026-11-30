"""Single entry point for every agent: complete_json(system, user, Schema).

Providers: mock (default, free/offline), ollama (local, free), gemini (free tier).
Agents never talk to a provider directly, so swapping providers never touches agent code.
"""
import json
import time
from typing import Callable, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app import config

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model failed or returned output that does not match the schema."""


# Mock registry: each agent registers a function for its output schema.
_MOCKS: dict[str, Callable[[str], dict]] = {}


def register_mock(schema: Type[BaseModel]):
    def deco(fn: Callable[[str], dict]):
        _MOCKS[schema.__name__] = fn
        return fn
    return deco


def _call_provider(provider: str, system: str, user: str, schema: Type[BaseModel]):
    schema_json = json.dumps(schema.model_json_schema())
    sys_prompt = f"{system}\n\nReturn ONLY JSON matching this JSON Schema:\n{schema_json}"

    if provider == "mock":
        fn = _MOCKS.get(schema.__name__)
        if fn is None:
            raise LLMError(f"No mock registered for {schema.__name__}")
        return fn(user)

    if provider == "ollama":
        r = httpx.post(
            f"{config.ollama_url()}/api/chat",
            json={
                "model": config.ollama_model(),
                "stream": False,
                "format": schema.model_json_schema(),
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user},
                ],
            },
            timeout=180,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]

    if provider == "gemini":
        if not config.gemini_key():
            raise LLMError("GEMINI_API_KEY is not set")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{config.gemini_model()}:generateContent"
        )
        r = httpx.post(
            url,
            headers={"x-goog-api-key": config.gemini_key()},
            json={
                "systemInstruction": {"parts": [{"text": sys_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    raise LLMError(f"Unknown LLM_PROVIDER: {provider}")


def complete_json(system: str, user: str, schema: Type[T], retries: int = 3) -> T:
    """Call the model and return a validated Pydantic object, retrying on bad output."""
    provider = config.llm_provider()
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            raw = _call_provider(provider, system, user, schema)
            if isinstance(raw, str):
                return schema.model_validate_json(raw)
            return schema.model_validate(raw)
        except (ValidationError, json.JSONDecodeError, httpx.HTTPError, KeyError, IndexError) as e:
            last = e
            if provider != "mock" and attempt < retries:
                time.sleep(2 ** (attempt + 1))
    raise LLMError(f"{provider} failed after {retries + 1} attempts: {last}")
