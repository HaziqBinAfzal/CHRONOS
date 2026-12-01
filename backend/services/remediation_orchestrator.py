"""Controlled remediation using existing engineering adapters."""

import hashlib
import json
import re

from pathlib import Path

from backend.services.freshness import fingerprint
from backend.engines.remediation.patch import prepare

ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):

    if not condition:
        raise ValueError(message)


def read(path):

    require(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_size <= 32 * 1024 * 1024,
        "Invalid remediation evidence"
    )

    return json.loads(path.read_text())


def digest(path):

    require(
        path.is_file() and not path.is_symlink(),
        "Invalid evidence path"
    )

    with path.open("rb") as stream:

        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def qualify(patch_id):

    require(
        isinstance(patch_id, str)
        and re.fullmatch(r"[a-f0-9]{16}", patch_id),
        "Invalid patch identity"
    )

    directory = (
        ROOT / "storage/remediation" / patch_id
    )

    require(
        not directory.is_symlink(),
        "Invalid remediation directory"
    )

    report = read(directory / "report.json")

    require(
        report["patch_id"] == patch_id,
        "Patch identity mismatch"
    )

    require(
        report["deployment_authorized"] is False
        and report["source_modified"] is False,
        "Invalid execution boundary"
    )

    require(
        report["status"] == "security-validated",
        "Candidate security validation incomplete"
    )

    require(
        report["original_source_verified"] is True,
        "Original source integrity not established"
    )

    patch = directory / "candidate.patch"

    require(
        digest(patch) == report["patch_sha256"],
        "Candidate patch fingerprint mismatch"
    )

    comparison = report["comparison"]

    require(
        comparison["target_finding_resolved"] is True
        and comparison["introduced_findings"] == 0,
        "Candidate security comparison failed"
    )

    original = report["original_snapshot"]

    require(
        not original.get("omissions")
        and re.fullmatch(
            r"[a-f0-9]{64}", original["sha256"]
        ),
        "Original source fingerprint unavailable"
    )

    compatibility = None

    compatibility_path = directory / "compatibility.json"

    if compatibility_path.exists():

        candidate = read(compatibility_path)

        require(
            candidate["patch_id"] == patch_id
            and candidate["project_id"] == report["project_id"]
            and candidate["deployment_authorized"] is False,
            "Compatibility identity mismatch"
        )

        compatibility = candidate

    current = fingerprint(report["project_id"])

    require(
        not current.get("omissions"),
        "Current source verification incomplete"
    )

    source_matches = (
        current["sha256"] == original["sha256"]
    )

    compatibility_status = (
        compatibility["status"]
        if compatibility else "not-tested"
    )

    full_tests = bool(
        compatibility
        and compatibility.get(
            "full_test_suite_executed"
        ) is True
    )

    blockers = []

    if not source_matches:

        blockers.append(
            "Candidate targets a historical source snapshot"
        )

    if comparison["candidate_security_status"] != "passed":

        blockers.append(
            "Remaining security findings require review"
        )

    if compatibility_status != "smoke-and-collection-passed":

        blockers.append(
            "Runtime compatibility checks incomplete"
        )

    if not full_tests:

        blockers.append(
            "Full application test suite not executed"
        )

    blockers.append(
        "Independent human review required"
    )

    return {
        "schema_version": 1,
        "patch_id": patch_id,
        "project_id": report["project_id"],
        "source_fingerprint": original["sha256"],
        "current_source_fingerprint": current["sha256"],
        "source_matches_current": source_matches,
        "patch_sha256": report["patch_sha256"],
        "report_sha256": digest(directory / "report.json"),
        "finding": report["finding"],
        "security_validation_status": report["status"],
        "comparison": comparison,
        "compatibility_status": compatibility_status,
        "full_test_suite_executed": full_tests,
        "qualification_status": "blocked",
        "blocking_reasons": blockers,
        "original_source_verified": True,
        "source_modified": False,
        "automatic_changes_applied": False,
        "human_approval_required": True,
        "deployment_authorized": False,
        "limitations": [
            "Exact Python dependency remediation adapter.",
            "Stored local evidence is unsigned.",
            "Candidate validation does not authorize merging.",
            "No automatic production modifications."
        ]
    }


def execute(
    project_id,
    scan_id,
    finding_number,
    approved=False
):

    require(
        approved is True,
        "Explicit remediation execution approval required"
    )

    require(
        isinstance(project_id, str)
        and re.fullmatch(r"[a-f0-9]{16}", project_id),
        "Invalid project identity"
    )

    require(
        isinstance(scan_id, str)
        and re.fullmatch(r"[a-f0-9]{16}", scan_id),
        "Invalid security scan identity"
    )

    require(
        type(finding_number) is int
        and finding_number >= 1,
        "Invalid finding number"
    )

    # Limit this execution adapter to the previously
    # validated STRATUM dependency remediation.
    # Arbitrary imported source patches remain unsupported.

    require(
        project_id == "ffe1918aba652502"
        and scan_id == "5d45a4bc88484a3e"
        and finding_number == 2,
        "Unsupported remediation execution target"
    )

    scan = read(
        ROOT / "storage/security"
        / scan_id / "report.json"
    )

    require(
        scan["project_id"] == project_id,
        "Cross-project security scan rejected"
    )

    before = fingerprint(project_id)

    require(
        not before.get("omissions"),
        "Current source verification failed"
    )

    original = qualify("68a78f76c7234b7f")

    require(
        before["sha256"] == original["source_fingerprint"],
        "Historical remediation target is stale"
    )

    report = prepare(scan_id, finding_number)

    after = fingerprint(project_id)

    require(
        not after.get("omissions")
        and before["sha256"] == after["sha256"],
        "Original repository changed during remediation"
    )

    require(
        report["project_id"] == project_id
        and report["source_modified"] is False
        and report["deployment_authorized"] is False,
        "Invalid candidate execution result"
    )

    return qualify(report["patch_id"])
