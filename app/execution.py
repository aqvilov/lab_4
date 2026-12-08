from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select, text

from . import models as m
from .transport import ConnectionLost, step


def lock_execution(db):
    # Both normal runs and rollbacks serialize modifications to the shared lab inventory.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(24003)"))
    else:
        db.execute(text("BEGIN IMMEDIATE"))


def execute_host(host, version):
    events = []
    for operation in ["probe", *version.manifest["steps"]]:
        try:
            code = step(host, operation, version.project_id, version.manifest["release"])
            status = "ok" if code == 0 else "failed"
        except ConnectionLost:
            code, status = None, "unreachable"
        events.append(m.StepResult(host=host, step=operation, exit_code=code,
                                   status=status, occurred_at=m.now()))
        if status != "ok":
            break
    return events


def execute(db, plan, source=None):
    existing = db.scalar(select(m.Run).where(m.Run.plan_id == plan.id))
    if existing is not None:
        return existing
    version = db.get(m.Version, plan.version_id)
    run = m.Run(plan_id=plan.id, status="ok", source_run_id=source)
    db.add(run)
    db.flush()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(execute_host, host, version) for host in plan.hosts]
        for future in futures:
            for event in future.result():
                event.run_id = run.id
                db.add(event)
                if event.status != "ok":
                    run.status = "failed"
    db.commit()
    return run


def report(db, run):
    plan = db.get(m.Plan, run.plan_id)
    events = db.scalars(select(m.StepResult).where(m.StepResult.run_id == run.id)
                        .order_by(m.StepResult.occurred_at, m.StepResult.id)).all()
    return {"id": run.id, "plan": plan, "source_run_id": run.source_run_id,
            "status": run.status, "events": events}


def previous_version(db, source, plan):
    current = db.get(m.Version, plan.version_id)
    candidates = db.execute(
        select(m.Run, m.Plan).join(m.Plan, m.Plan.id == m.Run.plan_id)
        .join(m.Version, m.Version.id == m.Plan.version_id)
        .where(m.Run.id < source.id, m.Version.project_id == current.project_id,
               m.Plan.environment == plan.environment, m.Version.id != current.id)
        .order_by(m.Run.id.desc())
    )
    prior = {}
    for run, previous_plan in candidates:
        needed = (set(previous_plan.hosts) & set(plan.hosts)) - prior.keys()
        if not needed:
            continue
        events = db.scalars(select(m.StepResult).where(m.StepResult.run_id == run.id)).all()
        for host in needed:
            states = [event.status for event in events if event.host == host]
            if states and all(state == "ok" for state in states):
                prior[host] = previous_plan.version_id
        if len(prior) == len(plan.hosts):
            break
    versions = set(prior.values())
    if len(prior) == len(plan.hosts) and len(versions) == 1:
        return versions.pop()
    return None

