"""Read-only synchronization of existing CHRONOS evidence."""

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
STORAGE = ROOT / "storage"
DIST = ROOT / "frontend/dist/chronos-v3"
STATE = STORAGE / "synchronization"

INTERVAL = 15

EXPORTERS = {
    "repository": "scripts.repository_v3",
    "security": "scripts.security_v3",
    "remediation": "scripts.remediation_v3",
    "performance": "scripts.performance_v3",
    "release": "scripts.release_v3"
}

PATTERNS = {
    "repository": [
        "projects.db",
        "projects/*/knowledge.db",
        "freshness/*.json",
        "workflows/*/workflow.json"
    ],
    "security": [
        "security/*/report.json",
        "security/*/sbom.json"
    ],
    "remediation": [
        "remediation/*/report.json",
        "remediation/*/compatibility.json",
        "remediation/*/candidate.patch"
    ],
    "performance": [
        "baselines/*.json",
        "benchmarks/*.json",
        "regressions/*.json",
        "pipelines/*/regression.json",
        "verification/*.json",
        "verification/investigation-*/investigation.json"
    ],
    "release": [
        "governance/*/release.json",
        "governance/*/approval.json",
        "governance/*/release-evidence.zip",
        "application-releases/*/application.json",
        "application-releases/*/approval.json",
        "application-releases/*/assurance.json",
        "application-releases/*/application.tar.gz"
    ]
}

def now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(category):

    records = set()

    for pattern in PATTERNS[category]:

        for path in STORAGE.glob(pattern):

            if (
                path.is_symlink()
                or path.parent.is_symlink()
                or not path.is_file()
            ):
                continue

            try:
                info = path.stat()

                records.add((
                    str(path.relative_to(STORAGE)),
                    info.st_size,
                    info.st_mtime_ns,
                    info.st_ctime_ns
                ))

            except FileNotFoundError:
                continue

    module = ROOT / (
        EXPORTERS[category].replace(".", "/") + ".py"
    )

    info = module.stat()

    records.add((
        str(module.relative_to(ROOT)),
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns
    ))

    encoded = json.dumps(
        sorted(records),
        separators=(",", ":")
    ).encode()

    return hashlib.sha256(encoded).hexdigest()


def atomic_json(path, data):

    path.parent.mkdir(parents=True, exist_ok=True)

    fd, name = tempfile.mkstemp(
        prefix=".sync-",
        dir=path.parent
    )

    temporary = Path(name)

    try:

        with os.fdopen(fd, "w") as stream:

            json.dump(
                data,
                stream,
                indent=2,
                allow_nan=False
            )

            stream.flush()
            os.fsync(stream.fileno())

        temporary.replace(path)

    finally:
        temporary.unlink(missing_ok=True)


def run_exporter(category):

    result = subprocess.run(
        [sys.executable, "-m", EXPORTERS[category]],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120
    )

    if result.returncode:

        raise RuntimeError(
            f"Exporter exited with code {result.returncode}"
        )

    return result.stdout[-4000:]


def synchronize(previous, force=False):

    started = time.monotonic()

    results = {}

    for category in EXPORTERS:

        old = previous.get(category, {})

        try:

            before = fingerprint(category)

            if (
                not force
                and old.get("fingerprint") == before
                and old.get("status") == "passed"
            ):

                results[category] = {
                    **old,
                    "action": "unchanged"
                }

                continue

            output = run_exporter(category)

            after = fingerprint(category)

            if before != after:

                results[category] = {
                    "status": "retry-required",
                    "action": "source-changed",
                    "updated_at": now()
                }

                continue

            results[category] = {
                "status": "passed",
                "action": "refreshed",
                "fingerprint": after,
                "updated_at": now()
            }

            print(
                "[SYNC]", category, "refreshed",
                flush=True
            )

            if output.strip():
                print(output.strip(), flush=True)

        except (
            OSError,
            ValueError,
            RuntimeError,
            subprocess.TimeoutExpired
        ) as error:

            results[category] = {
                "status": "failed",
                "action": "retry-required",
                "error": type(error).__name__,
                "updated_at": now()
            }

            print(
                "[SYNC ERROR]", category,
                type(error).__name__,
                flush=True
            )

    healthy = all(
        result["status"] == "passed"
        for result in results.values()
    )

    report = {
        "schema_version": 1,
        "generated_at": now(),
        "status": "healthy" if healthy else "degraded",
        "interval_seconds": INTERVAL,
        "duration_seconds": round(
            time.monotonic() - started, 3
        ),
        "categories": results,
        "deployment_authorized": False,
        "scope": "Existing local evidence exports"
    }

    atomic_json(
        STATE / "status.json",
        report
    )

    atomic_json(
        DIST / "synchronization.json",
        report
    )

    return results


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--once",
        action="store_true"
    )

    args = parser.parse_args()

    STATE.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    with (STATE / "worker.lock").open("a+") as lock:

        try:
            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except BlockingIOError:
            print("[SYNC] Existing worker already active")
            return

        previous = synchronize({}, force=True)

        if args.once:
            return

        while True:

            time.sleep(INTERVAL)

            previous = synchronize(previous)


if __name__ == "__main__":
    main()
