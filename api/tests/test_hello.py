from fastapi.testclient import TestClient

from services.project_service.bootstrap import create_app


def test_health() -> None:
    response = TestClient(create_app()).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_hello() -> None:
    response = TestClient(create_app()).get("/api/v1/hello")

    assert response.status_code == 200
    assert response.json() == {"message": "Hello World from the ASIC Dashboard API"}
