import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

REPORT = (
    ROOT / "storage/verification/runtime-hardening/"
    "hardened-summary.json"
)

RUNTIME = "chronos-runtime:hardened-candidate"

def validate_report(report, actual_image, scanner_image):

    identity = report.get("image_id")

    if not isinstance(identity, str):
        raise ValueError("Runtime image identity missing")

    if not re.fullmatch(r"sha256:[a-f0-9]{64}", identity):
        raise ValueError("Invalid runtime image identity")

    if identity != actual_image:
        raise ValueError("Runtime image identity mismatch")

    if report.get("scanner_image_id") != scanner_image:
        raise ValueError("Scanner identity mismatch")

    if report.get("policy_result") != "passed":
        raise ValueError("Runtime security gate has not passed")

    if type(report.get("blocking_findings")) is not int:
        raise ValueError("Invalid finding count")

    if report["blocking_findings"] != 0:
        raise ValueError("Runtime has blocking findings")

    if report.get("deployment_authorized") is not False:
        raise ValueError("Unexpected deployment authorization")

    created = datetime.fromisoformat(
        report["generated_at"].replace("Z", "+00:00")
    )

    age = (
        datetime.now(timezone.utc) - created
    ).total_seconds() / 3600

    # Conservative evidence lifetime. The scan database was
    # already approximately 7.55 hours old when assessed.
    if not 0 <= age <= 24:
        raise ValueError("Runtime security evidence expired")

    return identity


def verified_runtime():
    """Return a renewed and digest-pinned runtime."""
    from backend.engines.release.runtime_security import pinned_runtime
    return pinned_runtime()
