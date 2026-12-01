import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.governance.engine import (
    prepare, verify_release, approve
)

parser = argparse.ArgumentParser(
    description="CHRONOS release governance"
)

sub = parser.add_subparsers(
    dest="command", required=True
)

create = sub.add_parser("prepare")
create.add_argument("workflow_id")

verify = sub.add_parser("verify")
verify.add_argument("release_id")

approval = sub.add_parser("approve")
approval.add_argument("release_id")
approval.add_argument("--sha256", required=True)
approval.add_argument("--reviewer", required=True)

args = parser.parse_args()

if args.command == "prepare":

    result = prepare(args.workflow_id)

elif args.command == "verify":

    result = verify_release(args.release_id)

else:

    result = approve(
        args.release_id,
        args.sha256,
        args.reviewer
    )

print(json.dumps(result, indent=2))
