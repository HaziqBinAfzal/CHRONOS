"""Evidence-bound release governance for local projects."""

import hashlib
import json
import re
import uuid
import zipfile

from pathlib import Path
from tempfile import TemporaryDirectory

from backend.engines.repository.engine import (
    ROOT, get_project, inspect_repository, now
)

from backend.engines.devsecops.engine import (
    source_snapshot, database_age, load_config
)

from backend.engines.orchestration.engine import (
    snapshot as execution_snapshot
)

from backend.engines.control.engine import evaluate


STORAGE = ROOT / "storage/governance"


def digest(data):

    return hashlib.sha256(data).hexdigest()


def canonical(data):

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")


def validate_id(value):

    if not re.fullmatch(r"[a-f0-9]{16}", value):
        raise ValueError("Invalid identifier")

    return value


def read_report(path):

    raw = path.read_bytes()

    if len(raw) > 32 * 1024 * 1024:
        raise ValueError("Evidence report exceeds limit")

    return json.loads(raw), digest(raw)


def write_json(path, data):

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data, indent=2)
    )

    temporary.chmod(0o600)
    temporary.replace(path)


def verify_workflow(workflow_id):

    validate_id(workflow_id)

    workflow, workflow_hash = read_report(
        ROOT / "storage/workflows"
        / workflow_id / "workflow.json"
    )

    if workflow["workflow_id"] != workflow_id:
        raise ValueError("Workflow identity mismatch")

    if workflow["status"] != "review-ready":
        raise ValueError("Workflow is not review-ready")

    if evaluate(workflow)["status"] != "review-ready":
        raise ValueError("Workflow policy verification failed")

    if not workflow["execution_approved"]:
        raise ValueError("Execution approval missing")

    project_id = workflow["project_id"]

    project = get_project(project_id)

    root = Path(project["path"]).resolve()

    security_id = validate_id(
        workflow["security"]["scan_id"]
    )

    validation_id = validate_id(
        workflow["validation"]["run_id"]
    )

    security, security_hash = read_report(
        ROOT / "storage/security"
        / security_id / "report.json"
    )

    validation, validation_hash = read_report(
        ROOT / "storage/project-runs"
        / validation_id / "report.json"
    )

    if security["scan_id"] != security_id:
        raise ValueError("Security identity mismatch")

    if validation["run_id"] != validation_id:
        raise ValueError("Validation identity mismatch")

    for evidence in (security, validation):

        if evidence["project_id"] != project_id:
            raise ValueError("Cross-project evidence rejected")

        if evidence["status"] != "passed":
            raise ValueError("Required evidence did not pass")

    if not security["sbom_generated"]:
        raise ValueError("SBOM missing")

    scanner_status = {
        engine["engine"]: engine["status"]
        for engine in security["engines"]
    }

    for name in (
        "gitleaks", "semgrep", "trivy", "trivy-sbom"
    ):

        if scanner_status.get(name) != "completed":
            raise ValueError("Required scanner incomplete")

    policy = load_config("policy.json")

    if not -1 <= database_age() <= policy[
        "maximum_database_age_hours"
    ]:

        raise ValueError("Vulnerability database stale")

    if not -1 <= security["database_age_hours"] <= policy[
        "maximum_database_age_hours"
    ]:

        raise ValueError("Scan database was stale")

    if security["findings"]:
        raise ValueError("Unresolved security findings")

    if not validation["stages"]:
        raise ValueError("Validation evidence empty")

    if not all(
        item["status"] == "passed"
        and item["exit_code"] == 0
        for item in validation["stages"]
    ):

        raise ValueError("Software validation failed")

    if validation["plan"]["blockers"]:
        raise ValueError("Validation plan incomplete")

    sbom, sbom_hash = read_report(
        ROOT / "storage/security"
        / security_id / "sbom.json"
    )

    if sbom.get("bomFormat") != "CycloneDX":
        raise ValueError("Invalid SBOM")

    with TemporaryDirectory(
        prefix="chronos-release-check-"
    ) as directory:

        base = Path(directory)

        security_copy = base / "security"
        security_copy.mkdir()

        current = source_snapshot(
            root, security_copy
        )

        expected = workflow["source_snapshot"]["sha256"]

        if (
            current["omissions"]
            or current["sha256"] != expected
            or security["snapshot"]["sha256"] != expected
        ):

            raise ValueError(
                "Source changed or security snapshot mismatch"
            )

        execution_copy = base / "execution"
        execution_copy.mkdir()

        current_execution = execution_snapshot(
            inspect_repository(root),
            execution_copy
        )

        if (
            current_execution["omitted_files"]
            or current_execution["inventory_truncated"]
            or current_execution["sha256"]
                != validation["snapshot"]["sha256"]
        ):

            raise ValueError(
                "Validation snapshot mismatch"
            )

    return {
        "workflow_id": workflow_id,
        "project_id": project_id,
        "project": project["name"],
        "security_scan_id": security_id,
        "validation_run_id": validation_id,
        "source_sha256": expected,
        "execution_sha256": current_execution["sha256"],
        "workflow_report_sha256": workflow_hash,
        "security_report_sha256": security_hash,
        "validation_report_sha256": validation_hash,
        "sbom_sha256": sbom_hash,
        "security_policy_sha256": digest(
            canonical(policy)
        ),
        "validation_scope": validation["plan"]["scope"],
        "validation_adapter": validation["plan"]["adapter"],
        "security_findings": len(security["findings"]),
        "sbom_components": len(
            sbom.get("components") or []
        ),
        "artifact_type": "release-evidence",
        "application_artifact_built": False
    }


def prepare(workflow_id):

    evidence = verify_workflow(workflow_id)

    release_id = uuid.uuid4().hex[:16]

    directory = STORAGE / release_id

    directory.mkdir(
        parents=True, exist_ok=False, mode=0o700
    )

    manifest = {
        "schema_version": 1,
        "release_id": release_id,
        "created_at": now(),
        **evidence
    }

    artifact = directory / "release-evidence.zip"

    with zipfile.ZipFile(
        artifact,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        archive.writestr(
            "manifest.json",
            canonical(manifest)
        )

    artifact.chmod(0o600)

    report = {
        "schema_version": 1,
        "release_id": release_id,
        "workflow_id": workflow_id,
        "project_id": evidence["project_id"],
        "project": evidence["project"],
        "status": "awaiting-review",
        "created_at": now(),
        "artifact": artifact.name,
        "artifact_sha256": digest(
            artifact.read_bytes()
        ),
        "artifact_bytes": artifact.stat().st_size,
        "manifest": manifest,
        "approval_recorded": False,
        "application_artifact_built": False,
        "deployment_authorized": False,
        "limitations": [
            "Release evidence package, not application binary.",
            "Local evidence records are not digitally signed.",
            "Historical stages did not share one immutable snapshot.",
            "Validation scope is limited to the selected adapter.",
            "Review approval does not authorize deployment."
        ]
    }

    write_json(
        directory / "release.json",
        report
    )

    return report


def verify_release(release_id, check_source=True):

    validate_id(release_id)

    directory = STORAGE / release_id

    report, _ = read_report(
        directory / "release.json"
    )

    if report["release_id"] != release_id:
        raise ValueError("Release identity mismatch")

    artifact = directory / "release-evidence.zip"

    raw = artifact.read_bytes()

    if digest(raw) != report["artifact_sha256"]:
        raise ValueError("Artifact integrity failure")

    if len(raw) != report["artifact_bytes"]:
        raise ValueError("Artifact size mismatch")

    with zipfile.ZipFile(artifact) as archive:

        if archive.namelist() != ["manifest.json"]:
            raise ValueError("Unexpected archive entries")

        if archive.testzip() is not None:
            raise ValueError("Archive integrity failure")

        manifest = json.loads(
            archive.read("manifest.json")
        )

    if manifest != report["manifest"]:
        raise ValueError("Manifest mismatch")

    if manifest["release_id"] != release_id:
        raise ValueError("Manifest identity mismatch")

    if check_source:

        current = verify_workflow(
            report["workflow_id"]
        )

        for key, value in current.items():

            if manifest.get(key) != value:
                raise ValueError(
                    "Release evidence changed: " + key
                )

    return report


def approve(release_id, expected_hash, reviewer):

    if not reviewer.strip():
        raise ValueError("Reviewer identity required")

    report = verify_release(release_id)

    if expected_hash != report["artifact_sha256"]:
        raise ValueError("Approval artifact mismatch")

    directory = STORAGE / release_id

    approval = {
        "schema_version": 1,
        "release_id": release_id,
        "artifact_sha256": expected_hash,
        "reviewer": reviewer.strip(),
        "approved_at": now(),
        "scope": "release-evidence-review",
        "deployment_authorized": False
    }

    write_json(
        directory / "approval.json",
        approval
    )

    report["approval_recorded"] = True
    report["status"] = "evidence-approved"

    write_json(
        directory / "release.json",
        report
    )

    return report
