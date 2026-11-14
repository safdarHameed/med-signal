"""Minimal FHIR R4 REST client (standard library only).

* Retries transport errors, HTTP 429 and 5xx with exponential backoff (``Retry-After``
  honoured, capped). 4xx other than 429 are not retried.
* Search pagination follows ``Bundle.link[relation=next]`` only while the link stays on
  the configured server (same scheme, host, port and base path); anything else is a
  protocol error, so the client can never be redirected to another system.
* The transport is injectable, so tests run without a FHIR server.
* Nothing in this module logs or raises resource contents or credentials.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from app.integrations.fhir.errors import (
    FhirHTTPError,
    FhirProtocolError,
    FhirTransportError,
)

FHIR_JSON = "application/fhir+json"
MAX_RETRY_AFTER_SECONDS = 30.0


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]
    body: bytes


class Transport(Protocol):
    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> Response: ...


def urllib_transport(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
) -> Response:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return Response(
                resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
            )
    except urllib.error.HTTPError as exc:
        body_bytes = exc.read() if exc.fp is not None else b""
        return Response(exc.code, {k.lower(): v for k, v in exc.headers.items()}, body_bytes)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise FhirTransportError(f"FHIR server unreachable ({type(reason).__name__})") from None


@dataclass(frozen=True)
class Page:
    bundle: dict[str, Any]
    received_at: datetime  # when MedSignal received this page

    @property
    def resources(self) -> list[dict[str, Any]]:
        return [
            e["resource"]
            for e in self.bundle.get("entry") or []
            if isinstance(e, dict) and isinstance(e.get("resource"), dict)
        ]


class FhirClient:
    def __init__(
        self,
        base_url: str,
        *,
        transport: Transport = urllib_transport,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_seconds: float = 0.5,
        auth_token: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        parsed = urllib.parse.urlsplit(base_url.rstrip("/"))
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("FHIR base URL must be an absolute http(s) URL")
        self.base_url = urllib.parse.urlunsplit(parsed._replace(query="", fragment=""))
        self._base = parsed
        self._transport = transport
        self._timeout = timeout
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._auth_token = auth_token
        self._sleep = sleep
        self.clock = clock

    # --- low level ------------------------------------------------------------------

    def _headers(self, with_body: bool) -> dict[str, str]:
        headers = {
            "Accept": FHIR_JSON,
            "User-Agent": "MedSignal-FHIR-Adapter/0.1",
            # Polling must see new writes: bypass server-side search-result caching
            # (HAPI otherwise reuses identical searches for up to 60 s).
            "Cache-Control": "no-cache",
        }
        if with_body:
            headers["Content-Type"] = f"{FHIR_JSON}; charset=utf-8"
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    def _request(self, method: str, url: str, payload: dict[str, Any] | None = None) -> Response:
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode()
        attempt = 0
        while True:
            try:
                resp = self._transport(
                    method, url, self._headers(body is not None), body, self._timeout
                )
            except FhirTransportError:
                if attempt >= self._max_retries:
                    raise
                self._sleep(self._backoff * (2**attempt))
                attempt += 1
                continue
            if 200 <= resp.status < 300:
                return resp
            error = FhirHTTPError(resp.status, _operation_outcome_summary(resp.body))
            if not error.retryable or attempt >= self._max_retries:
                raise error
            self._sleep(_retry_delay(resp.headers, self._backoff * (2**attempt)))
            attempt += 1

    def _json(self, resp: Response) -> dict[str, Any]:
        try:
            data = json.loads(resp.body)
        except (ValueError, UnicodeDecodeError):
            raise FhirProtocolError("response is not valid JSON") from None
        if not isinstance(data, dict) or "resourceType" not in data:
            raise FhirProtocolError("response is not a FHIR resource")
        return data

    def url_for(self, path: str, params: Mapping[str, str] | None = None) -> str:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        return url

    def is_same_server(self, url: str) -> bool:
        p = urllib.parse.urlsplit(url)
        base_path = self._base.path.rstrip("/")
        return (
            p.scheme == self._base.scheme
            and p.netloc == self._base.netloc
            and (p.path.rstrip("/") == base_path or p.path.startswith(base_path + "/"))
        )

    # --- operations -----------------------------------------------------------------

    def metadata(self) -> dict[str, Any]:
        data = self._json(self._request("GET", self.url_for("metadata")))
        if data.get("resourceType") != "CapabilityStatement":
            raise FhirProtocolError("metadata did not return a CapabilityStatement")
        return data

    def read(self, resource_type: str, resource_id: str) -> dict[str, Any] | None:
        try:
            resp = self._request("GET", self.url_for(f"{resource_type}/{resource_id}"))
        except FhirHTTPError as exc:
            if exc.status in {404, 410}:
                return None
            raise
        return self._json(resp)

    def update(self, resource: dict[str, Any]) -> dict[str, Any]:
        """PUT (create-or-update with a client-assigned id)."""
        rtype, rid = resource.get("resourceType"), resource.get("id")
        if not isinstance(rtype, str) or not isinstance(rid, str):
            raise ValueError("resource needs resourceType and id")
        resp = self._request("PUT", self.url_for(f"{rtype}/{rid}"), resource)
        return self._json(resp) if resp.body else {}

    def delete_matching(self, resource_type: str, params: Mapping[str, str]) -> None:
        """Conditional delete (server must allow multiple deletes)."""
        if not params:
            raise ValueError("refusing an unconditional delete")
        self._request("DELETE", self.url_for(resource_type, params))

    def search(
        self, resource_type: str, params: Mapping[str, str], *, max_pages: int
    ) -> Iterator[Page]:
        """Yield search pages, following same-server ``next`` links up to ``max_pages``."""
        url: str | None = self.url_for(resource_type, params)
        pages = 0
        while url is not None:
            if pages >= max_pages:
                raise FhirProtocolError(f"search exceeded {max_pages} pages")
            bundle = self._json(self._request("GET", url))
            if bundle.get("resourceType") != "Bundle":
                raise FhirProtocolError("search did not return a Bundle")
            pages += 1
            yield Page(bundle=bundle, received_at=self.clock())
            url = _next_link(bundle)
            if url is not None and not self.is_same_server(url):
                raise FhirProtocolError("pagination link points outside the configured server")


def _next_link(bundle: Mapping[str, Any]) -> str | None:
    for link in bundle.get("link") or []:
        if isinstance(link, dict) and link.get("relation") == "next":
            url = link.get("url")
            return url if isinstance(url, str) and url else None
    return None


def _retry_delay(headers: Mapping[str, str], default: float) -> float:
    value = headers.get("retry-after")
    if value is not None:
        try:
            return min(max(float(value), 0.0), MAX_RETRY_AFTER_SECONDS)
        except ValueError:
            pass
    return min(default, MAX_RETRY_AFTER_SECONDS)


def _operation_outcome_summary(body: bytes) -> str:
    """First issue code/severity only: diagnostics may echo resource content."""
    try:
        data = json.loads(body)
        issue = (data.get("issue") or [{}])[0]
        return f"{issue.get('severity', 'error')}/{issue.get('code', 'unknown')}"
    except (ValueError, AttributeError, TypeError, IndexError):
        return "non-FHIR error response"
