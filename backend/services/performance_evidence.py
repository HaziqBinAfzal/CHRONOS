"""Resolve artifact-bound performance evidence by project."""

import hashlib
import json
import re

from pathlib import Path

from backend.engines.release.performance import verify_bundle

ROOT = Path(__file__).resolve().parents[2]

SUPPORTED = {
    "44a519e37100484d",
    "1da65062a2424edf"
}


def digest(path):

    with path.open("rb") as stream:

        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def read(path):

    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 32 * 1024 * 1024
    ):
        raise ValueError("Invalid performance evidence file")

    return json.loads(path.read_text())


def resolve(project_id, source_fingerprint):

    if not re.fullmatch(
        r"[a-f0-9]{16}", project_id
    ):
        raise ValueError("Invalid project identity")

    if not re.fullmatch(
        r"[a-f0-9]{64}", source_fingerprint
    ):
        raise ValueError("Invalid source fingerprint")

    records = []

    root = ROOT / "storage/performance-executions"

    if root.is_dir() and not root.is_symlink():

        for directory in sorted(root.iterdir()):

            if (
                directory.is_symlink()
                or not directory.is_dir()
                or not re.fullmatch(
                    r"[a-f0-9]{32}", directory.name
                )
            ):
                continue

            try:

                record = read(
                    directory / "execution.json"
                )

                if record["project_id"] != project_id:
                    continue

                if (
                    record["execution_id"]
                        != directory.name
                    or record["deployment_authorized"]
                        is not False
                    or record["execution_approved"]
                        is not True
                    or record["benchmark_executed"]
                        is not True
                ):
                    continue

                application_id = record["application_id"]

                if application_id not in SUPPORTED:
                    continue

                application_directory = (
                    ROOT / "storage/application-releases"
                    / application_id
                )

                application = read(
                    application_directory
                    / "application.json"
                )

                if (
                    application["project_id"] != project_id
                    or application["application_id"]
                        != application_id
                    or application["image_id"]
                        != record["image_id"]
                    or application["artifact_sha256"]
                        != record["artifact_sha256"]
                    or application["deployment_authorized"]
                        is not False
                ):
                    continue

                artifact = (
                    application_directory
                    / "application.tar.gz"
                )

                if (
                    artifact.is_symlink()
                    or not artifact.is_file()
                    or digest(artifact)
                        != application["artifact_sha256"]
                ):
                    continue

                decision = verify_bundle(
                    directory,
                    application,
                    application_directory
                    / "assurance.json"
                )

                if (
                    decision["evidence_verified"] is not True
                    or decision["deployment_authorized"]
                        is not False
                ):
                    continue

                from backend.services.artifact_provenance import (
                    resolve as resolve_provenance
                )

                provenance = resolve_provenance(application_id)

                fingerprint = provenance["source_fingerprint"]

                recorded = record.get("source_fingerprint")

                if recorded is not None and recorded != fingerprint:
                    continue

                if (
                    provenance["project_id"] != project_id
                    or provenance["artifact_sha256"]
                        != record["artifact_sha256"]
                    or provenance["image_id"]
                        != record["image_id"]
                ):
                    continue

                records.append({
                    "execution_id": directory.name,
                    "application_id": application_id,
                    "project_id": project_id,
                    "source_fingerprint": fingerprint,
                    "source_matches_current": (
                        fingerprint == source_fingerprint
                    ),
                    "historical_provenance_verified": True,
                    "source_identity_recovered": recorded is None,
                    "decision": decision,
                    "evidence_verified": True,
                    "deployment_authorized": False
                })

            except (
                OSError, ValueError, KeyError,
                TypeError, AssertionError
            ):
                continue

    records.sort(
        key=lambda item: item["decision"].get(
            "generated_at", ""
        ),
        reverse=True
    )

    matching = [
        item for item in records
        if item["source_matches_current"]
    ]

    return {
        "project_id": project_id,
        "source_fingerprint": source_fingerprint,
        "verified_execution_count": len(records),
        "matching_source_count": len(matching),
        "latest_matching_execution": (
            matching[0] if matching else None
        ),
        "latest_historical_execution": (
            records[0] if records else None
        ),
        "deployment_authorized": False
    }
