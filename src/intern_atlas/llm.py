"""OpenAI-compatible chat client used by the local graph builder."""

from __future__ import annotations

import json
import os
import random
import threading
import time
from typing import Any

import httpx

from .util import parse_json_object

_RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


class LLMClient:
    """Minimal OpenAI-compatible chat client with retry backoff and model fallback.

    Configuration is read from environment variables (new canonical prefix first,
    preserving backward compatibility with legacy S4S_LLM_* and OPENAI_*):

    - INTERN_ATLAS_LLM_BASE_URL or S4S_LLM_BASE_URL or OPENAI_BASE_URL
    - INTERN_ATLAS_LLM_API_KEY or S4S_LLM_API_KEY or OPENAI_API_KEY
    - INTERN_ATLAS_LLM_MODELS or INTERN_ATLAS_LLM_MODEL or S4S_LLM_MODELS or S4S_LLM_MODEL or OPENAI_MODEL
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        models: list[str] | None = None,
        timeout_seconds: float = 120.0,
        max_retries: int = 3,
        base_backoff_seconds: float = 0.75,
    ) -> None:
        self.base_url = (
            base_url
            or _env(
                "INTERN_ATLAS_LLM_BASE_URL",
                "S4S_LLM_BASE_URL",
                "OPENAI_BASE_URL",
                default="https://api.openai.com/v1",
            )
        ).rstrip("/")
        self.api_key = api_key or _env(
            "INTERN_ATLAS_LLM_API_KEY",
            "S4S_LLM_API_KEY",
            "OPENAI_API_KEY",
            default="",
        )
        raw_models = models or _split_models(
            _env(
                "INTERN_ATLAS_LLM_MODELS",
                "INTERN_ATLAS_LLM_MODEL",
                "S4S_LLM_MODELS",
                "S4S_LLM_MODEL",
                "OPENAI_MODEL",
                default="gpt-4o-mini",
            )
        )
        self.models = raw_models or ["gpt-4o-mini"]
        self.timeout = timeout_seconds
        self.max_retries = max(0, int(max_retries))
        self.base_backoff = max(0.0, float(base_backoff_seconds))
        self._client = httpx.Client(timeout=timeout_seconds)
        self._stats_lock = threading.Lock()
        self.stats: dict[str, int] = {"requests": 0, "retries": 0, "failures": 0}

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def close(self) -> None:
        self._client.close()

    def _inc_stat(self, key: str, delta: int = 1) -> None:
        with self._stats_lock:
            self.stats[key] = self.stats.get(key, 0) + delta

    @staticmethod
    def _retry_after_seconds(res: httpx.Response) -> float | None:
        raw = res.headers.get("Retry-After")
        if not raw:
            return None
        try:
            val = float(raw.strip())
            return max(0.0, min(val, 30.0))
        except ValueError:
            return None

    def _sleep_backoff(self, attempt: int, retry_after: float | None = None) -> None:
        if retry_after is not None:
            delay = retry_after
        else:
            delay = min(15.0, self.base_backoff * (2**attempt))
            delay += random.uniform(0.0, delay * 0.25)
        if delay > 0:
            time.sleep(delay)

    def _post_with_retry(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        allow_drop_json_format: bool,
    ) -> httpx.Response:
        current_payload = dict(payload)
        dropped_format = False
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._inc_stat("requests")
            try:
                res = self._client.post(url, headers=headers, json=current_payload)
            except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    self._inc_stat("retries")
                    self._sleep_backoff(attempt)
                    continue
                raise

            # Only strip response_format when the provider rejects the JSON-mode schema (400/422),
            # never on 429/5xx/401 where stripping would double load on a rate-limited endpoint.
            if (
                res.status_code in {400, 422}
                and allow_drop_json_format
                and not dropped_format
                and "response_format" in current_payload
            ):
                current_payload.pop("response_format", None)
                dropped_format = True
                continue

            if res.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                self._inc_stat("retries")
                self._sleep_backoff(attempt, self._retry_after_seconds(res))
                continue

            return res
        assert last_exc is not None
        raise last_exc

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1200,
        json_object: bool = False,
    ) -> str:
        if not self.api_key:
            raise RuntimeError(
                "Set INTERN_ATLAS_LLM_API_KEY, S4S_LLM_API_KEY, or OPENAI_API_KEY before using LLM mode."
            )

        last_error: Exception | None = None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        for model in self.models:
            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if json_object:
                payload["response_format"] = {"type": "json_object"}
            try:
                res = self._post_with_retry(
                    url,
                    headers,
                    payload,
                    allow_drop_json_format=json_object,
                )
                res.raise_for_status()
                data = res.json()
                return str(data["choices"][0]["message"]["content"] or "")
            except Exception as exc:  # try the next configured model
                last_error = exc
        self._inc_stat("failures")
        raise RuntimeError(f"LLM request failed after {len(self.models)} model(s): {last_error}")

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1200,
    ) -> dict[str, Any]:
        raw = self.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            json_object=True,
        )
        return parse_json_object(raw)


def llm_configured() -> bool:
    return bool(
        _env("INTERN_ATLAS_LLM_API_KEY", "S4S_LLM_API_KEY", "OPENAI_API_KEY", default="")
    )


def _env(*names: str, default: str) -> str:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def _split_models(value: str) -> list[str]:
    if not value:
        return []
    try:
        data = json.loads(value)
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except json.JSONDecodeError:
        pass
    return [x.strip() for x in value.split(",") if x.strip()]

