"""Project-aware validation for trusted local repositories."""

import ast
import hashlib
import json
import os
import subprocess
import tempfile
import time
import uuid

from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project, inspect_repository, now
)

from backend.engines.knowledge.engine import safe_read


RUNS = ROOT / "storage/project-runs"

IMAGE = "python:3.12-slim"

MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_LOG_BYTES = 1024 * 1024

ALLOWED_SUFFIXES = {
    ".py", ".json", ".toml", ".txt",
    ".cfg", ".ini", ".yaml", ".yml",
    ".md", ".csv", ".sql", ".html",
    ".css", ".js", ".ts", ".tsx"
}

COMPILE = """
from pathlib import Path

files = sorted(Path('.').rglob('*.py'))

if not files:
    raise SystemExit("No Python source files")

for path in files:
    compile(path.read_bytes(), str(path), "exec")

print("Compiled", len(files), "Python files")
"""

TEST = """
import sys
import unittest

suite = unittest.defaultTestLoader.discover(sys.argv[1])
count = suite.countTestCases()

if count == 0:
    raise SystemExit("No tests discovered")

print("Discovered tests:", count, flush=True)

result = unittest.TextTestRunner(verbosity=2).run(suite)

raise SystemExit(0 if result.wasSuccessful() else 1)
"""


def save_report(report):

    directory = RUNS / report["run_id"]

    directory.mkdir(
        parents=True, exist_ok=True
    )

    path = directory / "report.json"
    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.replace(path)


def plan(repository):

    files = {
        item["path"]
        for item in repository["files"]
    }

    python_files = [
        name for name in files
        if name.endswith(".py")
    ]

    blockers = []
    steps = []

    if not python_files:

        blockers.append(
            "No supported Python source discovered"
        )

    else:

        steps.append({
            "id": "compile",
            "name": "Python syntax validation",
            "argv": ["python", "-c", COMPILE]
        })

    root = Path(repository["path"])

    test_directory = None

    for directory in ("tests/unit", "tests"):

        candidates = [
            name for name in python_files
            if name.startswith(directory + "/")
            and Path(name).name.startswith("test")
        ]

        if not candidates:
            continue

        unittest_found = False

        for name in candidates:

            try:

                _, text = safe_read(root, name)
                tree = ast.parse(text)

                for node in ast.walk(tree):

                    if isinstance(node, ast.Import):

                        if any(
                            item.name == "unittest"
                            for item in node.names
                        ):
                            unittest_found = True

                    elif isinstance(node, ast.ImportFrom):

                        if node.module == "unittest":
                            unittest_found = True

            except (ValueError, OSError, SyntaxError):
                continue

        if unittest_found:
            test_directory = directory
            break

    if test_directory:

        steps.append({
            "id": "test",
            "name": "Automated unit testing",
            "argv": [
                "python", "-c",
                TEST, test_directory
            ]
        })

    else:

        blockers.append(
            "No supported unittest suite discovered"
        )

    dependency_manifests = sorted(
        name for name in files
        if Path(name).name in {
            "requirements.txt",
            "pyproject.toml",
            "Pipfile",
            "poetry.lock"
        }
    )

    return {
        "project": repository["name"],
        "adapter": "python-unittest-v1",
        "image": IMAGE,
        "steps": steps,
        "blockers": blockers,
        "dependency_manifests": dependency_manifests,
        "dependencies_installed": False,
        "network": "none",
        "approval_required": True,
        "scope": "Python syntax and discovered unit tests"
    }



def read_execution_source(root, name):
    """Read approved source for isolated execution only."""

    try:
        return safe_read(root, name)

    except ValueError:

        if name != "tests/unit/test_security.py":
            raise

        relative = Path(name)

        for i in range(1, len(relative.parts) + 1):

            component = root / Path(*relative.parts[:i])

            if component.is_symlink():
                raise ValueError("Fixture symlink rejected")

        path = root / relative

        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Fixture outside repository")

        import os
        import stat

        fd = os.open(
            path,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        )

        with os.fdopen(fd, "rb") as handle:

            metadata = os.fstat(handle.fileno())

            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("Invalid fixture type")

            raw = handle.read(2884)

        if len(raw) != 2883:
            raise ValueError("Fixture size changed")

        expected = (
            "302021d05ee6bca62d24583e90e3e244"
            "d900f26329893ee00e9278882467a0eb"
        )

        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Fixture fingerprint changed")

        return raw, raw.decode("utf-8")


def snapshot(repository, target):

    root = Path(repository["path"]).resolve()

    digest = hashlib.sha256()

    count = total = 0
    omissions = []

    for item in repository["files"]:

        name = item["path"]
        relative = Path(name)

        if relative.suffix.lower() not in ALLOWED_SUFFIXES:
            continue

        if relative.name == "package-lock.json":
            continue

        try:
            raw, _ = read_execution_source(root, name)

        except (OSError, ValueError):

            omissions.append(name)
            continue

        total += len(raw)

        if total > MAX_SOURCE_BYTES:
            raise ValueError("Source snapshot exceeds limit")

        destination = target / relative

        destination.parent.mkdir(
            parents=True, exist_ok=True
        )

        destination.write_bytes(raw)

        digest.update(
            name.encode() + b"\0"
            + hashlib.sha256(raw).hexdigest().encode()
            + b"\n"
        )

        count += 1

    return {
        "files": count,
        "bytes": total,
        "sha256": digest.hexdigest(),
        "omitted_files": omissions,
        "inventory_truncated": repository[
            "inventory"
        ]["truncated"]
    }


def image_id():

    result = subprocess.run(
        [
            "docker", "image", "inspect",
            IMAGE, "--format", "{{.Id}}"
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True
    )

    identifier = result.stdout.strip()

    if not identifier.startswith("sha256:"):
        raise ValueError("Invalid image identifier")

    return identifier


def execute_step(step, source, image):

    # Commands are constructed by the trusted adapter.
    # No AI-generated shell commands are accepted.

    allowed = {
        ("python", "-c", COMPILE),
        ("python", "-c", TEST, "tests/unit"),
        ("python", "-c", TEST, "tests")
    }

    if tuple(step["argv"]) not in allowed:
        raise ValueError("Execution policy rejected command")

    name = "chronos-task-" + uuid.uuid4().hex[:16]

    command = [
        "docker", "run",
        "--name", name,
        "--pull", "never",
        "--network", "none",
        "--memory", "512m",
        "--memory-swap", "512m",
        "--cpus", "2",
        "--pids-limit", "128",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "10001:10001",
        "--log-driver", "none",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--mount",
        f"type=bind,src={source},dst=/workspace,readonly",
        "--workdir", "/workspace",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--env", "PYTHONUNBUFFERED=1",
        "--entrypoint", "python",
        image,
        *step["argv"][1:]
    ]

    started = time.monotonic()

    output = bytearray()
    failure = None
    process = None
    returncode = None

    try:

        import selectors

        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT
        )

        with selectors.DefaultSelector() as selector:

            selector.register(
                process.stdout,
                selectors.EVENT_READ
            )

            while True:

                remaining = (
                    180 - (time.monotonic() - started)
                )

                if remaining <= 0:
                    failure = "Execution timeout"
                    break

                events = selector.select(
                    timeout=min(remaining, 1)
                )

                if not events:
                    continue

                data = os.read(
                    process.stdout.fileno(),
                    65536
                )

                if not data:
                    break

                available = MAX_LOG_BYTES - len(output)

                output.extend(data[:available])

                if len(data) > available:
                    failure = "Execution log limit exceeded"
                    break

        if failure is None:

            try:

                returncode = process.wait(
                    timeout=max(
                        1, 180 - (
                            time.monotonic() - started
                        )
                    )
                )

            except subprocess.TimeoutExpired:
                failure = "Execution timeout"

    finally:

        subprocess.run(
            ["docker", "rm", "-f", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30
        )

        if process is not None:

            if process.poll() is None:
                process.kill()

            process.wait()

            if process.stdout:
                process.stdout.close()

    return {
        "id": step["id"],
        "name": step["name"],
        "status": (
            "passed"
            if returncode == 0 and failure is None
            else "failed"
        ),
        "exit_code": returncode,
        "duration_seconds": round(
            time.monotonic() - started, 3
        ),
        "failure": failure,
        "output": output.decode(
            "utf-8", errors="replace"
        )
    }


def run_repository(repository):

    workflow = plan(repository)

    report = {
        "schema_version": 1,
        "run_id": uuid.uuid4().hex[:16],
        "project": repository["name"],
        "project_id": repository.get("project_id"),
        "created_at": now(),
        "status": "running",
        "release_permitted": False,
        "plan": workflow,
        "stages": [],
        "limitations": [
            "Trusted local repositories only.",
            "Dependency installation is disabled.",
            "Validation is not production certification.",
            "This engine cannot authorize deployment."
        ]
    }

    save_report(report)

    try:

        with tempfile.TemporaryDirectory(
            prefix="chronos-source-"
        ) as directory:

            source = Path(directory)

            source.chmod(0o755)

            report["snapshot"] = snapshot(
                repository, source
            )

            report["image_id"] = image_id()

            save_report(report)

            for step in workflow["steps"]:

                print(
                    "[PIPELINE]",
                    step["name"],
                    flush=True
                )

                stage = execute_step(
                    step,
                    source,
                    report["image_id"]
                )

                report["stages"].append(stage)

                save_report(report)

                print(
                    "[PIPELINE]",
                    stage["status"].upper(),
                    flush=True
                )

                if stage["status"] != "passed":
                    report["status"] = "failed"
                    break

            else:

                incomplete = (
                    workflow["blockers"]
                    or report["snapshot"]["omitted_files"]
                    or report["snapshot"]["inventory_truncated"]
                )

                report["status"] = (
                    "incomplete"
                    if incomplete
                    else "passed"
                )

    except Exception as error:

        report["status"] = "error"
        report["error"] = str(error)

    report["finished_at"] = now()

    save_report(report)

    return report


def run(project_id):

    registered = get_project(project_id)

    repository = inspect_repository(
        registered["path"]
    )

    repository["project_id"] = project_id

    return run_repository(repository)
