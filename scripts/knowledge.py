import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.knowledge.engine import (
    index, search, statistics
)

from backend.engines.knowledge.analysis import ask


parser = argparse.ArgumentParser(
    description="CHRONOS source intelligence"
)

sub = parser.add_subparsers(
    dest="command", required=True
)

for name in ("index", "stats", "search", "ask"):

    command = sub.add_parser(name)

    command.add_argument("project_id")

    if name in ("search", "ask"):
        command.add_argument("query")

args = parser.parse_args()

if args.command == "index":
    result = index(args.project_id)

elif args.command == "stats":
    result = statistics(args.project_id)

elif args.command == "search":
    result = search(
        args.project_id, args.query
    )

else:
    result = ask(
        args.project_id, args.query
    )

print(json.dumps(result, indent=2))
