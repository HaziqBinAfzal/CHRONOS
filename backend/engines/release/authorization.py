"""Application artifact-bound local approval controller."""

import hashlib
import hmac
import json
import re
import uuid

from pathlib import Path

from backend.engines.repository.engine import now

from backend.engines.release.adapter import (
    STORAGE, verify
)


def canonical(value):

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")


def digest(value):

    return hashlib.sha256(
        canonical(value)
    ).hexdigest()


def inspect(application_id):

    report = verify(application_id)

    evidence = {
        "application_id": application_id,
        "release_id": report["release_id"],
        "project_id": report["project_id"],
        "source_sha256": report["source_sha256"],
        "image_id": report["image_id"],
        "artifact_sha256": report["artifact_sha256"],
        "governance_sha256": report["governance_sha256"]
    }

    return {
        "evidence": evidence,
        "evidence_sha256": digest(evidence),
        "runtime_health": report["runtime_health"]["status"],
        "deployment_authorized": False,
        "remaining_requirements": [
            "Independent artifact reload verification",
            "Application image vulnerability assessment",
            "Performance regression validation",
            "Deployment adapter acceptance"
        ]
    }


def approve(application_id, expected_hash, reviewer):

    if not reviewer.strip():

        raise ValueError("Reviewer identity required")

    if not re.fullmatch(r"[a-f0-9]{64}", expected_hash):

        raise ValueError("Invalid evidence fingerprint")

    current = inspect(application_id)

    if not hmac.compare_digest(
        expected_hash,
        current["evidence_sha256"]
    ):

        raise ValueError("Approval evidence mismatch")

    directory = STORAGE / application_id

    approval = {
        "schema_version": 1,
        "approval_id": uuid.uuid4().hex[:16],
        "application_id": application_id,
        "reviewer": reviewer.strip(),
        "approved_at": now(),
        "evidence": current["evidence"],
        "evidence_sha256": expected_hash,
        "scope": "application-candidate-review",
        "deployment_authorized": False
    }

    destination = directory / "approval.json"

    temporary = directory / (
        ".approval-" + uuid.uuid4().hex + ".tmp"
    )

    try:

        with temporary.open("x") as handle:

            temporary.chmod(0o600)

            json.dump(
                approval,
                handle,
                indent=2
            )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    return approval


def verify_approval(application_id):

    current = inspect(application_id)

    path = (
        STORAGE / application_id / "approval.json"
    )

    if not path.is_file():

        raise ValueError("Human approval not recorded")

    approval = json.loads(path.read_text())

    if approval["application_id"] != application_id:

        raise ValueError("Approval identity mismatch")

    if approval["scope"] != "application-candidate-review":

        raise ValueError("Invalid approval scope")

    if not approval["reviewer"].strip():

        raise ValueError("Invalid reviewer")

    if approval["evidence"] != current["evidence"]:

        raise ValueError("Approved application evidence changed")

    if not hmac.compare_digest(
        approval["evidence_sha256"],
        current["evidence_sha256"]
    ):

        raise ValueError("Approval fingerprint mismatch")

    return {
        "status": "candidate-review-approved",
        "approval": approval,
        "deployment_authorized": False,
        "remaining_requirements": current[
            "remaining_requirements"
        ]
    }
