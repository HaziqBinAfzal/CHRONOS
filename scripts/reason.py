import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.knowledge.reasoning import (
    reason
)

parser = argparse.ArgumentParser()

parser.add_argument("project_id")
parser.add_argument("question")

args = parser.parse_args()

report = reason(
    args.project_id,
    args.question
)

print(json.dumps(report, indent=2))
