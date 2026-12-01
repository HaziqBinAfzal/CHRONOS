"""Verify a release before deployment."""

import argparse
import json
import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.engines.release.integrity import verify_release


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("run_id")

    args = parser.parse_args()

    import re

    if not re.fullmatch(
        r"[a-f0-9]{16}", args.run_id
    ):
        parser.error("Invalid pipeline run ID")

    directory = (
        ROOT / "storage/pipelines" / args.run_id
    )

    try:

        result = verify_release(directory)

        print(json.dumps(result, indent=2))

        print("[PASS] Release integrity verified")
        print("[PASS] Artifact eligible for deployment")

        return 0

    except Exception as error:

        print(
            "[BLOCKED]", str(error),
            file=sys.stderr
        )

        return 2


if __name__ == "__main__":
    raise SystemExit(main())
