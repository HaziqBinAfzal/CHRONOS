"""Performance qualification for an exact application artifact."""

import hashlib
import json
import math
import statistics
import subprocess
import time

from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "storage/verification/final-performance"

BASELINE = "4ba383835d0f4966"
CANDIDATE = "44a519e37100484d"

WORKLOADS = (1000, 10000, 100000)

POLICY = {
    "p50_increase_pct": 25,
    "p95_increase_pct": 35,
    "throughput_decrease_pct": 20,
    "memory_increase_pct": 30,
    "maximum_cv_pct": 15
}


def digest(path):

    with path.open("rb") as stream:
        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def inspect(image):

    return subprocess.check_output(
        [
            "docker", "image", "inspect",
            image, "--format", "{{.Id}}"
        ],
        text=True,
        timeout=15
    ).strip()


def application(application_id):

    directory = (
        ROOT / "storage/application-releases"
        / application_id
    )

    data = json.loads(
        (directory / "application.json").read_text()
    )

    assert data["application_id"] == application_id
    assert data["status"] == "candidate-verified"
    assert data["deployment_authorized"] is False

    artifact = directory / "application.tar.gz"

    assert artifact.is_file()
    assert not artifact.is_symlink()

    assert digest(artifact) == data["artifact_sha256"]

    assert (
        artifact.stat().st_size
        == data["artifact_bytes"]
    )

    assert (
        inspect(data["image_tag"])
        == data["image_id"]
    )

    return data


BENCHMARK = r'''
import hashlib
import json
import math
import statistics
import time
import tracemalloc
import subprocess
import sys
import urllib.request

from applications.reference.dataset import (
    generate_transactions
)

from applications.reference.engine import (
    analyze_transactions
)


def fingerprint(value):

    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False
        ).encode()
    ).hexdigest()


def percentile(values, percentile):

    ordered = sorted(values)

    position = (
        (len(ordered) - 1)
        * percentile
        / 100
    )

    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return ordered[lower]

    return (
        ordered[lower]
        + (ordered[upper] - ordered[lower])
        * (position - lower)
    )


def measure(operation, count):

    expected = fingerprint(operation())

    for _ in range(3):
        assert fingerprint(operation()) == expected

    durations = []

    for _ in range(25):

        started = time.perf_counter_ns()

        result = operation()

        elapsed = (
            time.perf_counter_ns() - started
        ) / 1_000_000

        assert fingerprint(result) == expected

        durations.append(elapsed)

    tracemalloc.start()

    result = operation()

    _, peak = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert fingerprint(result) == expected

    p50 = statistics.median(durations)

    cv = (
        statistics.stdev(durations)
        / statistics.mean(durations)
        * 100
    )

    return {
        "records": count,
        "warmups": 3,
        "repetitions": 25,
        "p50_ms": p50,
        "p95_ms": percentile(durations, 95),
        "p99_ms": percentile(durations, 99),
        "throughput_records_per_second": (
            count / (p50 / 1000)
        ),
        "peak_python_allocation_bytes": peak,
        "cv_pct": cv,
        "output_sha256": expected,
        "samples_ms": durations
    }


results = {}

for size in (1000, 10000, 100000):

    records = generate_transactions(size)

    assert len(records) == size

    results[str(size)] = measure(
        lambda: analyze_transactions(records),
        size
    )


# Test the actual HTTP service inside the same isolated
# container. No host ports or external network access.

server = subprocess.Popen(
    [sys.executable, "-m", "applications.reference.server"],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL
)

try:

    def request(route):

        with urllib.request.urlopen(
            "http://127.0.0.1:8080" + route,
            timeout=5
        ) as response:

            assert response.status == 200

            return json.load(response)

    for _ in range(50):

        try:

            health = request("/health")

            if health.get("status") == "ok":
                break

        except OSError:
            time.sleep(0.2)

    else:
        raise RuntimeError("HTTP service did not start")

    results["http-10000"] = measure(
        lambda: request("/api/analytics"),
        10000
    )

    results["http_matches_engine"] = (
        results["http-10000"]["output_sha256"]
        == results["10000"]["output_sha256"]
    )

    assert results["http_matches_engine"]

finally:

    server.terminate()

    try:
        server.wait(timeout=5)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()

print(json.dumps(results, allow_nan=False))
'''


def benchmark(data):

    print(
        "[BENCHMARK]",
        data["application_id"],
        flush=True
    )

    # Use the recorded image identity, not a floating tag.
    result = subprocess.run(
        [
            "docker", "run",
            "--rm", "-i",
            "--pull", "never",
            "--network", "none",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--user", "10001:10001",
            "--cpus", "2",
            "--memory", "256m",
            "--pids-limit", "64",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m",
            "-e", "PYTHONDONTWRITEBYTECODE=1",
            "--entrypoint", "python",
            data["image_id"],
            "-"
        ],
        input=BENCHMARK,
        text=True,
        capture_output=True,
        timeout=180
    )

    if result.returncode:
        raise RuntimeError(result.stderr[-4000:])

    measurements = json.loads(result.stdout)

    assert measurements["http_matches_engine"] is True

    assert (
        inspect(data["image_tag"])
        == data["image_id"]
    )

    return measurements


def percentage(before, after):

    if before <= 0:
        raise ValueError("Invalid baseline measurement")

    return (after - before) / before * 100


def compare(baseline, candidate):

    decisions = []

    for name in ("1000", "10000", "100000", "http-10000"):

        a = baseline[name]
        b = candidate[name]

        changes = {
            "p50_increase_pct": percentage(
                a["p50_ms"], b["p50_ms"]
            ),
            "p95_increase_pct": percentage(
                a["p95_ms"], b["p95_ms"]
            ),
            "throughput_decrease_pct": -percentage(
                a["throughput_records_per_second"],
                b["throughput_records_per_second"]
            ),
            "memory_increase_pct": percentage(
                a["peak_python_allocation_bytes"],
                b["peak_python_allocation_bytes"]
            ),
            "maximum_cv_pct": max(
                a["cv_pct"], b["cv_pct"]
            )
        }

        failures = [
            key
            for key, value in changes.items()
            if value > POLICY[key]
        ]

        correctness = (
            a["output_sha256"]
            == b["output_sha256"]
        )

        if not correctness:
            failures.append("functional_output_mismatch")

        decision = {
            "workload": name,
            "baseline_p50_ms": a["p50_ms"],
            "candidate_p50_ms": b["p50_ms"],
            "baseline_p95_ms": a["p95_ms"],
            "candidate_p95_ms": b["p95_ms"],
            "changes_pct": changes,
            "functional_output_match": correctness,
            "blocking_reasons": failures,
            "status": "passed" if not failures else "blocked"
        }

        decisions.append(decision)

        print(json.dumps(decision, indent=2))

    return decisions


def main():

    OUTPUT.mkdir(
        parents=True,
        exist_ok=True
    )

    baseline = application(BASELINE)
    candidate = application(CANDIDATE)

    assurance_path = (
        ROOT / "storage/application-releases"
        / CANDIDATE / "assurance.json"
    )

    assurance = json.loads(
        assurance_path.read_text()
    )

    assert (
        assurance["status"]
        == "artifact-assurance-passed"
    )

    assert assurance["application_id"] == CANDIDATE
    assert assurance["deployment_authorized"] is False

    assert (
        assurance["image_id"]
        == candidate["image_id"]
    )

    assert (
        assurance["artifact_sha256"]
        == candidate["artifact_sha256"]
    )

    print("[PASS] Exact candidate identity verified")
    print("[PASS] Artifact integrity verified")
    print("[PASS] Native assurance identity matched")

    started = time.monotonic()

    original = benchmark(baseline)
    hardened = benchmark(candidate)

    decisions = compare(original, hardened)

    # Recheck both artifacts after benchmarking.
    for data in (baseline, candidate):

        verified = application(data["application_id"])

        assert (
            verified["artifact_sha256"]
            == data["artifact_sha256"]
        )

        assert verified["image_id"] == data["image_id"]

    passed = all(
        item["status"] == "passed"
        for item in decisions
    )

    report = {
        "schema_version": 1,
        "generated_at": (
            datetime.now(timezone.utc).isoformat()
        ),
        "duration_seconds": round(
            time.monotonic() - started, 3
        ),
        "application_id": CANDIDATE,
        "release_id": candidate["release_id"],
        "image_id": candidate["image_id"],
        "artifact_sha256": candidate["artifact_sha256"],
        "assurance_sha256": digest(assurance_path),
        "baseline_application_id": BASELINE,
        "baseline_image_id": baseline["image_id"],
        "baseline_artifact_sha256": (
            baseline["artifact_sha256"]
        ),
        "policy": POLICY,
        "workloads": decisions,
        "measured_executions": 200,
        "status": "passed" if passed else "blocked",
        "deployment_authorized": False,
        "limitations": [
            "Sequential same-host measurements.",
            "Functional equivalence is not an independent correctness oracle.",
            "Memory metric measures traced Python allocations, not total RSS.",
            "Throughput is derived from median workload latency.",
            "Baseline used only for isolated comparison.",
            "Performance qualification does not authorize deployment."
        ]
    }

    for name, data in (
        ("baseline.json", original),
        ("candidate.json", hardened),
        ("qualification.json", report)
    ):

        path = OUTPUT / name

        path.write_text(
            json.dumps(data, indent=2, allow_nan=False)
        )

        path.chmod(0o600)

    print("\n=== FINAL PERFORMANCE DECISION ===")

    print(json.dumps(report, indent=2))

    if not passed:
        raise SystemExit(
            "Performance qualification blocked. Review measurements."
        )

    print("[PASS] Exact governed candidate performance qualified")
    print("[PASS] Deployment remains unauthorized")


if __name__ == "__main__":
    main()
