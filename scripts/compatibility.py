import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.remediation.compatibility import (
    validate
)

parser = argparse.ArgumentParser()

parser.add_argument("patch_id")

args = parser.parse_args()

report = validate(args.patch_id)

print(json.dumps(report, indent=2))

if report["status"] not in (
    "smoke-and-collection-passed",
    "smoke-passed-integration-pending"
):
    raise SystemExit(2)
