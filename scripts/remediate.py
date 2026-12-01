import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.remediation.engine import (
    investigate
)

parser = argparse.ArgumentParser(
    description="CHRONOS security remediation"
)

parser.add_argument("scan_id")

args = parser.parse_args()

report = investigate(args.scan_id)

print(json.dumps(report, indent=2))

if not report["analysis_complete"]:
    raise SystemExit(2)
