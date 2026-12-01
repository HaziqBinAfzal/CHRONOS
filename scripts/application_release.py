import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.release.adapter import (
    build, verify
)

parser = argparse.ArgumentParser(
    description="CHRONOS application release adapter"
)

parser.add_argument(
    "command",
    choices=["build", "verify"]
)

parser.add_argument("identifier")

args = parser.parse_args()

result = (
    build(args.identifier)
    if args.command == "build"
    else verify(args.identifier)
)

print(json.dumps(result, indent=2))

if result["status"] != "candidate-verified":
    raise SystemExit(2)
