"""Provider configuration: resolve settings into a usable provider or an honest reason.

Misconfiguration never crashes the application; it makes the assistant visibly
unavailable (evidence-only answers) with a reason that contains no secrets.
"""

import ipaddress
import urllib.parse
from dataclasses import dataclass
from typing import Literal

from app.ai_assistant.providers.base import Provider
from app.ai_assistant.providers.openai_compatible import OpenAICompatibleProvider
from app.core.config import Settings

Locality = Literal["external", "local"]

# Hosts accepted as "local": loopback, plus Docker's alias for the host machine (the
# backend container reaching a model server running on the same computer).
LOCAL_HOSTNAMES = frozenset({"localhost", "host.docker.internal"})


@dataclass(frozen=True)
class ProviderConfig:
    provider: Provider | None
    kind: str
    model: str | None
    locality: Locality
    allow_local_mimic: bool
    unavailable_reason: str | None
    max_output_tokens: int

    @property
    def available(self) -> bool:
        return self.provider is not None


def is_loopback_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host in LOCAL_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def resolve_provider(settings: Settings) -> ProviderConfig:
    def unavailable(reason: str) -> ProviderConfig:
        return ProviderConfig(
            provider=None,
            kind=settings.ai_provider,
            model=settings.ai_model,
            locality=settings.ai_provider_locality,
            allow_local_mimic=False,
            unavailable_reason=reason,
            max_output_tokens=settings.ai_max_output_tokens,
        )

    if settings.ai_provider == "none":
        return unavailable("No AI provider is configured (AI_PROVIDER=none).")
    if not settings.ai_base_url or not settings.ai_model:
        return unavailable("The AI provider configuration is incomplete (base URL or model).")
    scheme = urllib.parse.urlsplit(settings.ai_base_url).scheme
    if scheme not in ("http", "https"):
        return unavailable("The AI provider base URL must use http or https.")
    local = is_loopback_url(settings.ai_base_url)
    if settings.ai_provider_locality == "local" and not local:
        return unavailable(
            "AI_PROVIDER_LOCALITY=local requires a loopback base URL; refusing to treat a "
            "remote endpoint as local."
        )
    if settings.ai_provider_locality == "external" and scheme != "https" and not local:
        return unavailable("External AI providers must be reached over https.")
    key = settings.ai_api_key.get_secret_value() if settings.ai_api_key else None
    provider = OpenAICompatibleProvider(
        base_url=settings.ai_base_url,
        model=settings.ai_model,
        api_key=key,
        timeout_seconds=settings.ai_timeout_seconds,
        json_mode=settings.ai_json_mode,
    )
    return ProviderConfig(
        provider=provider,
        kind=settings.ai_provider,
        model=settings.ai_model,
        locality=settings.ai_provider_locality,
        allow_local_mimic=settings.ai_allow_local_mimic
        and settings.ai_provider_locality == "local",
        unavailable_reason=None,
        max_output_tokens=settings.ai_max_output_tokens,
    )
