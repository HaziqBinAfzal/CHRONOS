"""Controlled profiling of reference application HTTP overhead."""

import hashlib
import json
import statistics
import subprocess
import time

from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "storage/verification/http-optimization"

APPLICATIONS = {
    "baseline": "4ba383835d0f4966",
    "candidate": "44a519e37100484d"
}

PROFILE = r'''
import json
import hashlib
import statistics
import subprocess
import sys
import time
import urllib.request
import inspect

from applications.reference.dataset import generate_transactions
from applications.reference.engine import analyze_transactions
from applications.reference import server

def measure(fn, repeats=50):

    for _ in range(10):
        fn()

    samples = []

    for _ in range(repeats):

        started = time.perf_counter_ns()

        fn()

        samples.append(
            (time.perf_counter_ns() - started) / 1e6
        )

    ordered = sorted(samples)

    return {
        "p50_ms": statistics.median(samples),
        "p95_ms": ordered[int((len(ordered)-1)*0.95)],
        "cv_pct": (
            statistics.stdev(samples)
            / statistics.mean(samples) * 100
        ),
        "samples_ms": samples
    }

records = generate_transactions(10000)

result = analyze_transactions(records)

def fingerprint(value):

    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":")
        ).encode()
    ).hexdigest()

metrics = {
    "dataset_generation": measure(
        lambda: generate_transactions(10000)
    ),
    "analytics_engine": measure(
        lambda: analyze_transactions(records)
    ),
    "json_serialization": measure(
        lambda: json.dumps(result).encode()
    ),
    "complete_computation": measure(
        lambda: json.dumps(
            analyze_transactions(
                generate_transactions(10000)
            )
        ).encode()
    )
}

process = subprocess.Popen(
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
            if request("/health")["status"] == "ok":
                break
        except OSError:
            time.sleep(0.2)

    else:
        raise RuntimeError("HTTP server unavailable")

    assert fingerprint(
        request("/api/analytics")
    ) == fingerprint(result)

    metrics["http_health"] = measure(
        lambda: request("/health")
    )

    metrics["http_analytics"] = measure(
        lambda: request("/api/analytics")
    )

finally:

    process.terminate()

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

print(json.dumps({
    "metrics": metrics,
    "functional_sha256": fingerprint(result),
    "python_version": sys.version,
    "server_source": inspect.getsource(server)
}, allow_nan=False))
'''

def load_application(application_id):

    directory = (
        ROOT / "storage/application-releases"
        / application_id
    )

    record = json.loads(
        (directory / "application.json").read_text()
    )

    assert record["application_id"] == application_id
    assert record["deployment_authorized"] is False

    with (directory / "application.tar.gz").open("rb") as stream:

        digest = hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()

    assert digest == record["artifact_sha256"]

    identity = subprocess.check_output(
        [
            "docker", "image", "inspect",
            record["image_tag"],
            "--format", "{{.Id}}"
        ],
        text=True,
        timeout=15
    ).strip()

    assert identity == record["image_id"]

    return record


def run_profile(record):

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
            record["image_id"],
            "-"
        ],
        input=PROFILE,
        text=True,
        capture_output=True,
        timeout=180
    )

    if result.returncode:
        raise RuntimeError(result.stderr[-4000:])

    return json.loads(result.stdout)


def main():

    OUTPUT.mkdir(parents=True, exist_ok=True)

    applications = {
        name: load_application(identifier)
        for name, identifier in APPLICATIONS.items()
    }

    print("[PASS] Both exact artifact identities verified")

    runs = {
        "baseline": [],
        "candidate": []
    }

    # Reverse execution order on alternating rounds.
    # Retain every measurement rather than selecting
    # only the fastest result.

    orders = [
        ("baseline", "candidate"),
        ("candidate", "baseline"),
        ("baseline", "candidate"),
        ("candidate", "baseline")
    ]

    for index, order in enumerate(orders, 1):

        print(
            "[ROUND]", index, order,
            flush=True
        )

        for name in order:

            result = run_profile(applications[name])

            runs[name].append(result)

            print(
                "[MEASURED]",
                name,
                "HTTP P50:",
                result["metrics"]["http_analytics"]["p50_ms"],
                flush=True
            )

    fingerprints = {
        run["functional_sha256"]
        for group in runs.values()
        for run in group
    }

    assert len(fingerprints) == 1

    print("[PASS] All functional outputs match")

    comparisons = {}

    for metric in runs["baseline"][0]["metrics"]:

        baseline = statistics.median(
            run["metrics"][metric]["p50_ms"]
            for run in runs["baseline"]
        )

        candidate = statistics.median(
            run["metrics"][metric]["p50_ms"]
            for run in runs["candidate"]
        )

        comparisons[metric] = {
            "baseline_p50_ms": baseline,
            "candidate_p50_ms": candidate,
            "absolute_increase_ms": candidate - baseline,
            "increase_pct": (
                (candidate - baseline) / baseline * 100
            ),
            "baseline_round_medians_ms": [
                run["metrics"][metric]["p50_ms"]
                for run in runs["baseline"]
            ],
            "candidate_round_medians_ms": [
                run["metrics"][metric]["p50_ms"]
                for run in runs["candidate"]
            ]
        }

    http = comparisons["http_analytics"]

    throughput_loss = (
        1 - http["baseline_p50_ms"]
        / http["candidate_p50_ms"]
    ) * 100

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "applications": applications,
        "rounds_per_image": 4,
        "samples_per_metric_per_round": 50,
        "total_measured_http_analytics_requests": 400,
        "functional_output_match": True,
        "comparisons": comparisons,
        "http_median_increase_pct": http["increase_pct"],
        "http_throughput_decrease_pct": throughput_loss,
        "http_median_threshold_met": http["increase_pct"] <= 25,
        "http_throughput_threshold_met": throughput_loss <= 20,
        "deployment_authorized": False,
        "scope": "Diagnostic profiling only; not release approval"
    }

    for name, data in (
        ("raw-profiles.json", runs),
        ("comparison.json", report)
    ):

        target = OUTPUT / name

        target.write_text(
            json.dumps(data, indent=2, allow_nan=False)
        )

        target.chmod(0o600)

    print("\n=== HTTP COMPONENT COMPARISON ===")

    for metric, values in comparisons.items():

        print(
            f"{metric:25s} "
            f"baseline={values['baseline_p50_ms']:.4f}ms "
            f"candidate={values['candidate_p50_ms']:.4f}ms "
            f"change={values['increase_pct']:+.2f}%"
        )

    print("\n=== ACTUAL APPLICATION SERVER SOURCE ===")

    print(runs["candidate"][0]["server_source"])

    print("\n=== CURRENT LOCAL APPLICATION SOURCE ===")

    print(
        (ROOT / "applications/reference/server.py").read_text()
    )

    print("\n=== HTTP DIAGNOSTIC DECISION ===")

    print(json.dumps({
        "http_median_increase_pct": http["increase_pct"],
        "http_throughput_decrease_pct": throughput_loss,
        "median_threshold_met": report["http_median_threshold_met"],
        "throughput_threshold_met": report["http_throughput_threshold_met"],
        "functional_output_match": True,
        "deployment_authorized": False
    }, indent=2))

    print("[PASS] Controlled profiling complete")


if __name__ == "__main__":
    main()
