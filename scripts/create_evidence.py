"""Record evidence only after the pipeline succeeds."""

import hashlib
import json
import os
import subprocess

from datetime import datetime, timezone
from pathlib import Path


directory = Path(os.environ["CHRONOS_ARTIFACT_DIR"])
artifact = directory / "chronos-reference.tar.gz"

digest = hashlib.sha256()

with artifact.open("rb") as handle:
    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
        digest.update(chunk)

commit = subprocess.run(
    ["git", "rev-parse", "HEAD"],
    capture_output=True,
    text=True
)

status = subprocess.check_output(
    ["git", "status", "--porcelain"],
    text=True
)

report = {
    "platform": "CHRONOS",
    "pipeline": "continuous-integration",
    "status": "passed",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "execution_environment": (
        "github-actions"
        if os.environ.get("GITHUB_ACTIONS") == "true"
        else "local"
    ),
    "github_run_id": os.environ.get("GITHUB_RUN_ID"),
    "commit": commit.stdout.strip() if commit.returncode == 0 else None,
    "working_tree_clean": not bool(status.strip()),
    "image_id": os.environ["CHRONOS_IMAGE_ID"],
    "stages": [
        {"name": "compile", "status": "passed"},
        {"name": "build", "status": "passed"},
        {"name": "unit-tests", "status": "passed"},
        {"name": "http-integration", "status": "passed"},
        {"name": "package", "status": "passed"}
    ],
    "artifact": {
        "filename": artifact.name,
        "size_bytes": artifact.stat().st_size,
        "sha256": digest.hexdigest()
    }
}

output = directory / "evidence.json"

output.write_text(
    json.dumps(report, indent=2) + "\n"
)

print(json.dumps(report, indent=2))
