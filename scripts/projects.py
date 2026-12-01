import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.repository.engine import (
    register, list_projects, get_project
)

from backend.engines.repository.analysis import analyze


parser = argparse.ArgumentParser(
    description="CHRONOS repository intelligence"
)

sub = parser.add_subparsers(
    dest="command", required=True
)

add = sub.add_parser("add")
add.add_argument("path")

sub.add_parser("list")

show = sub.add_parser("inspect")
show.add_argument("id")

ai = sub.add_parser("analyze")
ai.add_argument("id")

args = parser.parse_args()

if args.command == "add":

    report = register(args.path)

    result = {
        key: value
        for key, value in report.items()
        if key != "files"
    }

elif args.command == "list":
    result = list_projects()

elif args.command == "inspect":
    result = get_project(args.id)

else:
    result = analyze(args.id)

print(json.dumps(result, indent=2))
