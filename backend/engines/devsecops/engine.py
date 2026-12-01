"""Local multi-engine security assessment."""

import hashlib
import json
import os
import stat
import subprocess
import tempfile
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project, now
)

CONFIG = ROOT / "config/security"
STORAGE = ROOT / "storage/security"
CACHE = STORAGE / "trivy-cache"

MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 100 * 1024 * 1024
MAX_FILES = 20000
MAX_OUTPUT = 32 * 1024 * 1024

EXCLUDED = {
    ".git", "node_modules", ".venv", "venv",
    "__pycache__", "dist", "build", "storage",
    ".next", "coverage", ".cache"
}


def load_config(name):

    return json.loads(
        (CONFIG / name).read_text()
    )


def save(report):

    directory = STORAGE / report["scan_id"]

    directory.mkdir(
        parents=True, exist_ok=True, mode=0o700
    )

    path = directory / "report.json"

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.chmod(0o600)
    temporary.replace(path)


def source_snapshot(root, target):

    raw = subprocess.check_output(
        [
            "git", "-C", str(root),
            "ls-files", "-z", "--cached",
            "--others", "--exclude-standard"
        ],
        timeout=30
    )

    paths = sorted(set(
        os.fsdecode(item)
        for item in raw.split(b"\0")
        if item
    ))

    fingerprint = hashlib.sha256()

    count = total = 0
    omissions = []
    excluded = 0

    for name in paths:

        relative = Path(name)

        if (
            relative.is_absolute()
            or ".." in relative.parts
        ):
            omissions.append(name)
            continue

        if set(relative.parts) & EXCLUDED:
            excluded += 1
            continue

        if count >= MAX_FILES:
            omissions.append(name)
            continue

        path = root / relative

        try:

            if any(
                (root / Path(*relative.parts[:i]))
                .is_symlink()
                for i in range(
                    1, len(relative.parts) + 1
                )
            ):
                raise ValueError("Symbolic link")

            if not path.resolve().is_relative_to(root):
                raise ValueError("Outside project")

            fd = os.open(
                path,
                os.O_RDONLY
                | os.O_NOFOLLOW
                | os.O_NONBLOCK
            )

            with os.fdopen(fd, "rb") as handle:

                metadata = os.fstat(
                    handle.fileno()
                )

                if (
                    not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_size > MAX_FILE
                ):
                    raise ValueError(
                        "Unsupported source file"
                    )

                content = handle.read(MAX_FILE + 1)

            if len(content) > MAX_FILE:
                raise ValueError("File too large")

            if total + len(content) > MAX_TOTAL:
                raise ValueError("Snapshot limit")

        except (OSError, ValueError):

            omissions.append(name)
            continue

        destination = target / relative

        destination.parent.mkdir(
            parents=True, exist_ok=True
        )

        destination.write_bytes(content)

        fingerprint.update(
            os.fsencode(name)
            + b"\0"
            + hashlib.sha256(content)
              .hexdigest().encode()
            + b"\n"
        )

        total += len(content)
        count += 1

    return {
        "files": count,
        "bytes": total,
        "sha256": fingerprint.hexdigest(),
        "omissions": omissions,
        "excluded_files": excluded,
        "scope": "Git tracked and nonignored working-tree files"
    }


def database_age():

    metadata = json.loads(
        (CACHE / "db/metadata.json").read_text()
    )

    updated = datetime.fromisoformat(
        metadata["UpdatedAt"].replace(
            "Z", "+00:00"
        )
    )

    return (
        datetime.now(timezone.utc) - updated
    ).total_seconds() / 3600


def run_scanner(
    name, image, args, source, output,
    accepted=(0,), timeout=600
):

    container = (
        "chronos-scan-" + uuid.uuid4().hex[:16]
    )

    command = [
        "docker", "run",
        "--name", container,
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
        f"type=bind,src={source},dst=/workspace,readonly",
        "--mount",
        f"type=bind,src={output},dst=/output",
        "--mount",
        f"type=bind,src={CONFIG},dst=/config,readonly",
        "--workdir", "/tmp"
    ]

    if name.startswith("trivy"):

        command += [
            "--mount",
            f"type=bind,src={CACHE},dst=/cache"
        ]

    if name == "semgrep":

        command += [
            "--entrypoint", "semgrep"
        ]

    command += [image, *args]

    started = time.monotonic()

    result = {
        "engine": name,
        "status": "error",
        "image_id": image
    }

    try:

        completed = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout
        )

        result["exit_code"] = completed.returncode

        if completed.returncode in accepted:
            result["status"] = "completed"

    except subprocess.TimeoutExpired:

        result["error"] = "Scanner timeout"

    finally:

        subprocess.run(
            ["docker", "rm", "-f", container],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30
        )

    result["duration_seconds"] = round(
        time.monotonic() - started, 3
    )

    return result


def read_json(path):

    if not path.is_file():
        raise ValueError("Scanner report missing")

    if path.stat().st_size > MAX_OUTPUT:
        raise ValueError("Scanner report too large")

    return json.loads(path.read_text())


def normalize(engine, data):

    findings = []

    if engine == "gitleaks":

        if data is None:
            data = []

        if not isinstance(data, list):
            raise ValueError("Invalid Gitleaks report")

        for item in data:

            findings.append({
                "engine": engine,
                "category": "credential-exposure",
                "severity": "critical",
                "rule": item.get("RuleID"),
                "path": item.get("File"),
                "line": item.get("StartLine"),
                "message": "Potential exposed credential",
                "secret_redacted": True
            })

    elif engine == "semgrep":

        if not isinstance(data.get("results"), list):
            raise ValueError("Invalid Semgrep report")

        for item in data["results"]:

            extra = item.get("extra", {})

            severity = {
                "ERROR": "high",
                "WARNING": "medium",
                "INFO": "low"
            }.get(
                extra.get("severity"),
                "unknown"
            )

            findings.append({
                "engine": engine,
                "category": "insecure-code-pattern",
                "severity": severity,
                "rule": item.get("check_id"),
                "path": item.get("path"),
                "line": item.get(
                    "start", {}
                ).get("line"),
                "message": extra.get("message")
            })

    elif engine == "trivy":

        if "SchemaVersion" not in data:
            raise ValueError("Invalid Trivy report")

        for result in data.get("Results") or []:

            for vulnerability in (
                result.get("Vulnerabilities") or []
            ):

                findings.append({
                    "engine": engine,
                    "category": "dependency-vulnerability",
                    "severity": vulnerability.get(
                        "Severity", "UNKNOWN"
                    ).lower(),
                    "rule": vulnerability.get(
                        "VulnerabilityID"
                    ),
                    "path": result.get("Target"),
                    "package": vulnerability.get(
                        "PkgName"
                    ),
                    "installed_version": vulnerability.get(
                        "InstalledVersion"
                    ),
                    "fixed_version": vulnerability.get(
                        "FixedVersion"
                    ),
                    "message": vulnerability.get(
                        "Title"
                    )
                })

    return findings


def evaluate(report, policy):

    blockers = []
    reviews = []

    if report["snapshot"]["omissions"]:
        blockers.append("Security snapshot incomplete")

    if not report["snapshot"]["files"]:
        blockers.append("No files scanned")

    age = report.get("database_age_hours")

    if (
        age is None
        or age < -1
        or age > policy["maximum_database_age_hours"]
    ):
        blockers.append(
            "Vulnerability database freshness not established"
        )

    for required in policy["required_engines"]:

        engine = next(
            (
                item for item in report["engines"]
                if item["engine"] == required
            ),
            None
        )

        if (
            not engine
            or engine["status"] != "completed"
        ):
            blockers.append(
                required + ": scan incomplete or failed"
            )

    for finding in report["findings"]:

        severity = finding["severity"]

        if (
            severity in policy["blocking_severities"]
            or finding["category"] == "credential-exposure"
        ):
            blockers.append(
                str(finding["rule"]) + ": blocking finding"
            )

        elif severity in ("medium", "unknown"):

            reviews.append(
                str(finding["rule"]) + ": review required"
            )

    if not report.get("sbom_generated"):
        blockers.append("SBOM generation incomplete")

    return {
        "status": (
            "blocked" if blockers
            else "review-required" if reviews
            else "passed"
        ),
        "blocking_reasons": sorted(set(blockers)),
        "review_reasons": sorted(set(reviews)),
        "deployment_authorized": False
    }


def scan_directory(root, project_id=None):

    root = Path(root).resolve()

    policy = load_config("policy.json")

    images = load_config(
        "engines.json"
    )["engines"]

    report = {
        "schema_version": 1,
        "scan_id": uuid.uuid4().hex[:16],
        "project_id": project_id,
        "project": root.name,
        "created_at": now(),
        "status": "running",
        "engines": [],
        "findings": [],
        "sbom_generated": False,
        "deployment_authorized": False,
        "limitations": [
            "Working-tree security snapshot.",
            "Ignored files and Git history are not scanned.",
            "Semgrep uses ten targeted local rules.",
            "Offline dependency analysis has coverage limits.",
            "A passed scan is not a security certification."
        ]
    }

    save(report)

    try:

        with tempfile.TemporaryDirectory(
            prefix="chronos-security-"
        ) as temporary:

            base = Path(temporary)

            source = base / "source"
            output = base / "output"

            source.mkdir()
            output.mkdir()

            report["snapshot"] = source_snapshot(
                root, source
            )

            report["database_age_hours"] = round(
                database_age(), 2
            )

            tasks = [
                (
                    "gitleaks",
                    "gitleaks",
                    [
                        "dir", "/workspace",
                        "--redact=100",
                        "--exit-code", "10",
                        "--report-format", "json",
                        "--report-path",
                        "/output/gitleaks.json",
                        "--ignore-gitleaks-allow"
                    ],
                    (0, 10)
                ),
                (
                    "semgrep",
                    "semgrep",
                    [
                        "scan",
                        "--config",
                        "/config/semgrep-rules.yml",
                        "--metrics=off",
                        "--disable-version-check",
                        "--disable-nosem",
                        "--no-git-ignore",
                        "--json",
                        "--output",
                        "/output/semgrep.json",
                        "/workspace"
                    ],
                    (0,)
                ),
                (
                    "trivy",
                    "trivy",
                    [
                        "fs",
                        "--cache-dir", "/cache",
                        "--scanners", "vuln",
                        "--skip-db-update",
                        "--skip-java-db-update",
                        "--offline-scan",
                        "--no-progress",
                        "--format", "json",
                        "--output", "/output/trivy.json",
                        "/workspace"
                    ],
                    (0,)
                ),
                (
                    "trivy-sbom",
                    "trivy",
                    [
                        "fs",
                        "--cache-dir", "/cache",
                        "--skip-db-update",
                        "--skip-java-db-update",
                        "--offline-scan",
                        "--no-progress",
                        "--format", "cyclonedx",
                        "--output", "/output/trivy-sbom.json",
                        "/workspace"
                    ],
                    (0,)
                )
            ]

            for name, engine, args, codes in tasks:

                print(
                    "[SECURITY] Running", name,
                    flush=True
                )

                result = run_scanner(
                    name,
                    images[engine]["image_id"],
                    args, source, output,
                    accepted=codes,
                    timeout=policy[
                        "maximum_scan_duration_seconds"
                    ]
                )

                if result["status"] == "completed":

                    try:

                        data = read_json(
                            output / (name + ".json")
                        )

                        if name == "trivy-sbom":

                            if (
                                data.get("bomFormat")
                                != "CycloneDX"
                            ):
                                raise ValueError(
                                    "Invalid SBOM format"
                                )

                            destination = (
                                STORAGE
                                / report["scan_id"]
                                / "sbom.json"
                            )

                            destination.write_text(
                                json.dumps(data, indent=2)
                            )

                            destination.chmod(0o600)

                            report["sbom_generated"] = True

                            report["sbom_components"] = len(
                                data.get("components") or []
                            )

                        else:

                            findings = normalize(
                                name, data
                            )

                            report["findings"].extend(
                                findings
                            )

                            result["finding_count"] = len(
                                findings
                            )

                            if (
                                name == "semgrep"
                                and data.get("errors")
                            ):
                                result["status"] = (
                                    "incomplete"
                                )

                            if (
                                name == "gitleaks"
                                and result["exit_code"] == 10
                                and not findings
                            ):
                                result["status"] = "error"

                    except Exception as error:

                        result["status"] = "error"

                        result["error"] = type(
                            error
                        ).__name__

                report["engines"].append(result)

                save(report)

                print(
                    "[SECURITY]", name,
                    result["status"],
                    flush=True
                )

            report.update(
                evaluate(report, policy)
            )

    except Exception as error:

        report["status"] = "blocked"

        report["blocking_reasons"] = [
            "Security assessment failed: "
            + type(error).__name__
        ]

    report["finished_at"] = now()

    report["finding_count"] = len(
        report["findings"]
    )

    save(report)

    return report


def scan(project_id):

    project = get_project(project_id)

    return scan_directory(
        project["path"], project_id
    )
