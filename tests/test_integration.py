import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

import app.main as main
from app.models import Version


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
        with Session(reopened) as db:
            assert db.get(Version, first["id"]).manifest == first["manifest"]
    finally:
        reopened.dispose()
    assert client.get(f"/versions/{first['id']}").json() == first
    assert client.delete(f"/projects/{project_id}").status_code == 409


def start_plan(client, version_id, hosts):
    plan = client.post("/plans", json={"version_id": version_id, "hosts": hosts})
    assert plan.status_code == 201
    url = f"/plans/{plan.json()['id']}/runs"
    started = client.post(url)
    assert started.status_code == 200
    return url, started.json()


def test_t2_idempotent_run_and_offline_event(api):
    client, _ = api
    project = client.post("/projects", json={"name": "integration-t2"}).json()
    version = create_version(client, project["id"], "v1")
    url, run = start_plan(client, version["id"], ["lab-a", "lab-offline"])
    assert run["status"] == "failed"
    actual = {(e["host"], e["step"], e["status"], e["exit_code"]) for e in run["events"]}
    assert len(run["events"]) == 4
    assert actual == {
        ("lab-a", "probe", "ok", 0), ("lab-a", "install", "ok", 0),
        ("lab-a", "verify", "ok", 0), ("lab-offline", "probe", "unreachable", None),
    }
    assert client.post(url).json() == run
    assert client.get(f"/runs/{run['id']}").json() == run


def test_t3_restores_previous_version_without_rewriting_history(api):
    client, _ = api
    project = client.post("/projects", json={"name": "integration-t3"}).json()
    hosts = ["lab-a", "lab-b"]
    first = create_version(client, project["id"], "v1")
    _, first_run = start_plan(client, first["id"], hosts)
    assert first_run["status"] == "ok"
    assert client.post(f"/runs/{first_run['id']}/rollback").status_code == 409
    second = create_version(client, project["id"], "v2")
    _, current = start_plan(client, second["id"], hosts)
    assert current["status"] == "ok"
    original_url = f"/runs/{current['id']}"
    response = client.post(original_url + "/rollback")
    assert response.status_code == 200
    rollback = response.json()
    assert rollback["id"] != current["id"]
    assert rollback["source_run_id"] == current["id"]
    assert rollback["plan"]["version_id"] == first["id"]
    assert rollback["status"] == "ok"
    assert client.get(original_url).json() == current
    assert client.post(original_url + "/rollback").json() == rollback
