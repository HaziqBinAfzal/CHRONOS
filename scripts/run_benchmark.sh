#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

mkdir -p storage/benchmarks

IMAGE="chronos-benchmark:local"

docker build \
-f infrastructure/docker/benchmark.Dockerfile \
-t "$IMAGE" .

REPORT="$(mktemp storage/benchmarks/run-XXXXXXXX.json)"
TEMP="${REPORT}.tmp"

trap 'rm -f "$TEMP"' EXIT

if ! docker run --rm \
    --network none \
    --memory 512m \
    --memory-swap 512m \
    --cpus 1 \
    --pids-limit 64 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    "$IMAGE" \
    --sizes 1000 10000 100000 \
    --repetitions 40 \
    --warmups 5 > "$TEMP"
then
    rm -f "$REPORT"
    exit 1
fi

python3 - "$TEMP" "$REPORT" "$IMAGE" <<'PY'
import json
import sys
import subprocess
from pathlib import Path

source, destination, image = sys.argv[1:]

report = json.loads(Path(source).read_text())

commit = subprocess.run(
    ["git", "rev-parse", "HEAD"],
    capture_output=True,
    text=True
)

dirty = subprocess.check_output(
    ["git", "status", "--porcelain"],
    text=True
)

report["provenance"] = {
    "commit": (
        commit.stdout.strip()
        if commit.returncode == 0
        else None
    ),
    "working_tree_clean": not bool(dirty.strip()),
    "image_id": subprocess.check_output(
        ["docker", "image", "inspect",
         image, "--format", "{{.Id}}"],
        text=True
    ).strip(),
    "cpu_limit": 1,
    "memory_limit_mib": 512,
    "network": "none"
}

assert len(report["results"]) == 3

Path(destination).write_text(
    json.dumps(report, indent=2) + "\n"
)

print("\n=== CHRONOS PERFORMANCE REPORT ===")

for result in report["results"]:

    latency = result["latency"]

    print(
        f"\nWorkload: {result['workload_size']:,} transactions"
    )

    print(f"P50 latency: {latency['p50_ms']:.4f} ms")
    print(f"P95 latency: {latency['p95_ms']:.4f} ms")
    print(f"P99 latency: {latency['p99_ms']:.4f} ms")

    print(
        "Throughput: "
        f"{result['throughput_transactions_per_second']:,.0f}"
        " transactions/sec"
    )

    print(
        "Peak traced memory: "
        f"{result['memory']['peak_bytes'] / 1048576:.4f} MiB"
    )

    print(
        "Measurement variability: "
        f"{latency['coefficient_of_variation_pct']:.2f}%"
    )

    print(
        "Measurement quality:",
        result["measurement_quality"]["status"]
    )

    print(
        "Output correctness:",
        result["correctness"]["status"]
    )

print("\nReport:", destination)
print("=== PERFORMANCE MEASUREMENT COMPLETED ===")
PY
