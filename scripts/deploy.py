"""CHRONOS deployment command interface."""

import argparse
import json
import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))

from backend.engines.deployment.engine import (
    deploy,
    rollback,
    state
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "action",
        choices=["deploy", "rollback", "status"]
    )

    parser.add_argument(
        "run_id", nargs="?"
    )

    args = parser.parse_args()

    try:

        if args.action == "deploy":

            if not args.run_id:
                parser.error("Release ID required")

            result = deploy(args.run_id)

        elif args.action == "rollback":

            result = rollback()

        else:

            result = state()

        print(json.dumps(result, indent=2))

        return (
            2 if result.get("status") == "blocked"
            else 0
        )

    except Exception as error:

        print("[BLOCKED]", str(error))

        return 2


if __name__ == "__main__":
    raise SystemExit(main())
