import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.devsecops.engine import scan

parser = argparse.ArgumentParser(
    description="CHRONOS multi-engine security"
)

parser.add_argument("project_id")

args = parser.parse_args()

report = scan(args.project_id)

print(json.dumps(report, indent=2))

if report["status"] != "passed":
    raise SystemExit(2)
