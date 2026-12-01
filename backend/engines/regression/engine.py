"""CHRONOS evidence-based regression decisions."""

import math


REQUIRED_POLICY = (
    "p50_increase_pct",
    "p95_increase_pct",
    "throughput_reduction_pct",
    "memory_increase_pct",
    "maximum_variability_pct"
)


def positive(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError("Invalid measurement")

    return value


def percentage_change(before, after):
    before = positive(before)
    after = positive(after)

    return (after - before) / before * 100


def validate_policy(policy):
    for key in REQUIRED_POLICY:
        value = positive(policy[key])

        if value > 100:
            raise ValueError(
                "Threshold exceeds 100 percent"
            )


def index_results(report):
    results = {}

    for result in report["results"]:
        size = result["workload_size"]

        if type(size) is not int or size <= 0:
            raise ValueError("Invalid workload")

        if size in results:
            raise ValueError("Duplicate workload")

        results[size] = result

    if not results:
        raise ValueError("No benchmark results")

    return results


def compare(baseline, candidate, policy):

    validate_policy(policy)

    blockers = []
    comparisons = []
    findings = []

    if (
        baseline["schema_version"]
        != candidate["schema_version"]
    ):
        blockers.append("Incompatible report schema")

    if baseline["environment"] != candidate["environment"]:
        blockers.append("Execution environments differ")

    baseline_provenance = baseline["provenance"]
    candidate_provenance = candidate["provenance"]

    for field in (
        "cpu_limit",
        "memory_limit_mib",
        "network"
    ):
        if (
            baseline_provenance[field]
            != candidate_provenance[field]
        ):
            blockers.append(
                "Execution constraint differs: " + field
            )

    before = index_results(baseline)
    after = index_results(candidate)

    if before.keys() != after.keys():
        blockers.append("Workload sets differ")

    for size in sorted(before.keys() & after.keys()):

        b = before[size]
        c = after[size]

        if (
            b["repetitions"] != c["repetitions"]
            or b["warmups"] != c["warmups"]
        ):
            blockers.append(
                f"{size}: benchmark configuration differs"
            )

        if (
            b["correctness"]["status"] != "verified"
            or c["correctness"]["status"] != "verified"
            or b["correctness"]["result_sha256"]
            != c["correctness"]["result_sha256"]
        ):
            blockers.append(
                f"{size}: output correctness mismatch"
            )

        for label, result in (
            ("baseline", b),
            ("candidate", c)
        ):
            variation = result["latency"][
                "coefficient_of_variation_pct"
            ]

            if (
                not math.isfinite(variation)
                or variation < 0
                or variation > policy[
                    "maximum_variability_pct"
                ]
            ):
                blockers.append(
                    f"{size}: {label} measurements are noisy"
                )

        p50 = percentage_change(
            b["latency"]["p50_ms"],
            c["latency"]["p50_ms"]
        )

        p95 = percentage_change(
            b["latency"]["p95_ms"],
            c["latency"]["p95_ms"]
        )

        throughput = -percentage_change(
            b["throughput_transactions_per_second"],
            c["throughput_transactions_per_second"]
        )

        memory = percentage_change(
            b["memory"]["peak_bytes"],
            c["memory"]["peak_bytes"]
        )

        metrics = (
            (
                "P50 latency increase",
                p50,
                policy["p50_increase_pct"]
            ),
            (
                "P95 latency increase",
                p95,
                policy["p95_increase_pct"]
            ),
            (
                "Throughput reduction",
                throughput,
                policy["throughput_reduction_pct"]
            ),
            (
                "Peak traced memory increase",
                memory,
                policy["memory_increase_pct"]
            )
        )

        comparisons.append({
            "workload_size": size,
            "baseline": {
                "p50_ms": b["latency"]["p50_ms"],
                "p95_ms": b["latency"]["p95_ms"],
                "throughput": b[
                    "throughput_transactions_per_second"
                ],
                "peak_memory_bytes": b[
                    "memory"
                ]["peak_bytes"]
            },
            "candidate": {
                "p50_ms": c["latency"]["p50_ms"],
                "p95_ms": c["latency"]["p95_ms"],
                "throughput": c[
                    "throughput_transactions_per_second"
                ],
                "peak_memory_bytes": c[
                    "memory"
                ]["peak_bytes"]
            },
            "changes": [
                {
                    "metric": metric,
                    "change_pct": change,
                    "threshold_pct": threshold,
                    "exceeded": change > threshold
                }
                for metric, change, threshold in metrics
            ]
        })

        for metric, change, threshold in metrics:

            if change > threshold:

                findings.append({
                    "workload_size": size,
                    "metric": metric,
                    "change_pct": change,
                    "threshold_pct": threshold,
                    "severity": (
                        "high"
                        if change >= threshold * 2
                        else "medium"
                    )
                })

    if blockers:
        status = "inconclusive"
    elif findings:
        status = "regression-detected"
    else:
        status = "passed"

    return {
        "schema_version": 1,
        "engine": "regression-intelligence",
        "status": status,
        "release_permitted": status == "passed",
        "policy": policy,
        "comparisons": comparisons,
        "findings": findings,
        "blocking_reasons": blockers
    }
