"""Recover historical artifact source identity from governance records."""

import hashlib
import json
import re
import zipfile

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def digest(path):

    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid evidence path")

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
        raise ValueError("Invalid evidence record")

    return json.loads(path.read_text())


def require(condition, message):

    if not condition:
        raise ValueError(message)


def resolve(application_id):

    require(
        isinstance(application_id, str)
        and re.fullmatch(
            r"[a-f0-9]{16}", application_id
        ),
        "Invalid application identity"
    )

    directory = (
        ROOT / "storage/application-releases"
        / application_id
    )

    require(
        not directory.is_symlink(),
        "Application directory symlink denied"
    )

    application_path = directory / "application.json"

    application = read(application_path)

    require(
        application["application_id"] == application_id,
        "Application identity mismatch"
    )

    require(
        application["status"] == "candidate-verified"
        and application["deployment_authorized"] is False,
        "Invalid application status"
    )

    source = application.get("source_sha256")

    require(
        isinstance(source, str)
        and re.fullmatch(r"[a-f0-9]{64}", source),
        "Original artifact source identity unavailable"
    )

    alternate = application.get("source_fingerprint")

    require(
        alternate is None or alternate == source,
        "Conflicting application source identities"
    )

    release_id = application["release_id"]

    require(
        re.fullmatch(r"[a-f0-9]{16}", release_id),
        "Invalid release identity"
    )

    governance = (
        ROOT / "storage/governance"
        / release_id
    )

    require(
        not governance.is_symlink(),
        "Governance directory symlink denied"
    )

    release_path = governance / "release.json"

    release = read(release_path)

    require(
        release["release_id"] == release_id
        and release["project_id"] == application["project_id"]
        and release["deployment_authorized"] is False,
        "Governance identity mismatch"
    )

    manifest = release["manifest"]

    require(
        manifest["source_sha256"] == source,
        "Governance source fingerprint mismatch"
    )

    bundle = governance / "release-evidence.zip"

    bundle_hash = digest(bundle)

    require(
        bundle_hash == release["artifact_sha256"],
        "Governance evidence archive changed"
    )

    with zipfile.ZipFile(bundle) as archive:

        require(
            archive.testzip() is None,
            "Governance archive integrity failure"
        )

        manifests = [
            item for item in archive.infolist()
            if Path(item.filename).name == "manifest.json"
            and not item.is_dir()
        ]

        require(
            len(manifests) == 1,
            "Expected one governance manifest"
        )

        require(
            manifests[0].file_size <= 1024 * 1024,
            "Governance manifest too large"
        )

        archived = json.loads(
            archive.read(manifests[0])
        )

        require(
            archived["source_sha256"] == source,
            "Archived source fingerprint mismatch"
        )

    workflow_id = release["workflow_id"]

    require(
        re.fullmatch(r"[a-f0-9]{16}", workflow_id),
        "Invalid workflow identity"
    )

    workflow_path = (
        ROOT / "storage/workflows"
        / workflow_id / "workflow.json"
    )

    workflow = read(workflow_path)

    require(
        workflow["project_id"] == application["project_id"]
        and workflow["source_integrity_verified"] is True
        and workflow["deployment_authorized"] is False,
        "Invalid historical workflow identity"
    )

    require(
        workflow["source_snapshot"]["sha256"] == source,
        "Historical workflow source mismatch"
    )

    require(
        digest(workflow_path)
        == manifest["workflow_report_sha256"],
        "Historical workflow report changed"
    )

    artifact = directory / "application.tar.gz"

    require(
        digest(artifact) == application["artifact_sha256"],
        "Application artifact integrity mismatch"
    )

    require(
        artifact.stat().st_size == application["artifact_bytes"],
        "Application artifact size mismatch"
    )

    return {
        "application_id": application_id,
        "release_id": release_id,
        "workflow_id": workflow_id,
        "project_id": application["project_id"],
        "source_fingerprint": source,
        "source_field": "source_sha256",
        "application_sha256": digest(application_path),
        "workflow_sha256": digest(workflow_path),
        "governance_archive_sha256": bundle_hash,
        "artifact_sha256": application["artifact_sha256"],
        "image_id": application["image_id"],
        "historical_provenance_verified": True,
        "deployment_authorized": False,
        "limitations": [
            "Local historical records are unsigned.",
            "Historical provenance is not current source freshness.",
            "Reference application artifact only.",
            "No deployment authorization."
        ]
    }
