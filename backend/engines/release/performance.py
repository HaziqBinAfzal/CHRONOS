"""Artifact-bound performance evidence validation."""

import hashlib
import json
import math
import statistics
import re

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

POLICY = {
    "p50_increase_pct": 25,
    "p95_increase_pct": 35,
    "throughput_decrease_pct": 20,
    "memory_increase_pct": 30,
    "maximum_cv_pct": 15
}

WORKLOADS = ("1000", "10000", "100000", "http-10000")

BASELINE = "4ba383835d0f4966"


def require(condition, message):

    if not condition:
        raise ValueError(message)


def read(path):

    require(
        not path.is_symlink()
        and not path.parent.is_symlink()
        and path.is_file(),
        "Invalid evidence path"
    )

    require(
        path.stat().st_size <= 16 * 1024 * 1024,
        "Evidence exceeds size limit"
    )

    data = json.loads(path.read_text())

    require(isinstance(data, dict), "Invalid evidence")

    return data


def digest(path):

    with path.open("rb") as stream:
        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def number(value, positive=False):

    require(
        type(value) in (int, float)
        and math.isfinite(value),
        "Invalid numeric measurement"
    )

    if positive:
        require(value > 0, "Nonpositive measurement")

    return value


def percentile(samples, percentile):

    values = sorted(samples)

    position = (len(values) - 1) * percentile / 100

    low = math.floor(position)
    high = math.ceil(position)

    return values[low] + (
        values[high] - values[low]
    ) * (position - low)


def measurement(record, workload):

    require(
        record["repetitions"] == 25
        and record["warmups"] == 3,
        "Invalid measurement protocol"
    )

    samples = record["samples_ms"]

    require(
        isinstance(samples, list)
        and len(samples) == 25,
        "Incomplete samples"
    )

    samples = [
        number(value, positive=True)
        for value in samples
    ]

    p50 = statistics.median(samples)

    p95 = percentile(samples, 95)

    cv = (
        statistics.stdev(samples)
        / statistics.mean(samples) * 100
    )

    count = (
        10000 if workload == "http-10000"
        else int(workload)
    )

    require(
        record["records"] == count,
        "Workload size mismatch"
    )

    throughput = count / (p50 / 1000)

    memory = number(
        record["peak_python_allocation_bytes"],
        positive=True
    )

    fingerprint = record["output_sha256"]

    require(
        isinstance(fingerprint, str)
        and re.fullmatch(r"[a-f0-9]{64}", fingerprint),
        "Invalid output fingerprint"
    )

    for key, value in (
        ("p50_ms", p50),
        ("p95_ms", p95),
        ("cv_pct", cv),
        ("throughput_records_per_second", throughput)
    ):

        require(
            math.isclose(
                number(record[key]),
                value,
                rel_tol=1e-9,
                abs_tol=1e-9
            ),
            "Measurement summary mismatch: " + key
        )

    return {
        "p50": p50,
        "p95": p95,
        "cv": cv,
        "throughput": throughput,
        "memory": memory,
        "fingerprint": fingerprint
    }


def percentage(before, after):

    return (after - before) / before * 100


def evaluate(report, baseline, candidate):

    require(
        report.get("schema_version") == 1,
        "Unsupported performance schema"
    )

    require(
        report.get("policy") == POLICY,
        "Performance policy mismatch"
    )

    require(
        report.get("deployment_authorized") is False,
        "Unauthorized deployment claim"
    )

    require(
        report.get("measured_executions") == 200,
        "Unexpected execution count"
    )

    workloads = report["workloads"]

    require(
        isinstance(workloads, list)
        and len(workloads) == len(WORKLOADS),
        "Missing workload evidence"
    )

    require(
        tuple(item["workload"] for item in workloads)
        == WORKLOADS,
        "Workload identity mismatch"
    )

    for record in (baseline, candidate):

        require(
            record.get("http_matches_engine") is True,
            "HTTP correctness not verified"
        )

        require(
            record["10000"]["output_sha256"]
            == record["http-10000"]["output_sha256"],
            "HTTP output mismatch"
        )

    decisions = []

    for item in workloads:

        name = item["workload"]

        a = measurement(baseline[name], name)
        b = measurement(candidate[name], name)

        changes = {
            "p50_increase_pct": percentage(
                a["p50"], b["p50"]
            ),
            "p95_increase_pct": percentage(
                a["p95"], b["p95"]
            ),
            "throughput_decrease_pct": -percentage(
                a["throughput"], b["throughput"]
            ),
            "memory_increase_pct": percentage(
                a["memory"], b["memory"]
            ),
            "maximum_cv_pct": max(a["cv"], b["cv"])
        }

        blockers = [
            key for key, limit in POLICY.items()
            if changes[key] > limit
        ]

        correct = a["fingerprint"] == b["fingerprint"]

        if not correct:
            blockers.append("functional_output_mismatch")

        status = "blocked" if blockers else "passed"

        require(
            item["status"] == status,
            "Reported workload decision mismatch"
        )

        require(
            item["blocking_reasons"] == blockers,
            "Reported blockers mismatch"
        )

        require(
            item["functional_output_match"] is correct,
            "Reported correctness mismatch"
        )

        for key, value in changes.items():

            require(
                math.isclose(
                    number(item["changes_pct"][key]),
                    value,
                    rel_tol=1e-9,
                    abs_tol=1e-9
                ),
                "Reported policy metric mismatch"
            )

        decisions.append({
            "workload": name,
            "status": status,
            "changes_pct": changes,
            "blocking_reasons": blockers,
            "functional_output_match": correct,
            "baseline_p50_ms": a["p50"],
            "candidate_p50_ms": b["p50"]
        })

    status = (
        "passed"
        if all(
            item["status"] == "passed"
            for item in decisions
        )
        else "blocked"
    )

    require(
        report["status"] == status,
        "Reported qualification decision mismatch"
    )

    return {
        "status": status,
        "workloads": decisions,
        "passed_workloads": sum(
            item["status"] == "passed"
            for item in decisions
        ),
        "total_workloads": len(decisions),
        "measured_executions": 200,
        "deployment_authorized": False
    }


def verify_identity(report, application, assurance_path):

    for key in (
        "application_id",
        "release_id",
        "image_id",
        "artifact_sha256"
    ):

        require(
            report.get(key) == application.get(key)
            and bool(application.get(key)),
            "Application identity mismatch: " + key
        )

    require(
        application.get("deployment_authorized") is False,
        "Invalid application authorization"
    )

    require(
        report.get("baseline_application_id") == BASELINE,
        "Unexpected comparison baseline"
    )

    require(
        report.get("assurance_sha256")
        == digest(assurance_path),
        "Assurance evidence changed"
    )

    assurance = read(assurance_path)

    for key in (
        "application_id",
        "release_id",
        "image_id",
        "artifact_sha256"
    ):

        require(
            assurance.get(key) == application.get(key),
            "Assurance identity mismatch"
        )

    require(
        assurance.get("status")
        == "artifact-assurance-passed",
        "Security assurance unavailable"
    )

    require(
        assurance.get("deployment_authorized") is False,
        "Invalid assurance authorization"
    )


def verify_bundle(directory, application, assurance_path):

    report = read(directory / "qualification.json")

    verify_identity(
        report, application, assurance_path
    )

    baseline_record = read(
        ROOT / "storage/application-releases"
        / BASELINE / "application.json"
    )

    require(
        report["baseline_image_id"]
        == baseline_record["image_id"],
        "Baseline image identity mismatch"
    )

    require(
        report["baseline_artifact_sha256"]
        == baseline_record["artifact_sha256"],
        "Baseline artifact identity mismatch"
    )

    baseline = read(directory / "baseline.json")
    candidate = read(directory / "candidate.json")

    result = evaluate(report, baseline, candidate)

    result["application_id"] = application["application_id"]

    result["qualification_sha256"] = digest(
        directory / "qualification.json"
    )

    result["baseline_measurements_sha256"] = digest(
        directory / "baseline.json"
    )

    result["candidate_measurements_sha256"] = digest(
        directory / "candidate.json"
    )

    result["generated_at"] = report["generated_at"]

    result["evidence_verified"] = True

    result["limitations"] = [
        "Recorded local measurements; not signed attestation.",
        "Historical performance evidence.",
        "No deployment authorization."
    ]

    return result


def performance_decision(directory, application):

    evidence = directory / "performance"

    if not evidence.exists():

        return {
            "status": "unverified",
            "reason": "No artifact-bound performance evidence",
            "evidence_verified": False,
            "deployment_authorized": False
        }

    try:

        require(
            not evidence.is_symlink(),
            "Evidence symlink rejected"
        )

        return verify_bundle(
            evidence,
            application,
            directory / "assurance.json"
        )

    except (
        OSError, ValueError, TypeError,
        KeyError, ZeroDivisionError, OverflowError
    ) as error:

        return {
            "status": "unverified",
            "reason": str(error),
            "evidence_verified": False,
            "deployment_authorized": False
        }
