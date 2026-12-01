import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.release.authorization import (
    inspect, approve, verify_approval
)

parser = argparse.ArgumentParser()

sub = parser.add_subparsers(
    dest="command", required=True
)

review = sub.add_parser("inspect")
review.add_argument("application_id")

approval = sub.add_parser("approve")
approval.add_argument("application_id")
approval.add_argument("--sha256", required=True)
approval.add_argument("--reviewer", required=True)

verify = sub.add_parser("verify")
verify.add_argument("application_id")

args = parser.parse_args()

if args.command == "inspect":

    result = inspect(args.application_id)

elif args.command == "approve":

    result = approve(
        args.application_id,
        args.sha256,
        args.reviewer
    )

else:

    result = verify_approval(
        args.application_id
    )

print(json.dumps(result, indent=2))
