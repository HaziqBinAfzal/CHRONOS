"""Read-only release and artifact evidence exporter."""

import hashlib
import json
import os
import re
import tempfile

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import ROOT
from backend.engines.release.performance import performance_decision

STORAGE = ROOT / "storage"
TARGET = ROOT / "frontend/dist/chronos-v3/releases"

PROJECTS = (
    "98dcc8bfc8c7c70d",
    "ffe1918aba652502"
)


def read(path):

    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Symlink rejected")

    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Evidence exceeds limit")

    data = json.loads(path.read_text())

    if not isinstance(data, dict):
        raise ValueError("Invalid evidence")

    return data


def fields(data, names):

    return {
        name: data.get(name)
        for name in names
    }


def artifact(directory, filename, report):

    path = directory / filename

    result = {
        "filename": filename,
        "expected_sha256": report.get("artifact_sha256"),
        "expected_bytes": report.get("artifact_bytes"),
        "actual_sha256": None,
        "actual_bytes": None,
        "status": "unavailable",
        "verified": False
    }

    try:

        if path.is_symlink() or not path.is_file():
            return result

        size = path.stat().st_size

        if size > 1024 * 1024 * 1024:
            result["status"] = "size-limit-exceeded"
            return result

        digest = hashlib.sha256()

        with path.open("rb") as source:

            while chunk := source.read(1024 * 1024):
                digest.update(chunk)

        result["actual_sha256"] = digest.hexdigest()
        result["actual_bytes"] = size

        result["verified"] = (
            result["actual_sha256"]
            == result["expected_sha256"]
            and size == result["expected_bytes"]
        )

        result["status"] = (
            "fingerprint-matched"
            if result["verified"]
            else "integrity-mismatch"
        )

    except OSError:
        pass

    return result


def approval(directory, report):

    try:

        data = read(directory / "approval.json")

        identifier = (
            "application_id"
            if "application_id" in report
            else "release_id"
        )

        evidence = data.get("evidence") or {}

        identity = data.get(
            identifier, evidence.get(identifier)
        )

        if identity != report[identifier]:
            return None

        if data.get("deployment_authorized") is not False:
            return None

        return {
            "record_present": True,
            "scope": data.get("scope"),
            "status": data.get("status"),
            "created_at": data.get("created_at"),
            "approved_at": data.get("approved_at"),
            "evidence_sha256": data.get("evidence_sha256"),
            "artifact_sha256": data.get("artifact_sha256"),
            "cryptographic_identity_verified": False,
            "deployment_authorized": False
        }

    except (OSError, ValueError, TypeError, KeyError):

        return None


def assurance(directory, application):

    try:

        data = read(directory / "assurance.json")

        for key in (
            "application_id",
            "release_id",
            "artifact_sha256",
            "image_id"
        ):

            if data.get(key) != application.get(key):
                return None

        if data.get("deployment_authorized") is not False:
            return None

        return {
            "status": data.get("status"),
            "created_at": data.get("created_at"),
            "finished_at": data.get("finished_at"),
            "finding_count": len(data.get("findings") or []),
            "blocking_reasons": data.get("blocking_reasons") or [],
            "performance_validation": performance_decision(
                directory, application
            )["status"],
            "database_age_hours": data.get("database_age_hours"),
            "live_deployment_modified": data.get(
                "live_deployment_modified"
            ),
            "deployment_authorized": False,
            "limitations": data.get("limitations") or []
        }

    except (OSError, ValueError, TypeError, KeyError):

        return None


def collect(project, folder, filename, identifier):

    results = []

    for path in (STORAGE / folder).glob("*/" + filename):

        if not re.fullmatch(
            r"[a-f0-9]{16}", path.parent.name
        ):
            continue

        try:

            report = read(path)

            if (
                report.get("project_id") != project
                or report.get(identifier) != path.parent.name
                or report.get("deployment_authorized") is not False
            ):
                continue

            results.append((path.parent, report))

        except (OSError, ValueError, TypeError):
            continue

    results.sort(
        key=lambda item: item[1].get("created_at") or "",
        reverse=True
    )

    return results[:30]


def publish(path, data):

    path.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary = tempfile.mkstemp(
        prefix=".release-",
        dir=path.parent
    )

    try:

        with os.fdopen(fd, "w") as output:
            json.dump(data, output, allow_nan=False)

        os.replace(temporary, path)

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def export(project):

    releases = []

    for directory, report in collect(
        project, "governance",
        "release.json", "release_id"
    ):

        record = fields(report, (
            "release_id", "workflow_id",
            "project_id", "status", "created_at",
            "approval_recorded"
        ))

        record["manifest"] = fields(
            report.get("manifest") or {},
            (
                "source_sha256",
                "execution_sha256",
                "security_scan_id",
                "validation_run_id",
                "workflow_report_sha256",
                "security_report_sha256",
                "validation_report_sha256",
                "sbom_sha256",
                "policy_sha256"
            )
        )

        record["artifact"] = artifact(
            directory, "release-evidence.zip", report
        )

        record["approval"] = approval(directory, report)
        record["deployment_authorized"] = False

        releases.append(record)

    applications = []

    release_ids = {
        item["release_id"] for item in releases
    }

    for directory, report in collect(
        project, "application-releases",
        "application.json", "application_id"
    ):

        record = fields(report, (
            "application_id", "release_id",
            "project_id", "status", "created_at",
            "source_sha256", "image_id",
            "governance_sha256"
        ))

        record["governance_record_available"] = (
            report.get("release_id") in release_ids
        )

        record["artifact"] = artifact(
            directory, "application.tar.gz", report
        )

        record["runtime_health"] = fields(
            report.get("runtime_health") or {},
            ("status", "duration_seconds")
        )

        record["approval"] = approval(directory, report)

        record["assurance"] = assurance(directory, report)

        record["performance"] = performance_decision(
            directory, report
        )

        if not record["artifact"]["verified"]:

            record["performance"] = {
                "status": "unverified",
                "reason": "Artifact integrity not verified",
                "evidence_verified": False,
                "deployment_authorized": False
            }

            if record["assurance"]:
                record["assurance"]["performance_validation"] = (
                    "unverified"
                )

        record["qualification_status"] = (
            "review-required"
            if (
                record["artifact"]["verified"]
                and record["assurance"]
                and record["assurance"]["status"]
                    == "artifact-assurance-passed"
                and record["performance"]["status"] == "passed"
            )
            else "blocked"
        )

        record["deployment_authorized"] = False

        applications.append(record)

    result = {
        "schema_version": 1,
        "project_id": project,
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "read_only": True,
        "deployment_authorized": False,
        "releases": releases,
        "applications": applications
    }

    publish(TARGET / (project + ".json"), result)

    print(
        "[PASS]", project,
        "| Governance records:", len(releases),
        "| Applications:", len(applications)
    )

    for record in releases + applications:

        print(
            record.get("application_id")
            or record.get("release_id"),
            "|", record["status"],
            "| Artifact:", record["artifact"]["status"],
            "| Assurance:",
            (record.get("assurance") or {}).get(
                "status", "Unavailable"
            )
        )

    return result


if __name__ == "__main__":

    for project in PROJECTS:
        export(project)
