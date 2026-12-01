"""Manage local telemetry and synchronization workers."""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import fcntl

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STATE = ROOT / "storage/workspace-workers"

WORKERS = {
    "synchronization": "scripts.synchronize_v3",
    "telemetry": "scripts.telemetry_v3"
}


def identity(pid):

    try:

        stat = (
            Path("/proc") / str(pid) / "stat"
        ).read_text()

        fields = stat.rsplit(")", 1)[1].split()

        if fields[0] == "Z":
            return None

        return fields[19]

    except (OSError, IndexError):
        return None


def existing(name):

    path = STATE / (name + ".json")

    if not path.is_file():
        return None

    try:

        record = json.loads(path.read_text())

        pid = record["pid"]

        if type(pid) is not int or pid <= 1:
            return None

        if identity(pid) != record["identity"]:
            return None

        args = (
            Path("/proc") / str(pid) / "cmdline"
        ).read_bytes().split(b"\0")

        if WORKERS[name].encode() not in args:
            return None

        cwd = (
            Path("/proc") / str(pid) / "cwd"
        ).resolve(strict=True)

        if cwd != ROOT:
            return None

        return pid

    except (
        OSError, KeyError, ValueError, TypeError
    ):
        return None


def start(name):

    pid = existing(name)

    if pid:

        print("[ONLINE]", name, pid)

        return

    log = STATE / (name + ".log")

    with log.open("ab") as stream:

        process = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-m",
                WORKERS[name]
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True
        )

    marker = identity(process.pid)

    if marker is None:
        raise RuntimeError(name + " failed to start")

    record = STATE / (name + ".json")

    record.write_text(json.dumps({
        "pid": process.pid,
        "identity": marker
    }))

    record.chmod(0o600)

    time.sleep(0.5)

    if process.poll() is not None:

        raise RuntimeError(
            name + " exited. Review " + str(log)
        )

    print("[STARTED]", name, process.pid)


def stop(name):

    pid = existing(name)

    if pid:

        os.kill(pid, signal.SIGTERM)

        for _ in range(50):

            if existing(name) is None:
                break

            time.sleep(0.1)

        else:

            raise RuntimeError(
                name + " did not stop cleanly"
            )

    (STATE / (name + ".json")).unlink(
        missing_ok=True
    )

    print("[STOPPED]", name)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "action",
        choices=["start", "stop", "status"]
    )

    args = parser.parse_args()

    STATE.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    with (STATE / "manager.lock").open("a+") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        for name in WORKERS:

            if args.action == "start":
                start(name)

            elif args.action == "stop":
                stop(name)

            else:

                pid = existing(name)

                print(
                    name,
                    "ONLINE" if pid else "OFFLINE",
                    pid or ""
                )


if __name__ == "__main__":
    main()
