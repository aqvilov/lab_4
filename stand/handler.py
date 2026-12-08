#!/usr/local/bin/python
import json
from pathlib import Path
import re
import sys

request = json.load(sys.stdin)
project = request["project"]
release = request["release"]
if type(project) is not int or project < 1 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}", release):
    sys.exit(2)
path = Path.home() / f"project-{project}.release"
operation = request["op"]
if operation == "install":
    path.write_text(release, encoding="utf-8")
elif operation == "verify":
    sys.exit(int(not path.exists() or path.read_text(encoding="utf-8") != release))
elif operation != "probe":
    sys.exit(2)

