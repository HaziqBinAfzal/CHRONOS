"""Persistent local execution jobs."""

import json
import subprocess
import sys
import threading

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]

DIRECTORY = ROOT / "storage/jobs"

DIRECTORY.mkdir(parents=True, exist_ok=True)

LOCK = threading.RLock()

ACTIVE = None


def now():
    return datetime.now(timezone.utc).isoformat()


def persist(job):

    path = DIRECTORY / (job["id"] + ".json")
    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(job, indent=2) + "\n"
    )

    temporary.replace(path)


def recover():

    for path in DIRECTORY.glob("*.json"):

        job = json.loads(path.read_text())

        if job["status"] in ("queued", "running"):

            job["status"] = "interrupted"
            job["finished_at"] = now()

            persist(job)


def execute(job, command):

    global ACTIVE

    try:

        with LOCK:
            job["status"] = "running"
            job["started_at"] = now()
            persist(job)

        log_path = DIRECTORY / (job["id"] + ".log")

        with log_path.open("w") as handle:

            result = subprocess.run(
                command,
                cwd=ROOT,
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=1800
            )

        job["exit_code"] = result.returncode

        job["status"] = (
            "completed"
            if result.returncode == 0
            else "failed"
        )

    except subprocess.TimeoutExpired:

        job["status"] = "timed-out"

    except Exception as error:

        job["status"] = "failed"
        job["error"] = str(error)

    finally:

        with LOCK:

            job["finished_at"] = now()

            persist(job)

            ACTIVE = None


def submit(action, run_id=None):

    global ACTIVE

    commands = {
        "validate": [
            sys.executable,
            "scripts/pipeline.py"
        ],
        "benchmark": [
            "bash",
            "scripts/run_benchmark.sh"
        ],
        "investigate-demo": [
            sys.executable,
            "scripts/verify_investigation.py"
        ],
        "verify-release": [
            sys.executable,
            "scripts/verify_release.py",
            run_id
        ],
        "deploy": [
            sys.executable,
            "scripts/deploy.py",
            "deploy",
            run_id
        ],
        "rollback": [
            sys.executable,
            "scripts/deploy.py",
            "rollback"
        ]
    }

    if action not in commands:
        raise ValueError("Unsupported action")

    with LOCK:

        if ACTIVE is not None:
            raise RuntimeError(
                "Another engineering job is running"
            )

        job = {
            "id": uuid4().hex,
            "action": action,
            "run_id": run_id,
            "status": "queued",
            "created_at": now(),
            "started_at": None,
            "finished_at": None,
            "exit_code": None
        }

        persist(job)

        ACTIVE = job["id"]

        threading.Thread(
            target=execute,
            args=(job, commands[action]),
            daemon=True
        ).start()

        return dict(job)
