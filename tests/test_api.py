import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.main as main
from app.database import Base, session
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path}/test.db"))
    Base.metadata.create_all(engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setenv("LAB_STATE", str(tmp_path / "nodes"))
    monkeypatch.setenv("LAB_TRANSPORT", "local")

    def get_test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[session] = get_test_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(session)
        engine.dispose()


def project(c):
    response = c.post("/projects", json={"name": uuid4().hex})
    assert response.status_code == 201
    return response.json()["id"]


def publish(c, pid, release, steps=("install", "verify")):
    res = c.post(f"/projects/{pid}/versions", json={
        "author": "operator", "manifest": {"release": release, "steps": steps}})
    assert res.status_code == 201
    return res.json()["id"]


def run(c, version, hosts=("lab-a",)):
    p = c.post("/plans", json={"version_id": version, "hosts": hosts})
    assert p.status_code == 201
    r = c.post(f"/plans/{p.json()['id']}/runs")
    assert r.status_code == 200
    return r.json()


def test_contract(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert sum(len(ops) for url, ops in paths.items() if url != "/health") == 12
    assert client.get("/health").json() == {"status": "ok"}


def test_project_crud(client):
    pid = project(client)
    name = "renamed-" + uuid4().hex
    assert client.patch(f"/projects/{pid}", json={"name": name}).json()["name"] == name
    assert client.get(f"/projects/{pid}").json()["name"] == name
    assert any(p["id"] == pid for p in client.get("/projects").json())
    assert client.post("/projects", json={"name": name}).status_code == 409
    assert client.delete(f"/projects/{pid}").status_code == 204
    assert client.get(f"/projects/{pid}").status_code == 404


def test_validation_and_immutable_version(client):
    pid = project(client)
    url = f"/projects/{pid}/validate"
    assert client.post(url, json={"release": "a", "steps": ["install"]}).status_code == 200
    assert client.post(url, json={"release": "a", "steps": ["verify", "install"]}).status_code == 422
    vid = publish(client, pid, "v1")
    original = client.get(f"/versions/{vid}").json()
    publish(client, pid, "v2")
    assert original == client.get(f"/versions/{vid}").json()
    assert client.delete(f"/projects/{pid}").status_code == 409


def test_unreachable_and_idempotent_start(client):
    vid = publish(client, project(client), "v1")
    r = run(client, vid, ["lab-a", "lab-offline"])
    assert r["status"] == "failed"
    offline = [e for e in r["events"] if e["host"] == "lab-offline"]
    assert len(offline) == 1 and offline[0]["exit_code"] is None
    assert offline[0]["status"] == "unreachable"
    assert client.post(f"/plans/{r['plan']['id']}/runs").json() == r


def test_failed_step_has_code(client):
    r = run(client, publish(client, project(client), "new", ["verify"]))
    assert r["events"][-1]["exit_code"] == 1 and r["status"] == "failed"


def test_recovery(client):
    pid = project(client)
    v1 = publish(client, pid, "v1")
    hosts = ["lab-a", "lab-b"]
    first = run(client, v1, hosts)
    assert client.post(f"/runs/{first['id']}/rollback").status_code == 409
    current = run(client, publish(client, pid, "v2"), hosts)
    url = f"/runs/{current['id']}/rollback"
    rollback = client.post(url).json()
    assert rollback["source_run_id"] == current["id"] and rollback["id"] != current["id"]
    assert rollback["plan"]["version_id"] == v1 and rollback["status"] == "ok"
    assert client.post(url).json() == rollback
    assert client.get(f"/runs/{current['id']}").json() == current


def test_mixed_prior_versions(client):
    pid = project(client)
    run(client, publish(client, pid, "a"), ["lab-a"])
    run(client, publish(client, pid, "b"), ["lab-b"])
    current = run(client, publish(client, pid, "c"), ["lab-a", "lab-b"])
    assert client.post(f"/runs/{current['id']}/rollback").status_code == 409


def test_invalid_target(client):
    vid = publish(client, project(client), "v1")
    for hosts in ([], ["lab-a", "lab-a"], ["unregistered"]):
        assert client.post("/plans", json={"version_id": vid, "hosts": hosts}).status_code == 422

