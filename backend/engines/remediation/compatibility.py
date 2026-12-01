"""Isolated comparative dependency compatibility validation."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import uuid

from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project, now
)

from backend.engines.devsecops.engine import (
    source_snapshot
)

from backend.engines.remediation.patch import (
    patch_dependency, sha256
)

STORAGE = ROOT / "storage/remediation"

IMAGE = "python:3.12-slim"

PIN = re.compile(
    r"^[A-Za-z0-9_.-]+"
    r"(?:\[[A-Za-z0-9_,.-]+\])?"
    r"==[A-Za-z0-9.+!-]+$"
)


def safe_requirements(text):

    requirements = []

    for line in text.splitlines():

        line = line.split("#", 1)[0].strip()

        if not line:
            continue

        if not PIN.fullmatch(line):
            raise ValueError(
                "Only exact package pins are supported"
            )

        requirements.append(line)

    if not requirements:
        raise ValueError("No dependencies")

    if len(requirements) > 200:
        raise ValueError("Too many dependencies")

    return "\n".join(requirements) + "\n"


def image_identity():

    return subprocess.check_output(
        [
            "docker", "image", "inspect",
            IMAGE, "--format", "{{.Id}}"
        ],
        text=True,
        timeout=30
    ).strip()


def container_task(
    image, arguments, mounts,
    network, log, timeout=600
):

    name = (
        "chronos-compat-" + uuid.uuid4().hex[:16]
    )

    command = [
        "docker", "run",
        "--name", name,
        "--pull", "never",
        "--network", network,
        "--memory", "2g",
        "--memory-swap", "2g",
        "--cpus", "2",
        "--pids-limit", "128",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--log-driver", "none",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "--env", "HOME=/tmp",
        "--env", "PIP_NO_CACHE_DIR=1",
        "--env", "PIP_DISABLE_PIP_VERSION_CHECK=1",
        "--env", "PIP_CONFIG_FILE=/dev/null",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777"
    ]

    for local, destination, readonly in mounts:

        value = (
            f"type=bind,src={local},dst={destination}"
        )

        if readonly:
            value += ",readonly"

        command += ["--mount", value]

    command += [
        "--entrypoint", "python",
        image,
        *arguments
    ]

    started = time.monotonic()

    result = {
        "status": "failed",
        "exit_code": None
    }

    try:

        with log.open("wb") as handle:

            log.chmod(0o600)

            completed = subprocess.run(
                command,
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=timeout
            )

        result["exit_code"] = completed.returncode

        result["status"] = (
            "passed"
            if completed.returncode == 0
            else "failed"
        )

    except subprocess.TimeoutExpired:

        result["status"] = "timeout"

    finally:

        subprocess.run(
            ["docker", "rm", "-f", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30
        )

    result["duration_seconds"] = round(
        time.monotonic() - started, 3
    )

    result["log"] = log.name

    return result


SMOKE = r'''
import importlib.metadata
import json
import os
import pathlib
import subprocess
import sys

def run(args, cwd=None):

    return subprocess.run(
        args,
        cwd=cwd,
        check=False
    ).returncode


python = "/tmp/environment/bin/python"

subprocess.run(
    [sys.executable, "-m", "venv",
     "/tmp/environment"],
    check=True
)

subprocess.run(
    [
        python, "-m", "pip", "install",
        "--no-index",
        "--find-links", "/wheels",
        "--only-binary=:all:",
        "-r", "/requirements.txt"
    ],
    check=True
)

subprocess.run(
    [python, "-m", "pip", "check"],
    check=True
)

subprocess.run(
    [
        python, "-c",
        "import pytest; print('PYTEST_VERSION:', pytest.__version__)"
    ],
    check=True
)

subprocess.run(
    [python, "-m", "pip", "freeze"],
    check=True
)

test = pathlib.Path("/tmp/test_compatibility.py")

test.write_text(
    "def test_dependency_runtime():\n"
    "    assert 2 + 3 == 5\n"
)

subprocess.run(
    [
        python, "-m", "pytest",
        "-q", "-p", "no:cacheprovider",
        str(test)
    ],
    cwd="/tmp",
    check=True
)

print("DEPENDENCY_SMOKE_PASSED", flush=True)

backend = pathlib.Path("/workspace/backend")
tests = pathlib.Path("/workspace/tests")

os.environ["PYTHONPATH"] = str(backend)

# Isolated collection configuration.
# No connection to production services.
os.environ.setdefault(
    "REDIS_URL",
    "redis://127.0.0.1:6379/15"
)

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://chronos_test:chronos_test@127.0.0.1:5432/chronos_test"
)

if backend.is_dir() and tests.is_dir():

    code = run(
        [
            python, "-m", "pytest",
            "--collect-only", "-q",
            "-p", "no:cacheprovider",
            str(tests)
        ],
        cwd="/workspace"
    )

    print("PROJECT_COLLECTION_EXIT:", code, flush=True)

else:

    print("PROJECT_COLLECTION_UNAVAILABLE", flush=True)
'''


def save(directory, report):

    target = directory / "compatibility.json"

    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.chmod(0o600)

    temporary.replace(target)


def validate(patch_id):

    if not re.fullmatch(
        r"[a-f0-9]{16}", patch_id
    ):
        raise ValueError("Invalid patch ID")

    directory = STORAGE / patch_id

    patch = json.loads(
        (directory / "report.json").read_text()
    )

    if (
        patch["patch_id"] != patch_id
        or patch["status"] != "security-validated"
    ):
        raise ValueError(
            "Security-validated patch required"
        )

    project = get_project(patch["project_id"])
    root = Path(project["path"]).resolve()

    finding = patch["finding"]

    relative = Path(finding["path"])

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.name != "requirements.txt"
    ):
        raise ValueError("Invalid dependency path")

    report = {
        "schema_version": 1,
        "patch_id": patch_id,
        "project_id": patch["project_id"],
        "project": patch["project"],
        "created_at": now(),
        "status": "running",
        "deployment_authorized": False,
        "human_approval_required": True,
        "full_test_suite_executed": False,
        "security_status": patch["comparison"][
            "candidate_security_status"
        ],
        "environments": {},
        "limitations": [
            "Python 3.12 Linux compatibility environment.",
            "Dependency smoke tests are not full application tests.",
            "Project test collection does not execute the test suite.",
            "Service-dependent integration tests require separate validation.",
            "Transitive dependencies may differ between environments."
        ]
    }

    save(directory, report)

    try:

        image = image_identity()

        report["image_id"] = image

        with tempfile.TemporaryDirectory(
            prefix="chronos-compatibility-"
        ) as temporary:

            base = Path(temporary)
            source = base / "source"
            source.mkdir()

            snapshot = source_snapshot(
                root, source
            )

            if (
                snapshot["omissions"]
                or snapshot["sha256"]
                != patch["original_snapshot"]["sha256"]
            ):
                raise ValueError(
                    "Original source changed; new scan required"
                )

            target = source / relative

            original = target.read_bytes()

            if sha256(original) != patch[
                "file_sha256_before"
            ]:
                raise ValueError("Baseline file mismatch")

            modified = patch_dependency(
                original.decode("utf-8"),
                finding["package"],
                finding["old_version"],
                finding["proposed_version"]
            ).encode("utf-8")

            if sha256(modified) != patch[
                "file_sha256_after"
            ]:
                raise ValueError("Candidate file mismatch")

            for name, content in (
                ("baseline", original),
                ("candidate", modified)
            ):

                print(
                    "[COMPATIBILITY]",
                    name.upper(),
                    flush=True
                )

                workspace = base / name
                workspace.mkdir()

                wheels = workspace / "wheels"
                wheels.mkdir()

                requirements = workspace / "requirements.txt"

                requirements.write_text(
                    safe_requirements(
                        content.decode("utf-8")
                    )
                )

                target.write_bytes(content)

                download = container_task(
                    image,
                    [
                        "-m", "pip",
                        "download",
                        "--index-url",
                        "https://pypi.org/simple",
                        "--only-binary=:all:",
                        "--dest", "/wheels",
                        "-r", "/requirements.txt"
                    ],
                    [
                        (requirements, "/requirements.txt", True),
                        (wheels, "/wheels", False)
                    ],
                    "bridge",
                    directory / f"{name}-download.log"
                )

                result = {
                    "download": download,
                    "wheel_manifest": []
                }

                report["environments"][name] = result

                if download["status"] != "passed":

                    save(directory, report)
                    continue

                for wheel in sorted(
                    wheels.glob("*.whl")
                ):

                    digest = hashlib.sha256()

                    with wheel.open("rb") as handle:

                        for block in iter(
                            lambda: handle.read(1048576),
                            b""
                        ):
                            digest.update(block)

                    result["wheel_manifest"].append({
                        "file": wheel.name,
                        "sha256": digest.hexdigest()
                    })

                print(
                    "[COMPATIBILITY] Offline validation",
                    flush=True
                )

                runtime = container_task(
                    image,
                    ["-c", SMOKE],
                    [
                        (requirements, "/requirements.txt", True),
                        (wheels, "/wheels", True),
                        (source, "/workspace", True)
                    ],
                    "none",
                    directory / f"{name}-runtime.log"
                )

                result["runtime"] = runtime

                log = (
                    directory / f"{name}-runtime.log"
                )

                output = log.read_text(
                    errors="replace"
                )

                version = re.search(
                    r"^PYTEST_VERSION:\s*(\S+)",
                    output,
                    re.MULTILINE
                )

                collection = re.search(
                    r"^PROJECT_COLLECTION_EXIT:\s*(\d+)",
                    output,
                    re.MULTILINE
                )

                result["pytest_version"] = (
                    version.group(1)
                    if version else None
                )

                result["smoke_passed"] = (
                    runtime["status"] == "passed"
                    and "DEPENDENCY_SMOKE_PASSED" in output
                )

                result["collection_exit_code"] = (
                    int(collection.group(1))
                    if collection else None
                )

                save(directory, report)

            verification = base / "verification"
            verification.mkdir()

            final = source_snapshot(
                root, verification
            )

            report["original_source_verified"] = (
                not final["omissions"]
                and final["sha256"] == snapshot["sha256"]
            )

            baseline = report["environments"].get(
                "baseline", {}
            )

            candidate = report["environments"].get(
                "candidate", {}
            )

            smoke_passed = (
                baseline.get("smoke_passed")
                and candidate.get("smoke_passed")
                and baseline.get("pytest_version")
                    == finding["old_version"]
                and candidate.get("pytest_version")
                    == finding["proposed_version"]
                and report["original_source_verified"]
            )

            collection_passed = (
                baseline.get("collection_exit_code") == 0
                and candidate.get("collection_exit_code") == 0
            )

            report["status"] = (
                "smoke-and-collection-passed"
                if smoke_passed and collection_passed
                else "smoke-passed-integration-pending"
                if smoke_passed
                else "validation-failed"
            )

    except Exception as error:

        report["status"] = "validation-failed"

        report["error"] = str(error)

    report["finished_at"] = now()

    save(directory, report)

    return report
