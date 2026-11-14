"""Provider-neutral interface.

The assistant depends only on this interface: a list of role/content messages in, plain
text out. Adapters translate to a provider's wire format; nothing provider-specific
leaks into the rest of the package. Errors never carry prompts, responses or credentials.
"""

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ProviderReply:
    text: str
    model: str | None = None


class ProviderError(Exception):
    """The provider failed (HTTP error, malformed reply, connection failure).

    The message is safe to log: it never contains prompt text, response text or keys.
    """


class ProviderTimeoutError(ProviderError):
    """The provider did not answer within the configured timeout."""


class Provider(Protocol):
    name: str
    model: str | None

    def complete(self, messages: list[ChatMessage], *, max_tokens: int) -> ProviderReply: ...
