"""Controlled qualification of trusted local reference artifacts."""

import json
import re
import subprocess
import sys
import uuid

from pathlib import Path

from backend.engines.release.performance import verify_bundle

ROOT = Path(__file__).resolve().parents[2]

BASELINE = "4ba383835d0f4966"

# Only previously qualified reference application artifacts.
# Imported repository code is not executable through this adapter.

SUPPORTED = {
    "44a519e37100484d",
    "1da65062a2424edf"
}

POLICY = {
    "p50_increase_pct": 25,
    "p95_increase_pct": 35,
    "throughput_decrease_pct": 20,
    "memory_increase_pct": 30,
    "maximum_cv_pct": 15
}


def qualify(application_id, approved=False):

    if approved is not True:
        raise ValueError("Explicit execution approval required")

    if (
        not isinstance(application_id, str)
        or not re.fullmatch(
            r"[a-f0-9]{16}", application_id
        )
        or application_id not in SUPPORTED
    ):
        raise ValueError("Unsupported application artifact")

    directory = (
        ROOT / "storage/application-releases"
        / application_id
    )

    application = json.loads(
        (directory / "application.json").read_text()
    )

    assert application["application_id"] == application_id
    assert application["deployment_authorized"] is False

    from backend.services.artifact_provenance import (
        resolve as resolve_provenance
    )

    provenance = resolve_provenance(application_id)

    identifier = uuid.uuid4().hex

    output = (
        ROOT / "storage/performance-executions"
        / identifier
    )

    output.mkdir(
        parents=True,
        exist_ok=False,
        mode=0o700
    )

    code = """
import sys
from pathlib import Path
from scripts import qualify_performance as engine

engine.CANDIDATE = sys.argv[1]
engine.OUTPUT = Path(sys.argv[2])

assert engine.BASELINE == "4ba383835d0f4966"
assert engine.POLICY == {
    "p50_increase_pct": 25,
    "p95_increase_pct": 35,
    "throughput_decrease_pct": 20,
    "memory_increase_pct": 30,
    "maximum_cv_pct": 15
}

engine.main()
"""

    print("[BENCHMARK] Application:", application_id)
    print("[BENCHMARK] Execution:", identifier)

    with (output / "execution.log").open("w") as log:

        process = subprocess.run(
            [
                sys.executable,
                "-u",
                "-c",
                code,
                application_id,
                str(output)
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=600,
            check=False
        )

    required = (
        "qualification.json",
        "baseline.json",
        "candidate.json"
    )

    if not all(
        (output / name).is_file()
        for name in required
    ):
        raise RuntimeError(
            "Benchmark evidence incomplete: "
            + str(output)
        )

    decision = verify_bundle(
        output,
        application,
        directory / "assurance.json"
    )

    if decision["status"] not in {
        "passed", "blocked"
    }:
        raise ValueError("Invalid performance decision")

    if (
        decision["status"] == "passed"
        and process.returncode != 0
    ):
        raise ValueError("Unexpected execution failure")

    if (
        decision["status"] == "blocked"
        and process.returncode not in {0, 1}
    ):
        raise ValueError("Unexpected benchmark exit status")

    assert decision["evidence_verified"] is True
    assert decision["deployment_authorized"] is False

    result = {
        "schema_version": 1,
        "execution_id": identifier,
        "application_id": application_id,
        "project_id": application["project_id"],
        "source_fingerprint": provenance["source_fingerprint"],
        "image_id": application["image_id"],
        "artifact_sha256": application["artifact_sha256"],
        "execution_approved": True,
        "benchmark_executed": True,
        "decision": decision,
        "evidence_directory": str(output.relative_to(ROOT)),
        "deployment_authorized": False,
        "automatic_changes_applied": False
    }

    (output / "execution.json").write_text(
        json.dumps(result, indent=2, allow_nan=False)
    )

    return result
