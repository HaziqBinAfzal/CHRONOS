"""Local, persistent investigation job history."""

import json
import os
import re
import tempfile
import threading

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / "storage/conversation-memory"

MAX_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 64

LOCK = threading.RLock()


def validate_id(identifier):

    if not isinstance(identifier, str):
        raise ValueError("Invalid investigation identity")

    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise ValueError("Invalid investigation identity")

    return identifier


def directory():

    STORAGE.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    if STORAGE.is_symlink():
        raise ValueError("Invalid memory directory")

    return STORAGE


def validate(record):

    if not isinstance(record, dict):
        raise ValueError("Invalid conversation record")

    validate_id(record["job_id"])

    if record.get("deployment_authorized") is not False:
        raise ValueError("Invalid authorization state")

    if record.get("status") not in {
        "queued", "running", "completed",
        "failed", "interrupted"
    }:
        raise ValueError("Invalid investigation state")

    return record


def store(record):

    validate(record)

    with LOCK:

        root = directory()

        target = root / (
            record["job_id"] + ".json"
        )

        if target.is_symlink():
            raise ValueError("Invalid record destination")

        data = json.dumps(
            record,
            ensure_ascii=False,
            allow_nan=False
        ).encode()

        if len(data) > MAX_BYTES:
            raise ValueError("Investigation record too large")

        fd, temporary = tempfile.mkstemp(
            dir=root,
            suffix=".tmp"
        )

        try:

            with os.fdopen(fd, "wb") as handle:

                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())

            os.chmod(temporary, 0o600)

            os.replace(temporary, target)

        finally:

            if os.path.exists(temporary):
                os.unlink(temporary)

        records = sorted(
            (
                path for path in root.glob("*.json")
                if not path.is_symlink()
                and re.fullmatch(
                    r"[a-f0-9]{32}", path.stem
                )
            ),
            key=lambda path: path.stat().st_mtime_ns,
            reverse=True
        )

        for path in records[MAX_RECORDS:]:
            path.unlink()


def recover(identifier):

    validate_id(identifier)

    with LOCK:

        target = directory() / (
            identifier + ".json"
        )

        if not target.exists():
            return None

        if (
            target.is_symlink()
            or not target.is_file()
            or target.stat().st_size > MAX_BYTES
        ):
            raise ValueError("Invalid investigation record")

        record = validate(
            json.loads(target.read_text())
        )

        if record["job_id"] != identifier:
            raise ValueError("Investigation identity mismatch")

        if record["status"] in {"queued", "running"}:

            record["status"] = "interrupted"
            record["result"] = None

            record["message"] = (
                "The previous investigation was interrupted "
                "by a service restart. Start a new investigation "
                "to continue."
            )

            store(record)

        return record


def history():

    with LOCK:

        root = directory()

        records = []

        for path in sorted(
            root.glob("*.json"),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True
        )[:MAX_RECORDS]:

            if path.is_symlink():
                continue

            try:

                if path.stat().st_size > MAX_BYTES:
                    continue

                record = validate(
                    json.loads(path.read_text())
                )

                if record["job_id"] != path.stem:
                    continue

                records.append({
                    "job_id": record["job_id"],
                    "project_id": record.get("project_id"),
                    "question": record.get("question"),
                    "status": record["status"],
                    "deployment_authorized": False
                })

            except (
                ValueError, KeyError,
                OSError, TypeError
            ):
                continue

        return records
