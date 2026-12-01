import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.release.assurance import assess

parser = argparse.ArgumentParser()

parser.add_argument("application_id")

args = parser.parse_args()

report = assess(args.application_id)

print(json.dumps(report, indent=2))

if report["status"] != "artifact-assurance-passed":
    raise SystemExit(2)
