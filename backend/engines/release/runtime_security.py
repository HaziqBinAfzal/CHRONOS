"""Renew and validate hardened runtime security evidence."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[3]

DIRECTORY = ROOT / "storage/verification/runtime-hardening"

CACHE = ROOT / "storage/security/trivy-cache/db"

REPORT = DIRECTORY / "hardened-summary.json"

RUNTIME = "chronos-runtime:hardened-candidate"

MAX_DATABASE_AGE = 48
MAX_SCAN_AGE = 24


def require(condition, message):

    if not condition:
        raise ValueError(message)


def digest(path):

    with path.open("rb") as stream:
        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def read(path):

    require(
        path.is_file()
        and not path.is_symlink()
        and not path.parent.is_symlink(),
        "Invalid evidence path"
    )

    require(
        path.stat().st_size <= 32 * 1024 * 1024,
        "Evidence size exceeded"
    )

    result = json.loads(path.read_text())

    require(
        isinstance(result, dict),
        "Invalid evidence document"
    )

    return result


def age_hours(value):

    timestamp = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    require(
        timestamp.tzinfo is not None,
        "Timestamp timezone required"
    )

    return (
        datetime.now(timezone.utc) - timestamp
    ).total_seconds() / 3600


def scanner_identity():

    config = read(
        ROOT / "config/security/engines.json"
    )

    scanner = config["engines"]["trivy"]["image_id"]

    require(
        re.fullmatch(
            r"sha256:[a-f0-9]{64}", scanner
        ),
        "Invalid pinned scanner identity"
    )

    require(
        image_identity(scanner) == scanner,
        "Scanner identity mismatch"
    )

    return scanner


def image_identity(reference):

    result = subprocess.check_output(
        [
            "docker", "image", "inspect",
            reference, "--format", "{{.Id}}"
        ],
        text=True,
        timeout=15
    ).strip()

    require(
        re.fullmatch(r"sha256:[a-f0-9]{64}", result),
        "Invalid Docker image identity"
    )

    return result


def findings_from_scan(scan):

    results = scan.get("Results")

    require(
        isinstance(results, list) and results,
        "Missing vulnerability assessment"
    )

    require(
        any(
            item.get("Class") == "os-pkgs"
            for item in results
        ),
        "Missing OS vulnerability assessment"
    )

    require(
        bool(scan.get("Metadata", {}).get("OS")),
        "Missing runtime OS metadata"
    )

    return [
        item
        for result in results
        for item in result.get("Vulnerabilities") or []
    ]


def publish(path, data):

    fd, name = tempfile.mkstemp(
        prefix=".runtime-",
        dir=path.parent
    )

    try:

        with os.fdopen(fd, "w") as stream:

            json.dump(
                data, stream,
                indent=2, allow_nan=False
            )

            stream.flush()
            os.fsync(stream.fileno())

        os.replace(name, path)

    finally:

        if os.path.exists(name):
            os.unlink(name)


def verify_record(report, expected_image, expected_scanner):

    require(
        report.get("schema_version") == 2,
        "Runtime evidence renewal required"
    )

    require(
        report.get("image_id") == expected_image,
        "Runtime image identity mismatch"
    )

    require(
        report.get("scanner_image_id") == expected_scanner,
        "Scanner identity mismatch"
    )

    require(
        report.get("deployment_authorized") is False,
        "Unauthorized deployment claim"
    )

    require(
        0 <= age_hours(report["generated_at"]) <= MAX_SCAN_AGE,
        "Runtime scan expired"
    )

    require(
        0 <= age_hours(
            report["database_updated_at"]
        ) <= MAX_DATABASE_AGE,
        "Scanner database expired"
    )

    require(
        report.get("policy_result") == "passed"
        and type(report.get("blocking_findings")) is int
        and report["blocking_findings"] == 0,
        "Runtime security policy blocked"
    )

    scan_hash = report["scan_sha256"]

    require(
        re.fullmatch(r"[a-f0-9]{64}", scan_hash),
        "Invalid security evidence fingerprint"
    )

    scan_path = DIRECTORY / (
        "scan-" + scan_hash + ".json"
    )

    scan = read(scan_path)

    require(
        digest(scan_path) == scan_hash,
        "Security evidence fingerprint mismatch"
    )

    findings = findings_from_scan(scan)

    blocking = [
        item for item in findings
        if item.get("Severity", "UNKNOWN").upper() != "LOW"
    ]

    require(
        len(findings) == report["total_findings"]
        and len(blocking) == report["blocking_findings"],
        "Security findings mismatch"
    )

    require(not blocking, "Blocking vulnerabilities detected")

    require(
        scan.get("Metadata", {}).get("ImageID")
        == report.get("scanned_config_id"),
        "Scanned image configuration mismatch"
    )

    return report


def renew():

    image = image_identity(RUNTIME)
    scanner = scanner_identity()

    previous = read(REPORT) if REPORT.exists() else {}

    with tempfile.TemporaryDirectory(
        prefix="chronos-runtime-security-"
    ) as temporary:

        work = Path(temporary)

        cache = work / "cache"
        (cache / "db").mkdir(parents=True)
        (cache / "fanal").mkdir()

        for name in ("trivy.db", "metadata.json"):

            source = CACHE / name

            require(
                source.is_file() and not source.is_symlink(),
                "Scanner database unavailable"
            )

            shutil.copyfile(
                source,
                cache / "db" / name
            )

        metadata = read(cache / "db/metadata.json")

        database_updated_at = metadata["UpdatedAt"]

        database_age = age_hours(database_updated_at)

        require(
            0 <= database_age <= MAX_DATABASE_AGE,
            "Scanner database stale; update it before building"
        )

        archive = work / "runtime.tar"

        subprocess.run(
            [
                "docker", "save",
                image, "-o", str(archive)
            ],
            check=True,
            timeout=120
        )

        # Bind the exact archive configuration to the scan.
        import tarfile

        with tarfile.open(archive, "r") as tar:

            manifest = json.load(
                tar.extractfile("manifest.json")
            )

            require(
                len(manifest) == 1,
                "Unexpected runtime archive manifest"
            )

            config = tar.extractfile(
                manifest[0]["Config"]
            ).read()

        config_id = "sha256:" + hashlib.sha256(
            config
        ).hexdigest()

        scan = subprocess.run(
            [
                "docker", "run", "--rm",
                "--pull", "never",
                "--network", "none",
                "--read-only",
                "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "--memory", "3g",
                "--cpus", "4",
                "--pids-limit", "256",
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=1g",
                "-e", "HOME=/tmp",
                "-v", f"{cache}:/cache",
                "-v", f"{archive}:/runtime.tar:ro",
                scanner,
                "image",
                "--cache-dir", "/cache",
                "--skip-db-update",
                "--skip-java-db-update",
                "--offline-scan",
                "--scanners", "vuln",
                "--format", "json",
                "--input", "/runtime.tar"
            ],
            capture_output=True,
            timeout=180
        )

        require(
            scan.returncode == 0,
            "Runtime vulnerability scan failed"
        )

        require(
            len(scan.stdout) <= 32 * 1024 * 1024,
            "Scan output too large"
        )

        document = json.loads(scan.stdout)

        require(
            document.get("Metadata", {}).get("ImageID")
            == config_id,
            "Scanner inspected unexpected image configuration"
        )

        findings = findings_from_scan(document)

        blocking = [
            item for item in findings
            if item.get("Severity", "UNKNOWN").upper() != "LOW"
        ]

        require(
            image_identity(RUNTIME) == image,
            "Runtime changed during security verification"
        )

        raw = json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False
        ).encode()

        scan_hash = hashlib.sha256(raw).hexdigest()

        scan_path = DIRECTORY / (
            "scan-" + scan_hash + ".json"
        )

        with scan_path.open("wb") as stream:
            stream.write(raw)

        report = {
            "schema_version": 2,
            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "image_id": image,
            "base_image_id": previous.get("base_image_id"),
            "scanner_image_id": scanner,
            "scanned_config_id": config_id,
            "archive_sha256": digest(archive),
            "scan_sha256": scan_hash,
            "database_updated_at": database_updated_at,
            "database_age_hours": database_age,
            "database_sha256": digest(
                cache / "db/trivy.db"
            ),
            "total_findings": len(findings),
            "blocking_findings": len(blocking),
            "policy_result": (
                "blocked" if blocking else "passed"
            ),
            "scope": "Hardened base runtime",
            "application_assurance_required": True,
            "deployment_authorized": False
        }

        publish(REPORT, report)

        require(
            not blocking,
            "Runtime renewal detected blocking vulnerabilities"
        )

        return verify_record(report, image, scanner)


def ensure_runtime(force=False):

    DIRECTORY.mkdir(parents=True, exist_ok=True)

    with (DIRECTORY / "renewal.lock").open("a") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        image = image_identity(RUNTIME)
        scanner = scanner_identity()

        if not force:

            try:

                return verify_record(
                    read(REPORT),
                    image,
                    scanner
                )

            except (
                OSError, ValueError, TypeError, KeyError
            ):

                pass

        return renew()


def pinned_runtime():

    report = ensure_runtime()

    reference = (
        RUNTIME + "@" + report["image_id"]
    )

    require(
        image_identity(reference) == report["image_id"],
        "Digest-pinned runtime unavailable"
    )

    return reference


if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--renew", action="store_true"
    )

    args = parser.parse_args()

    report = ensure_runtime(force=args.renew)

    print(json.dumps(report, indent=2))
