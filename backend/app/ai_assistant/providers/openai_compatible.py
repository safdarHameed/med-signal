"""Adapter for OpenAI-compatible ``/chat/completions`` APIs (stdlib HTTP, no SDK).

Endpoint, model and key come from settings. One request per question; no retries and no
alternative provider, so a failure never sends the data anywhere else.
"""

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from app.ai_assistant.providers.base import (
    ChatMessage,
    ProviderError,
    ProviderReply,
    ProviderTimeoutError,
)

# (request, timeout) -> response body. Injectable for tests.
Opener = Callable[[urllib.request.Request, float], bytes]


def _default_opener(request: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: bytes = response.read(1_000_000)
        return body


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout_seconds: float,
        json_mode: bool = True,
        opener: Opener | None = None,
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.model: str | None = model
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._json_mode = json_mode
        self._open = opener or _default_opener

    def __repr__(self) -> str:  # never show the key
        return f"OpenAICompatibleProvider(model={self.model!r})"

    def complete(self, messages: list[ChatMessage], *, max_tokens: int) -> ProviderReply:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens,
        }
        if self._json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = urllib.request.Request(
            self._url, data=json.dumps(payload).encode(), headers=headers, method="POST"
        )
        try:
            raw = self._open(request, self._timeout)
        except TimeoutError as exc:
            raise ProviderTimeoutError("The AI provider did not respond in time.") from exc
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"The AI provider returned HTTP {exc.code}.") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError | socket.timeout):
                raise ProviderTimeoutError("The AI provider did not respond in time.") from None
            raise ProviderError("The AI provider could not be reached.") from None
        except OSError:
            raise ProviderError("The AI provider could not be reached.") from None
        try:
            data = json.loads(raw)
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("The AI provider returned an unexpected response.") from None
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("The AI provider returned an empty response.")
        model = data.get("model") if isinstance(data.get("model"), str) else self.model
        return ProviderReply(text=text, model=model)
