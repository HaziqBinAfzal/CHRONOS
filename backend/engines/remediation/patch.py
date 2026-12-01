"""Isolated dependency remediation and security validation."""

import difflib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import uuid

from collections import Counter
from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project, now
)

from backend.engines.devsecops.engine import (
    source_snapshot, scan_directory
)

from backend.engines.remediation.engine import (
    load_scan, relative_path
)

STORAGE = ROOT / "storage/remediation"


def sha256(data):

    return hashlib.sha256(data).hexdigest()


def save(report):

    directory = STORAGE / report["patch_id"]

    directory.mkdir(
        parents=True, exist_ok=True, mode=0o700
    )

    target = directory / "report.json"
    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.chmod(0o600)
    temporary.replace(target)


def normalized_name(name):

    return re.sub(
        r"[-_.]+", "-", name
    ).lower()


def patch_dependency(text, package, old, new):

    for value in (old, new):

        if not re.fullmatch(
            r"[0-9]+(?:\.[0-9]+){1,4}", value
        ):
            raise ValueError("Unsupported version format")

    if tuple(map(int, new.split("."))) <= tuple(
        map(int, old.split("."))
    ):
        raise ValueError("Upgrade version required")

    pattern = re.compile(
        r"^([A-Za-z0-9_.-]+)=="
        r"([0-9.]+)[ \t]*$",
        re.MULTILINE
    )

    matches = [
        match for match in pattern.finditer(text)
        if normalized_name(match.group(1))
        == normalized_name(package)
    ]

    if len(matches) != 1:
        raise ValueError(
            "Expected one exact dependency pin"
        )

    match = matches[0]

    if match.group(2) != old:
        raise ValueError(
            "Installed pin differs from scan evidence"
        )

    replacement = match.group(1) + "==" + new

    candidate = (
        text[:match.start()]
        + replacement
        + text[match.end():]
    )

    return candidate


def finding_identity(finding):

    return (
        finding.get("engine"),
        finding.get("rule"),
        relative_path(finding.get("path")),
        finding.get("package"),
        finding.get("severity")
    )


def completed(scan):

    engines = {
        item["engine"]: item["status"]
        for item in scan["engines"]
    }

    return (
        all(
            engines.get(name) == "completed"
            for name in (
                "gitleaks", "semgrep",
                "trivy", "trivy-sbom"
            )
        )
        and scan["sbom_generated"]
        and not scan["snapshot"]["omissions"]
        and scan["snapshot"]["files"] > 0
        and -1 <= scan["database_age_hours"] <= 48
    )


def initialize_repository(path):

    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1"
    }

    subprocess.run(
        ["git", "init", "-q", str(path)],
        check=True,
        timeout=30,
        env=env
    )

    subprocess.run(
        [
            "git", "-C", str(path),
            "-c", "core.hooksPath=/dev/null",
            "add", "-f", "--", "."
        ],
        check=True,
        timeout=60,
        env=env
    )


def prepare(scan_id, finding_number):

    scan = load_scan(scan_id)

    if not 1 <= finding_number <= len(
        scan["findings"]
    ):
        raise ValueError("Invalid finding number")

    finding = scan["findings"][finding_number - 1]

    if finding["category"] != "dependency-vulnerability":
        raise ValueError(
            "Only dependency patches are supported"
        )

    project = get_project(scan["project_id"])

    root = Path(project["path"]).resolve()

    path = relative_path(finding.get("path"))

    if not path or Path(path).name != "requirements.txt":
        raise ValueError(
            "Only exact requirements.txt pins supported"
        )

    package = finding["package"]
    old = finding["installed_version"]
    new = finding["fixed_version"]

    report = {
        "schema_version": 1,
        "patch_id": uuid.uuid4().hex[:16],
        "scan_id": scan_id,
        "project_id": scan["project_id"],
        "project": project["name"],
        "created_at": now(),
        "status": "running",
        "finding": {
            "rule": finding["rule"],
            "path": path,
            "package": package,
            "old_version": old,
            "proposed_version": new
        },
        "source_modified": False,
        "deployment_authorized": False,
        "human_approval_required": True,
        "compatibility_status": "not-tested",
        "limitations": [
            "Exact Python dependency pins only.",
            "Candidate security validation does not install packages.",
            "Runtime compatibility requires independent tests.",
            "No automatic merge or deployment."
        ]
    }

    save(report)

    try:

        with tempfile.TemporaryDirectory(
            prefix="chronos-patch-"
        ) as directory:

            base = Path(directory)

            candidate = base / "candidate"
            candidate.mkdir()

            before = source_snapshot(root, candidate)

            report["original_snapshot"] = before

            if (
                before["omissions"]
                or before["sha256"]
                    != scan["snapshot"]["sha256"]
            ):
                raise ValueError(
                    "Source differs from original security scan; rescan required"
                )

            target = candidate / path

            original = target.read_bytes()

            original_text = original.decode("utf-8")

            modified_text = patch_dependency(
                original_text,
                package, old, new
            )

            modified = modified_text.encode("utf-8")

            report["file_sha256_before"] = sha256(
                original
            )

            report["file_sha256_after"] = sha256(
                modified
            )

            initialize_repository(candidate)

            print(
                "[PATCH] Running baseline assessment",
                flush=True
            )

            baseline = scan_directory(candidate)

            report["baseline_scan_id"] = baseline["scan_id"]

            if not completed(baseline):
                raise ValueError("Baseline scan incomplete")

            if baseline["snapshot"]["sha256"] != before["sha256"]:
                raise ValueError("Baseline snapshot mismatch")

            baseline_findings = Counter(
                finding_identity(item)
                for item in baseline["findings"]
            )

            identity = finding_identity(finding)

            if not baseline_findings[identity]:
                raise ValueError(
                    "Original vulnerability no longer reproduced"
                )

            target.write_bytes(modified)

            patch_text = "".join(
                difflib.unified_diff(
                    original_text.splitlines(
                        keepends=True
                    ),
                    modified_text.splitlines(
                        keepends=True
                    ),
                    fromfile="a/" + path,
                    tofile="b/" + path,
                    n=0
                )
            )

            # Avoid including surrounding source content.
            patch_file = (
                STORAGE / report["patch_id"]
                / "candidate.patch"
            )

            patch_file.write_text(patch_text)
            patch_file.chmod(0o600)

            report["patch_sha256"] = sha256(
                patch_text.encode()
            )

            print(
                "[PATCH] Running candidate assessment",
                flush=True
            )

            after = scan_directory(candidate)

            report["candidate_scan_id"] = after["scan_id"]

            if not completed(after):
                raise ValueError("Candidate scan incomplete")

            candidate_findings = Counter(
                finding_identity(item)
                for item in after["findings"]
            )

            removed = (
                baseline_findings - candidate_findings
            )

            introduced = (
                candidate_findings - baseline_findings
            )

            report["comparison"] = {
                "baseline_findings": len(
                    baseline["findings"]
                ),
                "candidate_findings": len(
                    after["findings"]
                ),
                "removed_findings": sum(
                    removed.values()
                ),
                "introduced_findings": sum(
                    introduced.values()
                ),
                "target_finding_resolved": (
                    candidate_findings[identity] == 0
                ),
                "candidate_security_status": after["status"]
            }

            verify = base / "original-verification"
            verify.mkdir()

            original_after = source_snapshot(
                root, verify
            )

            report["original_source_verified"] = (
                not original_after["omissions"]
                and original_after["sha256"]
                    == before["sha256"]
            )

            if not report["original_source_verified"]:
                raise ValueError(
                    "Original working tree changed"
                )

            report["status"] = (
                "security-validated"
                if (
                    report["comparison"][
                        "target_finding_resolved"
                    ]
                    and not introduced
                )
                else "validation-failed"
            )

    except Exception as error:

        report["status"] = "validation-failed"
        report["error"] = str(error)

    report["finished_at"] = now()

    save(report)

    return report
