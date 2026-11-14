from fastapi.testclient import TestClient

from app.api.v1.endpoints.health import get_database_check


def test_liveness(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "MedSignal"
    assert "X-Request-ID" in response.headers


def test_readiness_ok(client: TestClient) -> None:
    client.app.dependency_overrides[get_database_check] = lambda: lambda: None  # type: ignore[attr-defined]
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"]["status"] == "ok"


def test_readiness_database_down(client: TestClient) -> None:
    def failing_check() -> None:
        raise ConnectionError("db down")

    client.app.dependency_overrides[get_database_check] = lambda: failing_check  # type: ignore[attr-defined]
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "unavailable"


def test_not_found_uses_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "abc-123"})
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "http_error"
    assert error["request_id"] == "abc-123"


def test_openapi_is_versioned(client: TestClient) -> None:
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    assert "/api/v1/health" in response.json()["paths"]
