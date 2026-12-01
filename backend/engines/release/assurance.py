"""Independent application artifact assurance."""

import gzip
import hashlib
import json
import os
import subprocess
import tempfile
import uuid

from pathlib import Path

from backend.engines.repository.engine import now

from backend.engines.release.adapter import (
    STORAGE, verify, smoke, image_id, file_hash
)

from backend.engines.devsecops.engine import (
    CACHE, load_config, database_age
)


def save(directory, report):

    target = directory / "assurance.json"

    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.chmod(0o600)
    temporary.replace(target)


def assess(application_id):

    application = verify(application_id)

    directory = STORAGE / application_id

    artifact = directory / "application.tar.gz"

    report = {
        "schema_version": 1,
        "application_id": application_id,
        "release_id": application["release_id"],
        "artifact_sha256": application["artifact_sha256"],
        "image_id": application["image_id"],
        "created_at": now(),
        "status": "running",
        "checks": {},
        "findings": [],
        "blocking_reasons": [],
        "deployment_authorized": False,
        "live_deployment_modified": False,
        "performance_validation": "pending",
        "limitations": [
            "Reference application adapter only.",
            "Image scanning is not proof of zero vulnerabilities.",
            "Existing live deployment remains untouched.",
            "Performance approval is independently required."
        ]
    }

    save(directory, report)

    try:

        policy = load_config("policy.json")

        age = database_age()

        report["database_age_hours"] = age

        if not -1 <= age <= policy[
            "maximum_database_age_hours"
        ]:
            raise ValueError("Vulnerability database stale")

        configuration = load_config("engines.json")

        scanner = configuration["engines"]["trivy"]["image_id"]

        with tempfile.TemporaryDirectory(
            prefix="chronos-assurance-"
        ) as temporary:

            base = Path(temporary)

            archive = base / "application.tar"

            print(
                "[ASSURANCE] Verifying compressed artifact",
                flush=True
            )

            total = 0

            with gzip.open(artifact, "rb") as source:

                with archive.open("wb") as target:

                    for block in iter(
                        lambda: source.read(1048576),
                        b""
                    ):

                        total += len(block)

                        if total > 512 * 1024 * 1024:
                            raise ValueError(
                                "Expanded image exceeds limit"
                            )

                        target.write(block)

            if file_hash(artifact) != application["artifact_sha256"]:

                raise ValueError("Application artifact changed")

            report["checks"]["archive"] = {
                "status": "passed",
                "expanded_bytes": total,
                "sha256": file_hash(archive)
            }

            print(
                "[ASSURANCE] Reloading Docker artifact",
                flush=True
            )

            subprocess.run(
                [
                    "docker", "load",
                    "-i", str(archive)
                ],
                check=True,
                timeout=180
            )

            reloaded = image_id(
                application["image_tag"]
            )

            if reloaded != application["image_id"]:

                raise ValueError(
                    "Reloaded image identity mismatch"
                )

            report["checks"]["reload"] = {
                "status": "passed",
                "image_id": reloaded
            }

            print(
                "[ASSURANCE] Scanning application image",
                flush=True
            )

            output = base / "output"

            output.mkdir()

            name = (
                "chronos-image-scan-"
                + uuid.uuid4().hex[:12]
            )

            command = [
                "docker", "run",
                "--name", name,
                "--pull", "never",
                "--network", "none",
                "--memory", "3g",
                "--memory-swap", "3g",
                "--cpus", "4",
                "--pids-limit", "256",
                "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges",
                "--read-only",
                "--log-driver", "none",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "--env", "HOME=/tmp",
                "--tmpfs",
                "/tmp:rw,nosuid,nodev,size=512m,mode=1777",
                "--mount",
                f"type=bind,src={archive},dst=/image.tar,readonly",
                "--mount",
                f"type=bind,src={CACHE},dst=/cache",
                "--mount",
                f"type=bind,src={output},dst=/output",
                scanner,
                "image",
                "--input", "/image.tar",
                "--cache-dir", "/cache",
                "--scanners", "vuln",
                "--skip-db-update",
                "--skip-java-db-update",
                "--offline-scan",
                "--no-progress",
                "--format", "json",
                "--output", "/output/image.json"
            ]

            try:

                subprocess.run(
                    command,
                    check=True,
                    timeout=600
                )

            finally:

                subprocess.run(
                    ["docker", "rm", "-f", name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30
                )

            result_path = output / "image.json"

            if result_path.stat().st_size > 32 * 1024 * 1024:

                raise ValueError("Scanner output exceeds limit")

            data = json.loads(
                result_path.read_text()
            )

            results = data.get("Results")

            if not data.get("SchemaVersion") or not results:

                raise ValueError(
                    "Image scanner returned incomplete evidence"
                )

            for result in results:

                for vulnerability in (
                    result.get("Vulnerabilities") or []
                ):

                    report["findings"].append({
                        "target": result.get("Target"),
                        "id": vulnerability.get("VulnerabilityID"),
                        "package": vulnerability.get("PkgName"),
                        "installed_version": vulnerability.get("InstalledVersion"),
                        "fixed_version": vulnerability.get("FixedVersion"),
                        "severity": vulnerability.get(
                            "Severity", "UNKNOWN"
                        ).lower()
                    })

            severity_counts = {}

            for finding in report["findings"]:

                severity = finding["severity"]

                severity_counts[severity] = (
                    severity_counts.get(severity, 0) + 1
                )

                if severity in (
                    "critical", "high", "medium", "unknown"
                ):

                    report["blocking_reasons"].append(
                        f'{finding["id"]}: {severity}'
                    )

            report["checks"]["image_security"] = {
                "status": (
                    "blocked"
                    if report["blocking_reasons"]
                    else "passed"
                ),
                "scanner_image_id": scanner,
                "findings": len(report["findings"]),
                "severity_counts": severity_counts
            }

            print(
                "[ASSURANCE] Verifying reloaded runtime",
                flush=True
            )

            report["checks"]["runtime"] = smoke(
                reloaded
            )

            verified = verify(application_id)

            if verified["artifact_sha256"] != report["artifact_sha256"]:

                raise ValueError("Final artifact mismatch")

            report["status"] = (
                "security-blocked"
                if report["blocking_reasons"]
                else "artifact-assurance-passed"
            )

    except Exception as error:

        report["status"] = "failed"

        report["error"] = (
            type(error).__name__
            + ": "
            + str(error)[:500]
        )

    report["finished_at"] = now()

    save(directory, report)

    return report
