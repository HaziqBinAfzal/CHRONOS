"""Bounded asynchronous intelligence operations."""

import copy
import json
import os
import tempfile
from pathlib import Path
import threading
import uuid
import re

from concurrent.futures import ThreadPoolExecutor

from backend.engines.repository.engine import now

from backend.services.intelligence import (
    dispatch, validate_project
)


LOCK = threading.Lock()

ROOT = Path(__file__).resolve().parents[2]

STATE_FILE = (
    ROOT / "storage/intelligence-jobs/history.json"
)

MAX_HISTORY_BYTES = 32 * 1024 * 1024

JOBS = {}

HISTORY_ERROR = None


EXECUTOR = ThreadPoolExecutor(
    max_workers=1,
    thread_name_prefix="chronos-intelligence"
)

MAX_HISTORY = 64


def load_history(path=None):

    path = STATE_FILE if path is None else path

    if path.is_symlink():
        raise ValueError("Invalid job history path")

    if not path.exists():
        return {}

    if not path.is_file():
        raise ValueError("Invalid job history file")

    if path.stat().st_size > MAX_HISTORY_BYTES:
        raise ValueError("Job history exceeds size limit")

    records = json.loads(path.read_text())

    if not isinstance(records, dict):
        raise ValueError("Invalid job history")

    loaded = {}

    for job_id, job in list(records.items())[-MAX_HISTORY:]:

        if not re.fullmatch(r"[a-f0-9]{32}", job_id):
            raise ValueError("Invalid persisted job identifier")

        if not isinstance(job, dict):
            raise ValueError("Invalid persisted job")

        if job.get("job_id") != job_id:
            raise ValueError("Job identity mismatch")

        if not re.fullmatch(
            r"[a-f0-9]{16}", job.get("project_id", "")
        ):
            raise ValueError("Invalid persisted project")

        if job.get("action") not in ("ask", "workflow"):
            raise ValueError("Invalid persisted action")

        if job.get("deployment_authorized") is not False:
            raise ValueError("Invalid authorization state")

        if job.get("status") in ("queued", "running"):

            job["status"] = "interrupted"
            job["finished_at"] = now()
            job["result"] = None
            job["message"] = (
                "Service restarted before operation completed. "
                "Submit a new operation when ready."
            )

        if job.get("status") not in (
            "completed", "failed", "interrupted"
        ):
            raise ValueError("Invalid persisted job status")

        loaded[job_id] = job

    return loaded


def persist_history(records):

    parent = STATE_FILE.parent

    parent.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    if parent.is_symlink() or STATE_FILE.is_symlink():
        raise ValueError("Invalid job history location")

    encoded = json.dumps(
        records,
        ensure_ascii=False,
        allow_nan=False
    ).encode("utf-8")

    if len(encoded) > MAX_HISTORY_BYTES:
        raise ValueError("Job history storage limit exceeded")

    fd, filename = tempfile.mkstemp(
        prefix=".history-",
        dir=parent
    )

    temporary = Path(filename)

    try:

        with os.fdopen(fd, "wb") as stream:

            os.fchmod(stream.fileno(), 0o600)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, STATE_FILE)

    finally:

        temporary.unlink(missing_ok=True)


try:
    JOBS.update(load_history())
except (OSError, ValueError, TypeError) as error:
    HISTORY_ERROR = type(error).__name__
    print(
        "[V2 HISTORY ERROR]",
        HISTORY_ERROR,
        flush=True
    )



def validate(payload):

    if not isinstance(payload, dict):

        raise ValueError("Expected JSON object")

    action = payload.get("action")

    if action not in ("ask", "workflow"):

        raise ValueError("Unsupported intelligence action")

    project_id = payload.get("project_id")

    validate_project(project_id)

    if action == "ask":

        allowed = {
            "action", "project_id", "question"
        }

        question = payload.get("question")

        if not isinstance(question, str):

            raise ValueError("Question required")

        if not 1 <= len(question.strip()) <= 1000:

            raise ValueError(
                "Question must contain 1–1000 characters"
            )

    else:

        allowed = {
            "action",
            "project_id",
            "approve_execution"
        }

        if type(
            payload.get("approve_execution", False)
        ) is not bool:

            raise ValueError("Invalid execution approval")

    if set(payload) - allowed:

        raise ValueError("Unexpected request fields")

    return copy.deepcopy(payload)


def update(job_id, **fields):

    with LOCK:

        records = copy.deepcopy(JOBS)

        records[job_id].update(fields)

        persist_history(records)

        JOBS.clear()
        JOBS.update(records)


def worker(job_id, payload):

    try:

        update(
            job_id,
            status="running",
            started_at=now(),
            message="Executing intelligence operation"
        )

        result = dispatch(payload)

        update(
            job_id,
            status="completed",
            result=result,
            finished_at=now(),
            message="Operation completed"
        )

    except Exception as error:

        print(
            "[V2 JOB ERROR]",
            type(error).__name__,
            flush=True
        )

        update(
            job_id,
            status="failed",
            finished_at=now(),
            message=(
                "Intelligence operation failed. "
                "Review local service logs."
            )
        )


def submit(payload):

    payload = validate(payload)

    with LOCK:

        if HISTORY_ERROR is not None:
            raise RuntimeError(
                "Persistent job history requires local review"
            )

        if any(
            job["status"] in ("queued", "running")
            for job in JOBS.values()
        ):

            raise RuntimeError(
                "Another intelligence operation is active"
            )

        records = copy.deepcopy(JOBS)

        while len(records) >= MAX_HISTORY:

            oldest = next(iter(records))

            del records[oldest]

        job_id = uuid.uuid4().hex

        job = {
            "job_id": job_id,
            "action": payload["action"],
            "project_id": payload["project_id"],
            "status": "queued",
            "created_at": now(),
            "message": "Waiting for intelligence engine",
            "result": None,
            "deployment_authorized": False
        }

        records[job_id] = job

        persist_history(records)

        JOBS.clear()
        JOBS.update(records)

        response = copy.deepcopy(job)

    try:

        EXECUTOR.submit(
            worker, job_id, payload
        )

    except Exception:

        update(
            job_id,
            status="failed",
            message="Unable to schedule operation"
        )

        raise

    return response


def get(job_id):

    if not re.fullmatch(r"[a-f0-9]{32}", job_id):

        raise ValueError("Invalid job identifier")

    with LOCK:

        if job_id not in JOBS:

            raise FileNotFoundError("Job not found")

        return copy.deepcopy(JOBS[job_id])
