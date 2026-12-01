"""Evidence-bound reference application build adapter."""
from backend.engines.release.runtime import verified_runtime

import gzip
import hashlib
import json
import re
import shutil
import subprocess
import time
import uuid

from pathlib import Path
from tempfile import TemporaryDirectory

from backend.engines.repository.engine import (
    ROOT, get_project, now
)

from backend.engines.devsecops.engine import (
    source_snapshot
)

from backend.engines.governance.engine import (
    verify_release
)

STORAGE = ROOT / "storage/application-releases"


REFERENCE_PROJECT = "98dcc8bfc8c7c70d"


DOCKERFILE_TEMPLATE = '\nFROM __VERIFIED_RUNTIME__\n\nWORKDIR /app\n\nENV PYTHONDONTWRITEBYTECODE=1\nENV PYTHONUNBUFFERED=1\n\nCOPY applications /app/applications\n\nUSER 10001:10001\n\nEXPOSE 8080\n\nCMD ["python", "-m", "applications.reference.server"]\n'.strip() + "\n"


PROBE = r'''
import json
import urllib.request

def read(path):

    with urllib.request.urlopen(
        "http://127.0.0.1:8080" + path,
        timeout=5
    ) as response:

        assert response.status == 200

        return json.loads(response.read(2000000))


health = read("/health")

assert health.get("service") == "chronos-reference"

analytics = read("/api/analytics")

assert isinstance(analytics, dict)

assert analytics.get("transaction_count") == 10000

assert isinstance(analytics.get("total_cents"), int)

assert analytics["total_cents"] > 0

print(json.dumps({
    "health": health,
    "transaction_count": analytics["transaction_count"],
    "total_cents": analytics["total_cents"]
}))
'''


def run(arguments, timeout=120):

    return subprocess.check_output(
        arguments,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=timeout
    ).strip()


def file_hash(path):

    digest = hashlib.sha256()

    with path.open("rb") as handle:

        for block in iter(
            lambda: handle.read(1048576),
            b""
        ):

            digest.update(block)

    return digest.hexdigest()


def image_id(image):

    return run([
        "docker", "image", "inspect",
        image, "--format", "{{.Id}}"
    ])


def save(directory, report):

    target = directory / "application.json"

    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.chmod(0o600)

    temporary.replace(target)


def smoke(image):

    name = "chronos-release-probe-" + uuid.uuid4().hex[:12]

    try:

        run([
            "docker", "run", "-d",
            "--name", name,
            "--pull", "never",
            "--network", "none",
            "--memory", "512m",
            "--memory-swap", "512m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--log-driver", "none",
            "--user", "10001:10001",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m",
            image
        ])

        for attempt in range(1, 16):

            try:

                result = run([
                    "docker", "exec",
                    name,
                    "python", "-c", PROBE
                ], timeout=15)

                return {
                    "status": "passed",
                    "attempts": attempt,
                    "response": json.loads(result)
                }

            except (
                subprocess.CalledProcessError,
                subprocess.TimeoutExpired
            ):

                time.sleep(1)

        raise ValueError("Application health verification failed")

    finally:

        subprocess.run(
            ["docker", "rm", "-f", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30
        )


def export_image(image, artifact):

    with TemporaryDirectory(
        prefix="chronos-image-export-"
    ) as temporary:

        raw = Path(temporary) / "image.tar"

        subprocess.run(
            [
                "docker", "save",
                "-o", str(raw),
                image
            ],
            check=True,
            timeout=180
        )

        if raw.stat().st_size > 512 * 1024 * 1024:

            raise ValueError("Application image exceeds limit")

        with raw.open("rb") as source:

            with artifact.open("wb") as target:

                with gzip.GzipFile(
                    fileobj=target,
                    mode="wb",
                    filename="",
                    mtime=0
                ) as archive:

                    shutil.copyfileobj(
                        source, archive, 1048576
                    )

    artifact.chmod(0o600)


def build(release_id):

    BASE_IMAGE = verified_runtime()
    DOCKERFILE = DOCKERFILE_TEMPLATE.replace(
        "__VERIFIED_RUNTIME__", BASE_IMAGE
    )

    governance = verify_release(release_id)

    if governance["project_id"] != REFERENCE_PROJECT:

        raise ValueError(
            "No approved application adapter for this project"
        )

    manifest = governance["manifest"]

    project = get_project(governance["project_id"])

    root = Path(project["path"]).resolve()

    application_id = uuid.uuid4().hex[:16]

    directory = STORAGE / application_id

    directory.mkdir(
        parents=True, exist_ok=False, mode=0o700
    )

    tag = "chronos-reference-v2:" + application_id

    report = {
        "schema_version": 1,
        "application_id": application_id,
        "release_id": release_id,
        "project_id": governance["project_id"],
        "project": governance["project"],
        "created_at": now(),
        "status": "building",
        "adapter": "chronos-reference-docker-v1",
        "source_sha256": manifest["source_sha256"],
        "governance_sha256": governance[
            "artifact_sha256"
        ],
        "image_tag": tag,
        "human_approval_required": True,
        "deployment_authorized": False,
        "live_deployment_modified": False,
        "limitations": [
            "Reference application adapter only.",
            "Application image is not the entire CHRONOS platform.",
            "Build and isolated runtime smoke validation only.",
            "Performance regression approval remains separate.",
            "Existing live deployment is not modified."
        ]
    }

    save(directory, report)

    try:

        with TemporaryDirectory(
            prefix="chronos-application-build-"
        ) as temporary:

            base = Path(temporary)

            source = base / "source"
            source.mkdir()

            snapshot = source_snapshot(root, source)

            if (
                snapshot["omissions"]
                or snapshot["sha256"]
                    != manifest["source_sha256"]
            ):

                raise ValueError(
                    "Application source fingerprint mismatch"
                )

            context = base / "context"
            context.mkdir()

            applications = context / "applications"
            applications.mkdir()

            reference = source / "applications/reference"

            if not reference.is_dir():

                raise ValueError(
                    "Reference application not found"
                )

            shutil.copytree(
                reference,
                applications / "reference"
            )

            init = source / "applications/__init__.py"

            if init.is_file():

                shutil.copy2(
                    init,
                    applications / "__init__.py"
                )

            (context / "Dockerfile").write_text(
                DOCKERFILE
            )

            report["build_files"] = [
                {
                    "path": str(path.relative_to(context)),
                    "sha256": file_hash(path)
                }
                for path in sorted(context.rglob("*"))
                if path.is_file()
            ]

            base_id = image_id(BASE_IMAGE)

            report["base_image_id"] = base_id

            print(
                "[RELEASE] Building application image",
                flush=True
            )

            log = directory / "build.log"

            with log.open("wb") as handle:

                log.chmod(0o600)

                subprocess.run(
                    [
                        "docker", "build",
                        "--pull=false",
                        "--network", "none",
                        "--no-cache",
                        "--label",
                        "chronos.source=" + snapshot["sha256"],
                        "--label",
                        "chronos.release=" + release_id,
                        "-t", tag,
                        str(context)
                    ],
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=300
                )

            if image_id(BASE_IMAGE) != base_id:

                raise ValueError(
                    "Base image identity changed during build"
                )

            immutable_image = image_id(tag)

            report["image_id"] = immutable_image

            print(
                "[RELEASE] Executing isolated health checks",
                flush=True
            )

            report["runtime_health"] = smoke(
                immutable_image
            )

            print(
                "[RELEASE] Packaging application image",
                flush=True
            )

            artifact = directory / "application.tar.gz"

            if image_id(tag) != immutable_image:

                raise ValueError("Application tag changed")

            export_image(tag, artifact)

            if image_id(tag) != immutable_image:

                raise ValueError("Application tag changed")

            report["artifact"] = artifact.name

            report["artifact_sha256"] = file_hash(
                artifact
            )

            report["artifact_bytes"] = (
                artifact.stat().st_size
            )

            verification = base / "verification"
            verification.mkdir()

            final = source_snapshot(
                root, verification
            )

            report["original_source_verified"] = (
                not final["omissions"]
                and final["sha256"] == snapshot["sha256"]
            )

            if not report["original_source_verified"]:

                raise ValueError(
                    "Original source changed during build"
                )

            verify_release(release_id)

            report["status"] = "candidate-verified"

    except Exception as error:

        report["status"] = "failed"

        report["error"] = (
            type(error).__name__ + ": " + str(error)[:500]
        )

    report["finished_at"] = now()

    save(directory, report)

    return report


def verify(application_id):

    if not re.fullmatch(
        r"[a-f0-9]{16}", application_id
    ):

        raise ValueError("Invalid application identifier")

    directory = STORAGE / application_id

    report = json.loads(
        (directory / "application.json").read_text()
    )

    if report["application_id"] != application_id:

        raise ValueError("Application identity mismatch")

    if report["status"] != "candidate-verified":

        raise ValueError("Application candidate not verified")

    artifact = directory / "application.tar.gz"

    if artifact.stat().st_size != report["artifact_bytes"]:

        raise ValueError("Application artifact size mismatch")

    if file_hash(artifact) != report["artifact_sha256"]:

        raise ValueError("Application artifact integrity failure")

    governance = verify_release(report["release_id"])

    if (
        governance["artifact_sha256"]
        != report["governance_sha256"]
    ):

        raise ValueError("Governance evidence changed")

    if (
        governance["manifest"]["source_sha256"]
        != report["source_sha256"]
    ):

        raise ValueError("Application source identity mismatch")

    if image_id(report["image_tag"]) != report["image_id"]:

        raise ValueError("Application image identity mismatch")

    return report
