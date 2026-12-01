"""Validate approved CHRONOS release artifacts."""

import gzip
import hashlib
import hmac
import json
import re

from pathlib import Path


REQUIRED_STAGES = (
    "security-inspection",
    "source-validation",
    "container-build",
    "functional-tests",
    "http-integration",
    "performance-regression-gate",
    "release-package"
)


def digest_file(path):

    digest = hashlib.sha256()

    with path.open("rb") as handle:

        for chunk in iter(
            lambda: handle.read(1024 * 1024), b""
        ):
            digest.update(chunk)

    return digest.hexdigest()


def verify_release(directory):

    directory = Path(directory).resolve()

    report = json.loads(
        (directory / "pipeline.json").read_text()
    )

    if (
        report.get("status") != "passed"
        or report.get("release_permitted") is not True
        or report.get("regression_status") != "passed"
    ):
        raise ValueError(
            "Pipeline is not approved for release"
        )

    if not re.fullmatch(
        r"[a-f0-9]{16}",
        report.get("run_id", "")
    ):
        raise ValueError("Invalid run identifier")

    stages = report.get("stages", [])

    if tuple(
        item["name"] for item in stages
    ) != REQUIRED_STAGES:

        raise ValueError(
            "Mandatory assurance stages missing or unexpected"
        )

    if any(
        item["status"] != "passed"
        for item in stages
    ):
        raise ValueError(
            "Mandatory assurance stage failed"
        )

    security = json.loads(
        (directory / "security.json").read_text()
    )

    if (
        security.get("status") != "passed"
        or security.get("release_permitted") is not True
        or security.get("findings")
    ):
        raise ValueError("Security gate failed")

    artifact = report.get("artifact")

    if not isinstance(artifact, dict):
        raise ValueError("Release metadata missing")

    filename = "chronos-reference.tar.gz"

    if artifact.get("filename") != filename:
        raise ValueError("Unexpected artifact filename")

    release = directory / "release"
    path = release / filename

    if (
        release.is_symlink()
        or path.is_symlink()
        or not path.is_file()
    ):
        raise ValueError("Release artifact unavailable")

    if path.stat().st_size != artifact["size_bytes"]:
        raise ValueError("Artifact size mismatch")

    expected = artifact["sha256"]

    if not re.fullmatch(
        r"[a-f0-9]{64}", expected
    ):
        raise ValueError("Invalid expected checksum")

    actual = digest_file(path)

    if not hmac.compare_digest(actual, expected):
        raise ValueError("Artifact checksum mismatch")

    manifest = (
        release / "SHA256SUMS"
    ).read_text().strip()

    if manifest != f"{actual}  {filename}":
        raise ValueError("Checksum manifest mismatch")

    # Read the complete gzip stream to validate its CRC.
    with gzip.open(path, "rb") as handle:

        while handle.read(1024 * 1024):
            pass

    return {
        "engine": "release-integrity",
        "status": "verified",
        "run_id": report["run_id"],
        "artifact": str(path),
        "sha256": actual,
        "size_bytes": path.stat().st_size,
        "image_id": artifact["image_id"],
        "deployment_eligible": True
    }
