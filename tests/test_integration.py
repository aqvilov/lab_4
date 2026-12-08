import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from testcontainers.postgres import PostgresContainer

import app.main as main


@pytest.fixture(scope="module")
def postgres_url():
    with PostgresContainer("postgres:16-alpine", driver="psycopg") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture
def api(postgres_url, monkeypatch, tmp_path):
    engine = create_engine(postgres_url)
    monkeypatch.setattr(main, "engine", engine)
    # The dependency resolves its engine in app.database, separately from lifespan.
    monkeypatch.setattr("app.database.engine", engine)
    monkeypatch.setenv("LAB_TRANSPORT", "local")
    monkeypatch.setenv("LAB_STATE", str(tmp_path / "nodes"))
    try:
        with TestClient(main.app) as client:
            yield client, engine
    finally:
        engine.dispose()


def create_version(client, project_id, release):
    response = client.post(f"/projects/{project_id}/versions", json={
        "author": "operator", "manifest": {"release": release, "steps": ["install", "verify"]},
    })
    assert response.status_code == 201
    return response.json()


def test_t1_schema_and_version_persistence(api, postgres_url):
    client, engine = api
    assert {"projects", "versions", "plans", "runs", "step_results"} <= set(inspect(engine).get_table_names())
    assert client.get("/health").json() == {"status": "ok"}
    project = client.post("/projects", json={"name": "integration-t1"})
    assert project.status_code == 201
    project_id = project.json()["id"]
    first = create_version(client, project_id, "v1")
    second = create_version(client, project_id, "v2")
    assert second["id"] != first["id"]
    reopened = create_engine(postgres_url)
    try:
        from sqlalchemy.orm import Session

        from app.models import Version

        with Session(reopened) as db:
            assert db.get(Version, first["id"]).manifest == first["manifest"]
    finally:
        reopened.dispose()
    assert client.get(f"/versions/{first['id']}").json() == first
    assert client.delete(f"/projects/{project_id}").status_code == 409
