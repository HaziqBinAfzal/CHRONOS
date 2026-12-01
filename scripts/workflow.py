import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.control.engine import execute

parser = argparse.ArgumentParser(
    description="CHRONOS unified engineering workflow"
)

parser.add_argument("project_id")

parser.add_argument(
    "--approve-execution",
    action="store_true"
)

args = parser.parse_args()

report = execute(
    args.project_id,
    approve_execution=args.approve_execution
)

print(json.dumps(report, indent=2, default=str))

if report["status"] != "review-ready":
    raise SystemExit(2)
