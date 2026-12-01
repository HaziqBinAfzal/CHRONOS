"""Execute CHRONOS benchmark workloads."""

import argparse
import json
import sys

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.benchmark.engine import (
    benchmark,
    environment
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        default=[1000, 10000, 100000]
    )

    parser.add_argument(
        "--repetitions",
        type=int,
        default=40
    )

    parser.add_argument(
        "--warmups",
        type=int,
        default=5
    )

    parser.add_argument(
        "--output",
        type=Path
    )

    args = parser.parse_args()

    results = []

    for size in args.sizes:

        print(
            f"[BENCHMARK] {size:,} transactions",
            file=sys.stderr,
            flush=True
        )

        result = benchmark(
            size,
            repetitions=args.repetitions,
            warmups=args.warmups
        )

        results.append(result)

        print(
            f"[MEASURED] "
            f"P50={result['latency']['p50_ms']:.4f}ms | "
            f"P95={result['latency']['p95_ms']:.4f}ms | "
            f"Quality={result['measurement_quality']['status']}",
            file=sys.stderr,
            flush=True
        )

    report = {
        "schema_version": 1,
        "platform": "CHRONOS",
        "engine": "performance-benchmark",
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "environment": environment(),
        "results": results
    }

    payload = json.dumps(report, indent=2) + "\n"

    if args.output:
        args.output.parent.mkdir(
            parents=True, exist_ok=True
        )

        args.output.write_text(payload)

    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
