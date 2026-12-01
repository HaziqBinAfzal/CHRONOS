import argparse
import json
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from backend.engines.repository.engine import (
    get_project, inspect_repository
)

from backend.engines.orchestration.engine import (
    plan, run
)

from backend.engines.orchestration.investigator import (
    investigate
)


parser = argparse.ArgumentParser(
    description="CHRONOS project CI/CD"
)

sub = parser.add_subparsers(
    dest="command", required=True
)

for name in ("plan", "run"):

    command = sub.add_parser(name)
    command.add_argument("project_id")

    if name == "run":

        command.add_argument(
            "--approve-execution",
            action="store_true",
            required=True
        )

analysis = sub.add_parser("investigate")
analysis.add_argument("run_id")

args = parser.parse_args()

if args.command == "plan":

    project = get_project(args.project_id)

    result = plan(
        inspect_repository(project["path"])
    )

elif args.command == "run":

    result = run(args.project_id)

else:

    result = investigate(args.run_id)

print(json.dumps(result, indent=2))

if (
    args.command == "run"
    and result["status"] != "passed"
):
    raise SystemExit(2)
