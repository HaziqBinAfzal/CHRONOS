import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.remediation.patch import prepare

parser = argparse.ArgumentParser(
    description="CHRONOS isolated remediation"
)

parser.add_argument("scan_id")
parser.add_argument("finding_number", type=int)

args = parser.parse_args()

report = prepare(
    args.scan_id,
    args.finding_number
)

print(json.dumps(report, indent=2))

if report["status"] != "security-validated":
    raise SystemExit(2)
