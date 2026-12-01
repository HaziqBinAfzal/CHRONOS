"""CHRONOS local service lifecycle manager."""

import argparse
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time

from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "storage/runtime"
LOGS = ROOT / "storage/logs"

RUNTIME.mkdir(parents=True, exist_ok=True)
LOGS.mkdir(parents=True, exist_ok=True)

SERVICES = {
    "backend": {
        "command": [
            sys.executable, "-m", "backend.api.server"
        ],
        "cwd": ROOT,
        "port": 8790,
        "path": "/api/health"
    },
    "gateway": {
        "command": [
            sys.executable, "-m",
            "backend.engines.deployment.gateway"
        ],
        "cwd": ROOT,
        "port": 8780,
        "path": "/__chronos/deployment"
    },
    "frontend": {
        "command": [
            sys.executable, "-m", "backend.api.web"
        ],
        "cwd": ROOT,
        "port": 8791,
        "path": "/"
    }
}


def pidfile(name):
    return RUNTIME / (name + ".json")


def process_identity(pid):

    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        fields = stat.rsplit(")", 1)[1].split()

        if fields[0] == "Z":
            return None

        return fields[19]

    except (OSError, IndexError):
        return None


def managed_pid(name):

    path = pidfile(name)

    if not path.exists():
        return None

    try:
        record = json.loads(path.read_text())
        pid = int(record["pid"])

        identity = process_identity(pid)

        if identity and identity == record["identity"]:
            return pid

    except (ValueError, OSError, KeyError):
        pass

    path.unlink(missing_ok=True)
    return None


def port_in_use(port):

    with socket.socket() as connection:
        connection.settimeout(1)

        return connection.connect_ex(
            ("127.0.0.1", port)
        ) == 0


def healthy(name):

    service = SERVICES[name]

    try:
        with urlopen(
            f"http://127.0.0.1:{service['port']}"
            + service["path"],
            timeout=3
        ) as response:

            if response.status != 200:
                return False

            if name == "backend":
                data = json.loads(response.read())
                return (
                    data.get("service")
                    == "chronos-intelligence"
                    and data.get("status") == "ok"
                )

            if name == "gateway":
                return "active" in json.loads(
                    response.read()
                )

            return "CHRONOS" in response.read().decode()

    except Exception:
        return False


def stop_service(name):

    pid = managed_pid(name)

    if not pid:
        print(f"[STOPPED] {name}")
        return

    identity = process_identity(pid)

    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

    deadline = time.monotonic() + 10

    while time.monotonic() < deadline:

        if process_identity(pid) != identity:
            break

        time.sleep(0.2)

    if process_identity(pid) == identity:
        os.killpg(pid, signal.SIGKILL)

    pidfile(name).unlink(missing_ok=True)

    print(f"[STOPPED] {name}")


def start_service(name):

    service = SERVICES[name]

    if managed_pid(name):

        if healthy(name):
            print(f"[ONLINE] {name} already running")
            return False

        raise RuntimeError(
            f"Managed service {name} is unhealthy. "
            "Use ./chronos restart."
        )

    if port_in_use(service["port"]):
        raise RuntimeError(
            f"Port {service['port']} already occupied. "
            "Stop the manually started service first."
        )

    with (LOGS / f"service-{name}.log").open("ab") as log:

        process = subprocess.Popen(
            service["command"],
            cwd=service["cwd"],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True
        )

    identity = process_identity(process.pid)

    if not identity:
        raise RuntimeError(
            f"{name} exited during startup"
        )

    pidfile(name).write_text(json.dumps({
        "pid": process.pid,
        "identity": identity
    }))

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:

        if process.poll() is not None:
            pidfile(name).unlink(missing_ok=True)
            raise RuntimeError(
                f"{name} failed. Inspect service logs."
            )

        if healthy(name):
            print(
                f"[ONLINE] {name} "
                f"127.0.0.1:{service['port']}"
            )
            return True

        time.sleep(0.5)

    stop_service(name)

    raise RuntimeError(
        f"{name} failed its startup health check"
    )


def status():

    print("\nCHRONOS / SERVICE STATUS")
    print("=" * 55)

    for name, service in SERVICES.items():

        pid = managed_pid(name)

        if pid and healthy(name):
            label = "ONLINE"
        elif pid:
            label = "UNHEALTHY"
        elif port_in_use(service["port"]):
            label = "UNMANAGED"
        else:
            label = "STOPPED"

        print(
            f"{name:12} {label:12} "
            f"PORT {service['port']} "
            f"PID {pid or '-'}"
        )


def start():

    created = []

    try:

        for name in SERVICES:
            if start_service(name):
                created.append(name)

    except Exception:

        for name in reversed(created):
            stop_service(name)

        raise

    status()

    print("\nCHRONOS WORKSPACE")
    print("http://localhost:8791")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "action",
        choices=["start", "stop", "restart", "status"]
    )

    args = parser.parse_args()

    with (RUNTIME / "services.lock").open("a") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        if args.action == "start":
            start()

        elif args.action == "stop":

            for name in reversed(SERVICES):
                stop_service(name)

        elif args.action == "restart":

            for name in reversed(SERVICES):
                stop_service(name)

            start()

        else:
            status()


if __name__ == "__main__":

    try:
        main()

    except Exception as error:
        print("[ERROR]", str(error), file=sys.stderr)
        raise SystemExit(1)
