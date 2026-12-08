from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from . import models as m
from . import schemas as s
from .database import Base, engine, session
from .metrics import RequestMetrics, metrics

DB = Annotated[Session, Depends(session)]


@asynccontextmanager
async def lifespan(app):
    Path(".local").mkdir(exist_ok=True)
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Deployment Lab", version="1.0", lifespan=lifespan)
app.add_middleware(RequestMetrics)
app.add_api_route("/metrics", metrics, methods=["GET"], include_in_schema=False)


def find(db, model, key):
    value = db.get(model, key)
    if value is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return value


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "resource already exists or is in use") from exc


@app.get("/health", tags=["service"], responses={503: {"description": "Database unavailable"}})
def health(db: DB):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "database unavailable") from exc
    return {"status": "ok"}


@app.post("/projects", response_model=s.ProjectView, status_code=201, tags=["T1"])
def create_project(body: s.ProjectInput, db: DB):
    project = m.Project(name=body.name)
    db.add(project)
    commit(db)
    return project


@app.get("/projects", response_model=list[s.ProjectView], tags=["T1"])
def list_projects(db: DB):
    return db.scalars(select(m.Project).order_by(m.Project.id)).all()


@app.get("/projects/{project_id}", response_model=s.ProjectView, tags=["T1"])
def read_project(project_id: int, db: DB):
    return find(db, m.Project, project_id)


@app.patch("/projects/{project_id}", response_model=s.ProjectView, tags=["T1"])
def rename_project(project_id: int, body: s.ProjectInput, db: DB):
    project = find(db, m.Project, project_id)
    project.name = body.name
    commit(db)
    return project


@app.delete("/projects/{project_id}", status_code=204, tags=["T1"])
def delete_project(project_id: int, db: DB):
    project = find(db, m.Project, project_id)
    if db.scalar(select(m.Version.id).where(m.Version.project_id == project_id).limit(1)):
        raise HTTPException(409, "published versions belong to this project")
    db.delete(project)
    commit(db)
    return Response(status_code=204)


@app.post("/projects/{project_id}/validate", tags=["T1"])
def validate(project_id: int, body: s.Manifest, db: DB):
    find(db, m.Project, project_id)
    return {"valid": True, "steps": len(body.steps)}


@app.post("/projects/{project_id}/versions", response_model=s.VersionView, status_code=201, tags=["T1"])
def publish(project_id: int, body: s.Publication, db: DB):
    find(db, m.Project, project_id)
    version = m.Version(project_id=project_id, author=body.author, manifest=body.manifest.model_dump())
    db.add(version)
    commit(db)
    return version


@app.get("/versions/{version_id}", response_model=s.VersionView, tags=["T1"])
def read_version(version_id: int, db: DB):
    return find(db, m.Version, version_id)


@app.post("/plans", response_model=s.PlanView, status_code=201, tags=["T2"])
def create_plan(body: s.PlanInput, db: DB):
    find(db, m.Version, body.version_id)
    plan = m.Plan(**body.model_dump())
    db.add(plan)
    commit(db)
    return plan


@app.post("/plans/{plan_id}/runs", response_model=s.RunView, tags=["T2"])
def start_run(plan_id: int, db: DB):
    from .execution import execute, lock_execution, report

    lock_execution(db)
    plan = find(db, m.Plan, plan_id)
    return report(db, execute(db, plan))


@app.get("/runs/{run_id}", response_model=s.RunView, tags=["T3"])
def read_run(run_id: int, db: DB):
    from .execution import report

    return report(db, find(db, m.Run, run_id))


@app.post("/runs/{run_id}/rollback", response_model=s.RunView, tags=["T3"])
def rollback(run_id: int, db: DB):
    from .execution import execute, lock_execution, previous_version, report

    lock_execution(db)
    source = find(db, m.Run, run_id)
    existing = db.scalar(select(m.Run).where(m.Run.source_run_id == source.id))
    if existing is not None:
        return report(db, existing)
    original = db.get(m.Plan, source.plan_id)
    target = previous_version(db, source, original)
    if target is None:
        raise HTTPException(409, "no common previous successful version for these hosts")
    plan = m.Plan(version_id=target, environment=original.environment, hosts=original.hosts)
    db.add(plan)
    db.flush()
    return report(db, execute(db, plan, source=source.id))

