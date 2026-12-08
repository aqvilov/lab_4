from unittest.mock import Mock

from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy.exc import OperationalError

from app.database import session
from app.main import app


def sample(client, name, labels):
    families = text_string_to_metric_families(client.get("/metrics").text)
    return next((s.value for f in families for s in f.samples
                 if s.name == name and s.labels == labels), 0)


def test_missing_projects_use_one_metric_series(monkeypatch):
    db = Mock()
    db.get.return_value = None
    monkeypatch.setitem(app.dependency_overrides, session, lambda: db)
    client = TestClient(app)
    labels = {"method": "GET", "route": "/projects/{project_id}"}
    counter = {**labels, "status": "404"}
    before = sample(client, "http_requests_total", counter)
    durations = sample(client, "http_request_duration_seconds_count", labels)
    for pid in (8531, 8532):
        assert client.get(f"/projects/{pid}").status_code == 404
    assert sample(client, "http_requests_total", counter) == before + 2
    assert sample(client, "http_request_duration_seconds_count", labels) == durations + 2
    assert 'route="/metrics"' not in client.get("/metrics").text


def test_health_returns_503_if_database_is_unavailable(monkeypatch):
    db = Mock()
    db.execute.side_effect = OperationalError("SELECT 1", {}, RuntimeError("offline"))
    monkeypatch.setitem(app.dependency_overrides, session, lambda: db)
    client = TestClient(app)
    counter = {"method": "GET", "route": "/health", "status": "503"}
    before = sample(client, "http_requests_total", counter)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}
    assert sample(client, "http_requests_total", counter) == before + 1
