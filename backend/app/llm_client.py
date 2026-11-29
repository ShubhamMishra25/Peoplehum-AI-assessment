from __future__ import annotations

import re
import time
from dataclasses import dataclass
import httpx

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


class LLMUnavailableError(RuntimeError):
    """Raised when the LLM endpoint cannot be reached, errors, or times out."""


@dataclass(frozen=True)
class LLMResponse:
    content: str
    raw_content: str
    elapsed_ms: float


def strip_thinking(text: str) -> str:
    """Remove Qwen3 <think>...</think> blocks if present in message content."""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    if "<think>" in cleaned.lower():
        # Handle unclosed <think> tag if max_tokens cut off mid-thought
        idx = cleaned.lower().find("<think>")
        cleaned = cleaned[:idx]
    return cleaned.strip()


class LLMClient:
    """Thin OpenAI-compatible chat completions client over httpx."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "none",
        timeout_seconds: float = 25.0,
        disable_thinking: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self._send_reasoning_effort = disable_thinking

    def _post_chat(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
    ) -> httpx.Response:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                return client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMUnavailableError(f"LLM request timed out after {self.timeout_seconds}s") from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"LLM HTTP error: {exc}") from exc

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 400,
    ) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self._send_reasoning_effort:
            payload["reasoning_effort"] = "none"

        start = time.perf_counter()
        response = self._post_chat(url, headers, payload)

        # Fallback if an OpenAI-compatible backend rejects reasoning_effort
        if response.status_code in (400, 422) and self._send_reasoning_effort:
            self._send_reasoning_effort = False
            payload.pop("reasoning_effort", None)
            response = self._post_chat(url, headers, payload)

        elapsed_ms = (time.perf_counter() - start) * 1000.0

        if response.status_code >= 400:
            raise LLMUnavailableError(
                f"LLM server returned {response.status_code}: {response.text[:200]}"
            )

        try:
            data = response.json()
            raw_content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailableError("Malformed response from LLM server") from exc

        if not isinstance(raw_content, str):
            raw_content = ""

        return LLMResponse(
            content=strip_thinking(raw_content),
            raw_content=raw_content,
            elapsed_ms=elapsed_ms,
        )
