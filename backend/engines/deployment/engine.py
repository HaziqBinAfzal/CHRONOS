"""CHRONOS local blue-green release management."""

import fcntl
import json
import re
import subprocess
import time

from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

from backend.engines.release.integrity import verify_release


ROOT = Path(__file__).resolve().parents[3]

STORAGE = ROOT / "storage/deployments"
STATE = STORAGE / "state.json"

PORTS = {
    "blue": 8781,
    "green": 8782
}


def now():
    return datetime.now(timezone.utc).isoformat()


def docker(*args):

    result = subprocess.run(
        ["docker", *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=300
    )

    return result.stdout.strip()


def write_json(path, data):

    path.parent.mkdir(
        parents=True, exist_ok=True
    )

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data, indent=2) + "\n"
    )

    temporary.replace(path)


def state():

    if not STATE.exists():
        return {
            "active": None,
            "previous": None,
            "updated_at": None
        }

    return json.loads(STATE.read_text())


def health(port, timeout=20):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        try:

            with urlopen(
                f"http://127.0.0.1:{port}/health",
                timeout=2
            ) as response:

                result = json.loads(response.read())

                if (
                    response.status == 200
                    and result.get("status") == "ok"
                    and result.get("service")
                    == "chronos-reference"
                ):
                    return True

        except Exception:
            pass

        time.sleep(0.5)

    return False


def remove_owned_container(name):

    result = subprocess.run(
        [
            "docker", "container", "inspect",
            name, "--format",
            '{{index .Config.Labels "chronos.managed"}}'
        ],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:

        if "No such" in result.stderr:
            return

        raise RuntimeError(result.stderr)

    if result.stdout.strip() != "true":
        raise RuntimeError(
            "Refusing to remove an unmanaged container"
        )

    docker("rm", "-f", name)


def load_verified_image(run_id):

    if not re.fullmatch(
        r"[a-f0-9]{16}", run_id
    ):
        raise ValueError("Invalid release identifier")

    directory = ROOT / "storage/pipelines" / run_id

    evidence = verify_release(directory)

    if evidence["run_id"] != run_id:
        raise ValueError("Release identity mismatch")

    report = json.loads(
        (directory / "pipeline.json").read_text()
    )

    docker(
        "load", "-i", evidence["artifact"]
    )

    image = report["artifact"]["image"]

    image_id = docker(
        "image", "inspect", image,
        "--format", "{{.Id}}"
    )

    if image_id != evidence["image_id"]:
        raise RuntimeError(
            "Loaded image identity mismatch"
        )

    return image_id, evidence


def deploy(run_id, fail_health=False):

    STORAGE.mkdir(
        parents=True, exist_ok=True
    )

    with (STORAGE / "deployment.lock").open("a") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        current = state()

        previous = current["active"]

        slot = (
            "green"
            if previous and previous["slot"] == "blue"
            else "blue"
        )

        name = "chronos-live-" + slot

        deployment_id = uuid4().hex[:16]

        event = {
            "deployment_id": deployment_id,
            "run_id": run_id,
            "slot": slot,
            "started_at": now(),
            "status": "running",
            "previous_release": (
                previous["run_id"]
                if previous else None
            ),
            "test_scenario": fail_health,
            "steps": []
        }

        event_path = STORAGE / (
            deployment_id + ".json"
        )

        write_json(event_path, event)

        started = False

        try:

            image_id, evidence = (
                load_verified_image(run_id)
            )

            event["steps"].append({
                "name": "artifact-verification",
                "status": "passed",
                "sha256": evidence["sha256"]
            })

            # Ensure the inactive slot is not advertised
            # as an available rollback target while replaced.
            if (
                current["previous"]
                and current["previous"]["slot"] == slot
            ):
                current["previous"] = None
                write_json(STATE, current)

            remove_owned_container(name)

            command = [
                "run", "-d",
                "--name", name,
                "--label", "chronos.managed=true",
                "--label", f"chronos.release={run_id}",
                "--memory", "256m",
                "--cpus", "1",
                "--pids-limit", "64",
                "--read-only",
                "--cap-drop", "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--restart", "unless-stopped",
                "-p",
                f"127.0.0.1:{PORTS[slot]}:8080",
                image_id
            ]

            if fail_health:

                # Controlled acceptance scenario only.
                # The container deliberately serves no HTTP.
                command.extend([
                    "python", "-c",
                    "import time; time.sleep(300)"
                ])

            container_id = docker(*command)
            started = True

            event["steps"].append({
                "name": "candidate-start",
                "status": "passed",
                "container_id": container_id
            })

            if not health(
                PORTS[slot],
                timeout=5 if fail_health else 20
            ):
                raise RuntimeError(
                    "Candidate failed health validation"
                )

            event["steps"].append({
                "name": "health-validation",
                "status": "passed"
            })

            active = {
                "slot": slot,
                "run_id": run_id,
                "container": name,
                "container_id": container_id,
                "port": PORTS[slot],
                "image_id": image_id,
                "activated_at": now()
            }

            write_json(STATE, {
                "active": active,
                "previous": previous,
                "updated_at": now()
            })

            event["steps"].append({
                "name": "traffic-activation",
                "status": "passed"
            })

            event["status"] = "deployed"
            event["active_release"] = run_id

        except Exception as error:

            if started:
                remove_owned_container(name)

            event["status"] = "blocked"
            event["error"] = str(error)

            preserved = state()["active"]

            event["active_release"] = (
                preserved["run_id"]
                if preserved else None
            )

            event["previous_service_healthy"] = (
                health(preserved["port"], timeout=3)
                if preserved else None
            )

        finally:

            event["finished_at"] = now()

            write_json(event_path, event)

        return event


def rollback():

    STORAGE.mkdir(
        parents=True, exist_ok=True
    )

    with (STORAGE / "deployment.lock").open("a") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        current = state()

        previous = current["previous"]

        if not previous:
            raise RuntimeError(
                "No previous release available"
            )

        if not health(previous["port"]):
            raise RuntimeError(
                "Previous release is not healthy"
            )

        actual_id = docker(
            "container", "inspect",
            previous["container"],
            "--format", "{{.Id}}"
        )

        if actual_id != previous["container_id"]:
            raise RuntimeError(
                "Previous container identity mismatch"
            )

        updated = {
            "active": previous,
            "previous": current["active"],
            "updated_at": now()
        }

        write_json(STATE, updated)

        event = {
            "deployment_id": uuid4().hex[:16],
            "status": "rolled-back",
            "run_id": previous["run_id"],
            "previous_release": current["active"]["run_id"],
            "finished_at": now()
        }

        write_json(
            STORAGE / (
                event["deployment_id"] + ".json"
            ),
            event
        )

        return event
