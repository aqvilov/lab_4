"""Fixed lab operations for configured hosts. HTTP input never supplies a shell command."""
import json
import os
from pathlib import Path
import subprocess


class ConnectionLost(Exception):
    pass


def step(host, operation, project_id, release):
    if host == "lab-offline":
        raise ConnectionLost("offline inventory fixture")
    mode = os.getenv("LAB_TRANSPORT", "local")
    if mode == "local":
        directory = Path(os.getenv("LAB_STATE", ".local/targets")) / host
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / str(project_id)
        if operation == "install":
            target.write_text(release, encoding="utf-8")
        if operation == "verify":
            return int(not target.exists() or target.read_text(encoding="utf-8") != release)
        return 0
    if mode != "ssh":
        raise RuntimeError("unknown LAB_TRANSPORT")
    identity = Path("/lab-keys") / host
    command = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=3",
               "-o", f"UserKnownHostsFile={identity / 'known_hosts'}",
               "-i", str(identity / "identity"), f"lab@{host}"]
    payload = json.dumps({"op": operation, "project": project_id, "release": release})
    try:
        result = subprocess.run(command, input=payload, text=True, capture_output=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConnectionLost("SSH unavailable") from exc
    if result.returncode == 255:
        raise ConnectionLost("SSH connection failed")
    return result.returncode

