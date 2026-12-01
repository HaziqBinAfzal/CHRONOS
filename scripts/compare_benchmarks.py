"""Compare two actual CHRONOS measurement reports."""

import argparse
import json

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.regression.engine import compare


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "baseline", type=Path
    )

    parser.add_argument(
        "candidate", type=Path
    )

    parser.add_argument(
        "--policy",
        type=Path,
        default=Path(
            "config/regression-policy.json"
        )
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True
    )

    args = parser.parse_args()

    baseline = json.loads(
        args.baseline.read_text()
    )

    candidate = json.loads(
        args.candidate.read_text()
    )

    policy = json.loads(
        args.policy.read_text()
    )

    report = compare(
        baseline, candidate, policy
    )

    report["timestamp"] = datetime.now(
        timezone.utc
    ).isoformat()

    report["baseline_report"] = str(
        args.baseline
    )

    report["candidate_report"] = str(
        args.candidate
    )

    args.output.parent.mkdir(
        parents=True, exist_ok=True
    )

    args.output.write_text(
        json.dumps(report, indent=2) + "\n"
    )

    print("\n=== CHRONOS REGRESSION INTELLIGENCE ===")

    for result in report["comparisons"]:

        print(
            f"\nWorkload: "
            f"{result['workload_size']:,}"
        )

        for metric in result["changes"]:

            label = (
                "EXCEEDED"
                if metric["exceeded"]
                else "WITHIN LIMIT"
            )

            print(
                f"{metric['metric']}: "
                f"{metric['change_pct']:+.2f}% "
                f"| Limit: "
                f"{metric['threshold_pct']}% "
                f"| {label}"
            )

    for reason in report["blocking_reasons"]:
        print("[INCONCLUSIVE]", reason)

    print("\nFindings:", len(report["findings"]))
    print("Decision:", report["status"])
    print(
        "Release permitted:",
        report["release_permitted"]
    )
    print("Evidence:", args.output)

    if report["status"] == "inconclusive":
        return 3

    if not report["release_permitted"]:
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
