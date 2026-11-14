"""FHIR adapter errors. Messages never contain resource contents or credentials."""


class FhirError(Exception):
    """Base class for FHIR adapter failures."""


class FhirTransportError(FhirError):
    """Network-level failure (connection refused, timeout, DNS). Retryable."""


class FhirHTTPError(FhirError):
    """Non-success HTTP response."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status

    @property
    def retryable(self) -> bool:
        return self.status == 429 or self.status >= 500


class FhirProtocolError(FhirError):
    """Response that is not valid FHIR for the request (bad JSON, wrong type, foreign link)."""
