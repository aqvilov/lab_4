"""Run a repeatable HTTP demonstration against the local Compose stack."""
import json
from urllib.request import Request, urlopen
from uuid import uuid4
import os

base = os.environ.get("LAB_URL", "http://127.0.0.1:8243")


def call(path, body=None, method="POST"):
    request = Request(base + path, method=method,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        return json.load(response)


def main():
    pid = call("/projects", {"name": "demo-" + uuid4().hex[:12]})["id"]
    versions, runs = [], []
    for label in ("v1", "v2"):
        version = call(f"/projects/{pid}/versions", {
            "author": "student", "manifest": {"release": label, "steps": ["install", "verify"]}})
        versions.append(version["id"])
        plan = call("/plans", {"version_id": version["id"], "hosts": ["lab-a", "lab-b"]})
        run = call(f"/plans/{plan['id']}/runs")
        assert run["status"] == "ok", run
        runs.append(run)
    source = runs[-1]["id"]
    restored = call(f"/runs/{source}/rollback")
    assert restored["source_run_id"] == source and restored["id"] != source
    assert restored["plan"]["version_id"] == versions[0] and restored["status"] == "ok"
    assert call(f"/runs/{source}", method="GET") == runs[-1]
    mixed = call("/plans", {"version_id": versions[1], "hosts": ["lab-a", "lab-offline"]})
    partial = call(f"/plans/{mixed['id']}/runs")
    failed = next(e for e in partial["events"] if e["host"] == "lab-offline")
    assert partial["status"] == "failed" and failed["exit_code"] is None
    print(json.dumps({"project": pid, "versions": versions, "runs": [r["id"] for r in runs],
                      "events_in_success": len(runs[-1]["events"]), "rollback": restored["id"],
                      "restored_version": restored["plan"]["version_id"],
                      "mixed_run": partial["id"], "offline": failed}, indent=2))


if __name__ == "__main__":
    main()

