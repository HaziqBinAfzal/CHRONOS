"""Read-only CHRONOS reference performance evidence."""

import hashlib
import json
import math
import os
import tempfile

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import ROOT

STORAGE = ROOT / "storage"

TARGET = (
    ROOT / "frontend/dist/chronos-v3/performance.json"
)


def read(path):

    if path.is_symlink():
        raise ValueError("Symlink rejected")

    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Report exceeds size limit")

    return json.loads(path.read_text())


def numeric(value):

    if (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    ):
        return value

    return None


def fingerprint(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def benchmark(path, label=None):

    data = read(path)

    if not isinstance(data.get("results"), list):
        raise ValueError("Invalid benchmark report")

    results = []

    for item in data["results"]:

        size = item.get("workload_size")

        if type(size) is not int or size <= 0:
            continue

        latency = item.get("latency") or {}
        memory = item.get("memory") or {}
        correctness = item.get("correctness") or {}

        results.append({
            "workload_size": size,
            "repetitions": item.get("repetitions"),
            "warmups": item.get("warmups"),
            "p50_ms": numeric(
                latency.get("p50_ms")
            ),
            "p95_ms": numeric(
                latency.get("p95_ms")
            ),
            "p99_ms": numeric(
                latency.get("p99_ms")
            ),
            "variability_pct": numeric(
                latency.get(
                    "coefficient_of_variation_pct"
                )
            ),
            "throughput": numeric(
                item.get(
                    "throughput_transactions_per_second"
                )
            ),
            "peak_memory_bytes": numeric(
                memory.get("peak_bytes")
            ),
            "correctness": correctness.get("status")
        })

    if not results:
        raise ValueError("No valid workload measurements")

    results.sort(
        key=lambda item: item["workload_size"]
    )

    return {
        "id": path.stem,
        "label": label or path.stem,
        "timestamp": data.get(
            "timestamp", data.get("created_at")
        ),
        "source": str(path.relative_to(ROOT)),
        "report_sha256": fingerprint(path),
        "scope": "CHRONOS reference application",
        "results": results
    }


def regression(path, label):

    data = read(path)

    if data.get("engine") != "regression-intelligence":
        raise ValueError("Invalid regression report")

    comparisons = []

    for item in data.get("comparisons", []):

        comparisons.append({
            "workload_size": item.get("workload_size"),
            "baseline": {
                key: numeric(value)
                for key, value in item.get(
                    "baseline", {}
                ).items()
            },
            "candidate": {
                key: numeric(value)
                for key, value in item.get(
                    "candidate", {}
                ).items()
            },
            "changes": [
                {
                    "metric": value.get("metric"),
                    "change_pct": value.get("change_pct"),
                    "threshold_pct": value.get(
                        "threshold_pct"
                    ),
                    "exceeded": value.get("exceeded")
                }
                for value in item.get("changes", [])
            ]
        })

    return {
        "id": path.stem,
        "label": label,
        "source": str(path.relative_to(ROOT)),
        "report_sha256": fingerprint(path),
        "status": data.get("status"),
        "release_permitted": data.get(
            "release_permitted"
        ),
        "comparisons": comparisons,
        "finding_count": len(
            data.get("findings") or []
        ),
        "blocking_reasons": data.get(
            "blocking_reasons", []
        ),
        "timestamp": data.get("timestamp")
    }


def investigation(path):

    data = read(path)

    permitted = (
        "investigation_id",
        "status",
        "culprit_commit",
        "first_bad_commit",
        "confirmed_good_parent",
        "known_good",
        "known_bad",
        "commit_subject",
        "parent_commit",
        "baseline_commit",
        "candidate_commit",
        "confirmed",
        "duration_seconds",
        "parent_p50_ms",
        "culprit_p50_ms",
        "baseline_p50_ms",
        "candidate_p50_ms",
        "slowdown_ratio",
        "timestamp",
        "created_at"
    )

    metadata = {}

    for key in permitted:

        value = data.get(key)

        if type(value) in (
            str, int, float, bool
        ):
            metadata[key] = value

    parent = data.get("confirmed_good_parent")

    if isinstance(parent, str):
        metadata["parent_commit"] = parent

    verification = data.get("verification")

    if isinstance(verification, dict):
        for key in ("predecessor", "suspected_commit"):
            value = verification.get(key)
            if isinstance(value, str):
                metadata[key] = value

    changed = data.get("changed_files")

    if isinstance(changed, list):
        metadata["changed_files"] = ", ".join(
            item for item in changed
            if isinstance(item, str)
        )[:2000]

    return {
        "source": str(path.relative_to(ROOT)),
        "report_sha256": fingerprint(path),
        "metadata": metadata
    }


def publish(value):

    TARGET.parent.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        prefix=".performance-",
        dir=TARGET.parent
    )

    try:

        with os.fdopen(fd, "w") as output:

            json.dump(
                value,
                output,
                ensure_ascii=True,
                allow_nan=False
            )

        os.replace(temporary, TARGET)

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def export():

    baseline = benchmark(
        STORAGE / "baselines/reference-good.json",
        "Known-good reference baseline"
    )

    benchmarks = [baseline]
    seen = {baseline["report_sha256"]}

    candidates = [
        (
            STORAGE / "verification/degraded-candidate.json",
            "Controlled regression demonstration"
        )
    ]

    candidates.extend(
        (path, None)
        for path in sorted(
            (STORAGE / "benchmarks").glob("*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True
        )[:30]
    )

    for path, label in candidates:

        try:

            report = benchmark(path, label)

            if report["report_sha256"] in seen:
                continue

            benchmarks.append(report)
            seen.add(report["report_sha256"])

        except (
            OSError, ValueError,
            TypeError, KeyError
        ):

            continue

    regressions = []

    paths = [
        (
            STORAGE / "verification/regression-result.json",
            "Controlled regression acceptance"
        )
    ]

    paths.extend(
        (path, path.parent.name)
        for path in sorted(
            (STORAGE / "pipelines").glob(
                "*/regression.json"
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True
        )[:30]
    )

    paths.extend(
        (path, path.stem)
        for path in sorted(
            (STORAGE / "regressions").glob("*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True
        )[:30]
    )

    for path, label in paths:

        try:

            regressions.append(
                regression(path, label)
            )

        except (
            OSError, ValueError,
            TypeError, KeyError
        ):

            continue

    investigations = []

    folder = STORAGE / "investigations"

    for path in sorted(
        list(folder.glob("*.json")) +
        list((STORAGE / "verification").glob(
            "investigation-*/investigation.json"
        )),
        key=lambda path: path.stat().st_mtime,
        reverse=True
    )[:20]:

        try:

            investigations.append(
                investigation(path)
            )

        except (
            OSError, ValueError,
            TypeError, KeyError
        ):

            continue

    policy = read(
        ROOT / "config/regression-policy.json"
    )

    result = {
        "schema_version": 1,
        "scope": "CHRONOS reference application",
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "read_only": True,
        "deployment_authorized": False,
        "policy": policy,
        "benchmarks": benchmarks,
        "regressions": regressions,
        "investigations": investigations
    }

    publish(result)

    print(
        "[PASS] Benchmark reports:",
        len(benchmarks)
    )

    print(
        "[PASS] Regression decisions:",
        len(regressions)
    )

    print(
        "[INFO] Investigation metadata records:",
        len(investigations)
    )

    for item in baseline["results"]:

        print(
            "BASELINE:",
            item["workload_size"],
            "| P50:", item["p50_ms"],
            "| P95:", item["p95_ms"],
            "| Throughput:", item["throughput"]
        )

    return result


if __name__ == "__main__":

    export()
