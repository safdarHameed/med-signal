"""In-memory fake FHIR R4 server used as an injectable transport (no network).

Implements just what the adapter and publisher use: PUT with versioning (no-op when the
content is unchanged, like HAPI), read, conditional DELETE, and search with
``_lastUpdated=ge``, ``_sort=_lastUpdated``, ``_count`` and ``next`` page links.
Failures can be injected per request.
"""

import json
import urllib.parse
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from app.integrations.fhir.client import FhirClient, Response
from app.integrations.fhir.errors import FhirTransportError
from app.integrations.fhir.timestamps import format_fhir_instant, parse_fhir_datetime

BASE = "http://fhir.test/fhir"


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> datetime:
        self.now += timedelta(**kw)
        return self.now


class FakeFhirServer:
    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.clock = clock
        # (type, id) -> list of versions (each a full resource dict incl. meta)
        self.history: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.deleted: set[tuple[str, str]] = set()
        self.requests: list[tuple[str, str]] = []
        # Callables returning a Response / raising, consulted before handling.
        self.failures: list[Callable[[str, str], Response | None]] = []
        self.next_link_base = BASE
        self._tick = 0

    # --- helpers --------------------------------------------------------------------

    def _stamp(self) -> datetime:
        # Strictly increasing server timestamps (ms resolution) even with a frozen clock.
        self._tick += 1
        return self.clock() + timedelta(milliseconds=self._tick)

    def store(
        self, resource: dict[str, Any], *, last_updated: datetime | None = None
    ) -> dict[str, Any]:
        """Store a version directly (bypassing HTTP), e.g. for malformed test resources."""
        key = (resource["resourceType"], resource["id"])
        versions = self.history.setdefault(key, [])
        body: dict[str, Any] = json.loads(json.dumps(resource))
        meta = dict(body.get("meta") or {})
        meta["versionId"] = str(len(versions) + 1)
        meta["lastUpdated"] = format_fhir_instant(last_updated or self._stamp())
        body["meta"] = meta
        versions.append(body)
        self.deleted.discard(key)
        return body

    def current(self, rtype: str) -> list[dict[str, Any]]:
        return [
            v[-1] for (t, i), v in self.history.items() if t == rtype and (t, i) not in self.deleted
        ]

    @staticmethod
    def _content(resource: dict[str, Any]) -> str:
        body = dict(resource)
        meta = {
            k: v
            for k, v in (body.pop("meta", None) or {}).items()
            if k not in {"versionId", "lastUpdated"}
        }
        return json.dumps({**body, "meta": meta}, sort_keys=True)

    @staticmethod
    def _json(status: int, data: Any) -> Response:
        return Response(
            status, {"content-type": "application/fhir+json"}, json.dumps(data).encode()
        )

    # --- transport ------------------------------------------------------------------

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> Response:
        self.requests.append((method, url))
        for failure in list(self.failures):
            result = failure(method, url)
            if result is not None:
                return result
        parsed = urllib.parse.urlsplit(url)
        path = parsed.path.removeprefix(urllib.parse.urlsplit(BASE).path).strip("/")
        params = dict(urllib.parse.parse_qsl(parsed.query))
        parts = path.split("/") if path else []
        if method == "PUT" and len(parts) == 2:
            resource = json.loads(body or b"{}")
            key = (parts[0], parts[1])
            versions = self.history.get(key)
            if (
                versions
                and key not in self.deleted
                and self._content(versions[-1]) == self._content(resource)
            ):
                return self._json(200, versions[-1])  # no-op update
            return self._json(201 if not versions else 200, self.store(resource))
        if method == "GET" and parts == ["metadata"]:
            return self._json(200, {"resourceType": "CapabilityStatement", "fhirVersion": "4.0.1"})
        if method == "GET" and len(parts) == 2:
            key = (parts[0], parts[1])
            if key not in self.history or key in self.deleted:
                return self._json(
                    404,
                    {
                        "resourceType": "OperationOutcome",
                        "issue": [{"severity": "error", "code": "not-found"}],
                    },
                )
            return self._json(200, self.history[key][-1])
        if method == "DELETE" and len(parts) == 1:
            for t, i in list(self.history):
                if t == parts[0]:
                    self.deleted.add((t, i))
            return self._json(200, {"resourceType": "OperationOutcome", "issue": []})
        if method == "GET" and (len(parts) == 1 or "_getpages" in params):
            return self._search(parts[0] if parts else params["_type"], params)
        return self._json(
            400,
            {
                "resourceType": "OperationOutcome",
                "issue": [{"severity": "error", "code": "not-supported"}],
            },
        )

    def _search(self, rtype: str, params: dict[str, str]) -> Response:
        items = self.current(rtype)
        bound = params.get("_lastUpdated")
        if bound:
            assert bound.startswith("ge")
            since = parse_fhir_datetime(bound[2:])
            items = [r for r in items if parse_fhir_datetime(r["meta"]["lastUpdated"]) >= since]
        items.sort(key=lambda r: (r["meta"]["lastUpdated"], r["id"]))
        count = int(params.get("_count", "100"))
        offset = int(params.get("_getpagesoffset", "0"))
        page = items[offset : offset + count]
        links = []
        if offset + count < len(items):
            query = urllib.parse.urlencode(
                {
                    **{k: v for k, v in params.items() if k != "_getpagesoffset"},
                    "_getpages": "x",
                    "_type": rtype,
                    "_getpagesoffset": str(offset + count),
                }
            )
            links.append({"relation": "next", "url": f"{self.next_link_base}?{query}"})
        return self._json(
            200,
            {
                "resourceType": "Bundle",
                "type": "searchset",
                "total": len(items),
                "link": links,
                "entry": [{"resource": r} for r in page],
            },
        )


def fail_times(
    n: int, *, status: int | None = 503, match: str = ""
) -> Callable[[str, str], Response | None]:
    """Fail the next ``n`` matching requests (HTTP ``status``, or a transport error if None)."""
    remaining = [n]

    def failure(method: str, url: str) -> Response | None:
        if remaining[0] <= 0 or match not in url:
            return None
        remaining[0] -= 1
        if status is None:
            raise FhirTransportError("FHIR server unreachable (ConnectionRefusedError)")
        return Response(
            status,
            {},
            b'{"resourceType":"OperationOutcome","issue":[{"severity":"error","code":"transient"}]}',
        )

    return failure


def make_client(server: FakeFhirServer, **kw: Any) -> FhirClient:
    sleeps: list[float] = []
    client = FhirClient(BASE, transport=server, sleep=sleeps.append, clock=server.clock, **kw)
    client.sleeps = sleeps  # type: ignore[attr-defined]
    return client


T0 = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
