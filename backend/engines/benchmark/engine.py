"""CHRONOS controlled performance measurement engine."""

import gc
import hashlib
import json
import math
import platform
import statistics
import time
import tracemalloc

from applications.reference.dataset import generate_transactions
from applications.reference.engine import analyze_transactions


def percentile(samples, quantile):
    if not samples:
        raise ValueError("Samples cannot be empty")

    if not 0 <= quantile <= 100:
        raise ValueError("Invalid percentile")

    ordered = sorted(samples)

    position = (len(ordered) - 1) * quantile / 100

    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return ordered[lower]

    weight = position - lower

    return (
        ordered[lower] * (1 - weight)
        + ordered[upper] * weight
    )


def summarize(samples):

    if not samples or any(
        not math.isfinite(x) or x <= 0
        for x in samples
    ):
        raise ValueError("Invalid timing samples")

    mean = statistics.mean(samples)
    deviation = statistics.pstdev(samples)

    return {
        "sample_count": len(samples),
        "minimum_ms": min(samples),
        "maximum_ms": max(samples),
        "mean_ms": mean,
        "p50_ms": percentile(samples, 50),
        "p95_ms": percentile(samples, 95),
        "p99_ms": percentile(samples, 99),
        "stddev_ms": deviation,
        "coefficient_of_variation_pct": (
            deviation / mean * 100
        )
    }


def fingerprint(result):

    payload = json.dumps(
        result,
        sort_keys=True,
        separators=(",", ":")
    ).encode()

    return hashlib.sha256(payload).hexdigest()


def benchmark(size, repetitions=40, warmups=5):

    if type(size) is not int or size <= 0:
        raise ValueError("Workload must be positive")

    if type(repetitions) is not int or repetitions < 10:
        raise ValueError("At least 10 repetitions required")

    if type(warmups) is not int or warmups < 1:
        raise ValueError("At least one warm-up required")

    workload = generate_transactions(size)

    expected_total = sum(
        item["amount_cents"] for item in workload
    )

    expected_categories = {}

    for item in workload:

        category = item["category"]

        if category not in expected_categories:
            expected_categories[category] = {
                "count": 0,
                "total_cents": 0
            }

        expected_categories[category]["count"] += 1
        expected_categories[category]["total_cents"] += (
            item["amount_cents"]
        )

    expected = {
        "transaction_count": size,
        "total_cents": expected_total,
        "categories": expected_categories
    }

    expected_hash = fingerprint(expected)

    def validate(result):
        if fingerprint(result) != expected_hash:
            raise RuntimeError(
                "Incorrect or inconsistent workload output"
            )

    # Warm-up executions are excluded from measurements.
    for _ in range(warmups):
        validate(analyze_transactions(workload))

    samples = []

    gc.collect()

    # Allocation tracing is deliberately disabled while
    # measuring latency to avoid instrumentation overhead.
    for _ in range(repetitions):

        started = time.perf_counter_ns()

        result = analyze_transactions(workload)

        elapsed = time.perf_counter_ns() - started

        validate(result)

        samples.append(elapsed / 1_000_000)

    latency = summarize(samples)

    # Memory measurement is a separate execution.
    del result
    gc.collect()

    tracemalloc.start()

    try:
        result = analyze_transactions(workload)

        current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    validate(result)

    variability = latency[
        "coefficient_of_variation_pct"
    ]

    return {
        "workload_size": size,
        "warmups": warmups,
        "repetitions": repetitions,
        "latency": latency,
        "samples_ms": samples,
        "throughput_transactions_per_second": (
            size / (latency["p50_ms"] / 1000)
        ),
        "memory": {
            "measurement": "python-traced-allocations",
            "current_bytes": current,
            "peak_bytes": peak
        },
        "correctness": {
            "status": "verified",
            "result_sha256": expected_hash
        },
        "measurement_quality": {
            "status": (
                "stable"
                if variability <= 15
                else "noisy"
            ),
            "variability_pct": variability,
            "noise_threshold_pct": 15
        }
    }


def environment():

    return {
        "python_version": platform.python_version(),
        "python_implementation": (
            platform.python_implementation()
        ),
        "operating_system": platform.system(),
        "architecture": platform.machine(),
        "timer": "perf_counter_ns"
    }
