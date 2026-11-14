"""Transmission policy: which retrieved context may be sent to the configured provider.

* No patient context (general platform questions): may be sent.
* Synthetic Virtual Hospital context: may be sent to any configured provider.
* MIMIC-derived context: never sent to an external provider. A verified local (loopback)
  provider may receive it only with the explicit AI_ALLOW_LOCAL_MIMIC opt-in.
* Seeded synthetic demo data and unspecified sources: local providers only.

The decision is made on the set of datasets *actually present* in the built context, and
re-checked immediately before the provider call (``assert_transmissible``).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.ai_assistant.config import ProviderConfig
from app.models.enums import SourceDataset as SD

EXTERNAL_PERMITTED = frozenset({SD.VIRTUAL_HOSPITAL})
LOCAL_PERMITTED = frozenset({SD.VIRTUAL_HOSPITAL, SD.SYNTHETIC_DEMO, SD.UNSPECIFIED})

POLICY_SUMMARY = (
    "External AI providers may receive synthetic Virtual Hospital context only. "
    "MIMIC-derived data stays local and is never sent to an external provider. "
    "No patient identifiers or demographics are included in prompts."
)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None


class PrivacyViolation(RuntimeError):
    """Raised if a blocked context reaches the provider call (defence in depth)."""


def permitted_datasets(config: ProviderConfig) -> frozenset[SD]:
    if config.locality == "local":
        extra = {SD.MIMIC_IV_DEMO} if config.allow_local_mimic else set()
        return LOCAL_PERMITTED | extra
    return EXTERNAL_PERMITTED


def transmission_decision(datasets: Iterable[SD], config: ProviderConfig) -> Decision:
    blocked = sorted(set(datasets) - permitted_datasets(config))
    if not blocked:
        return Decision(True)
    if SD.MIMIC_IV_DEMO in blocked:
        return Decision(
            False,
            "MIMIC-derived data must remain local, so it is not sent to the configured AI "
            "provider. Showing the retrieved MedSignal evidence only.",
        )
    return Decision(
        False,
        "This data source may not be sent to the configured AI provider (external providers "
        "receive synthetic Virtual Hospital data only). Showing the retrieved evidence only.",
    )


def assert_transmissible(datasets: Iterable[SD], config: ProviderConfig) -> None:
    if not transmission_decision(datasets, config).allowed:
        raise PrivacyViolation("Blocked context reached the provider call.")
