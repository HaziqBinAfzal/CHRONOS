"""Unified CHRONOS engineering orchestration."""

import json
import uuid
import time

from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager

from backend.engines.repository.engine import (
    ROOT, get_project, register, now
)

from backend.engines.knowledge.engine import index

from backend.engines.knowledge.semantic import build

from backend.engines.devsecops.engine import (
    scan, source_snapshot
)

from backend.engines.orchestration.engine import (
    plan, run
)

from backend.engines.orchestration.investigator import (
    investigate as investigate_failure
)

from backend.engines.remediation.engine import (
    investigate as investigate_security
)


STORAGE = ROOT / "storage/workflows"


def save(report):

    directory = STORAGE / report["workflow_id"]

    directory.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    target = directory / "workflow.json"
    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2, default=str)
    )

    temporary.chmod(0o600)
    temporary.replace(target)


def fingerprint(root):

    with TemporaryDirectory(
        prefix="chronos-workflow-source-"
    ) as directory:

        return source_snapshot(
            Path(root).resolve(),
            Path(directory)
        )


@contextmanager
def stage(report, name):

    item = {
        "name": name,
        "status": "running",
        "started_at": now(),
        "result": None
    }

    report["stages"].append(item)

    save(report)

    started = time.monotonic()

    print(
        "[WORKFLOW]", name.upper(),
        flush=True
    )

    try:

        yield item

        if item["status"] == "running":
            item["status"] = "completed"

    except Exception as error:

        item["status"] = "error"
        item["error"] = type(error).__name__

        report["blocking_reasons"].append(
            name + ": execution error"
        )

    finally:

        item["finished_at"] = now()

        item["duration_seconds"] = round(
            time.monotonic() - started, 3
        )

        save(report)

        print(
            "[WORKFLOW]",
            name,
            item["status"].upper(),
            flush=True
        )


def evaluate(report):

    blockers = list(
        report["blocking_reasons"]
    )

    required = (
        "repository-discovery",
        "source-index",
        "semantic-index",
        "security-assessment",
        "validation-planning",
        "software-validation",
        "source-integrity"
    )

    stages = {
        item["name"]: item["status"]
        for item in report["stages"]
    }

    for name in required:

        if stages.get(name) != "completed":
            blockers.append(
                name + ": required stage not completed"
            )

    security = report.get("security", {})

    if security.get("status") != "passed":
        blockers.append(
            "Security assessment did not pass"
        )

    validation = report.get("validation", {})

    if validation.get("status") != "passed":
        blockers.append(
            "Software validation did not pass"
        )

    if not report.get("source_integrity_verified"):
        blockers.append(
            "Source integrity not established"
        )

    return {
        "status": (
            "blocked" if blockers
            else "review-ready"
        ),
        "blocking_reasons": sorted(set(blockers)),
        "release_authorized": False,
        "deployment_authorized": False,
        "human_approval_required": True
    }


def execute(project_id, approve_execution=False):

    project = get_project(project_id)

    root = Path(project["path"]).resolve()

    report = {
        "schema_version": 1,
        "workflow_id": uuid.uuid4().hex[:16],
        "project_id": project_id,
        "project": project["name"],
        "created_at": now(),
        "status": "running",
        "execution_approved": approve_execution,
        "release_authorized": False,
        "deployment_authorized": False,
        "human_approval_required": True,
        "source_integrity_verified": False,
        "stages": [],
        "blocking_reasons": [],
        "limitations": [
            "Trusted local repositories only.",
            "Validation coverage depends on available adapters.",
            "Source fingerprints cover scanned working-tree files.",
            "Source is checked before and after execution, but stages do not yet share one immutable snapshot.",
            "AI cannot authorize releases or deployments."
        ]
    }

    save(report)

    started = time.monotonic()

    original = None
    repository = None
    security = None
    validation = None
    workflow_plan = None

    with stage(report, "repository-discovery") as item:

        repository = register(str(root))

        original = fingerprint(root)

        if original["omissions"]:

            raise ValueError(
                "Repository snapshot incomplete"
            )

        if not original["files"]:

            raise ValueError(
                "Repository snapshot empty"
            )

        report["source_snapshot"] = original

        item["result"] = {
            "files": repository["inventory"]["files"],
            "technologies": repository[
                "inventory"
            ]["technologies"],
            "source_sha256": original["sha256"]
        }

    if original is None or repository is None:

        report.update(evaluate(report))
        report["finished_at"] = now()
        save(report)

        return report

    with stage(report, "source-index") as item:

        result = index(project_id)

        item["result"] = result

    with stage(report, "semantic-index") as item:

        previous = next(
            (
                value for value in report["stages"]
                if value["name"] == "source-index"
            ),
            {}
        )

        if previous.get("status") != "completed":

            item["status"] = "skipped"

        else:

            item["result"] = build(project_id)

    with stage(report, "security-assessment") as item:

        security = scan(project_id)

        report["security"] = {
            "scan_id": security["scan_id"],
            "status": security["status"],
            "findings": security["finding_count"],
            "sbom_generated": security["sbom_generated"]
        }

        item["result"] = report["security"]

        if security["status"] != "passed":

            report["blocking_reasons"].extend(
                security.get("blocking_reasons", [])
            )

            report["blocking_reasons"].extend(
                security.get("review_reasons", [])
            )

    with stage(report, "validation-planning") as item:

        workflow_plan = plan(repository)

        report["validation_plan"] = workflow_plan

        item["result"] = {
            "adapter": workflow_plan["adapter"],
            "steps": [
                step["name"]
                for step in workflow_plan["steps"]
            ],
            "blockers": workflow_plan["blockers"]
        }

    with stage(report, "software-validation") as item:

        if not approve_execution:

            item["status"] = "skipped"
            item["reason"] = "Execution approval required"

        elif security is None or security["status"] != "passed":

            item["status"] = "skipped"
            item["reason"] = "Security gate blocked execution"

        elif workflow_plan is None or workflow_plan["blockers"]:

            item["status"] = "skipped"
            item["reason"] = "No complete validation plan"

        elif fingerprint(root)["sha256"] != original["sha256"]:

            item["status"] = "skipped"
            item["reason"] = "Source changed before execution"

        else:

            validation = run(project_id)

            report["validation"] = {
                "run_id": validation["run_id"],
                "status": validation["status"],
                "stages": len(validation["stages"])
            }

            item["result"] = report["validation"]

    if security and security["findings"]:

        with stage(report, "security-investigation") as item:

            advisory = investigate_security(
                security["scan_id"]
            )

            item["result"] = {
                "scan_id": security["scan_id"],
                "analysis_complete": advisory[
                    "analysis_complete"
                ],
                "findings_analyzed": len(
                    advisory["findings"]
                )
            }

            if not advisory["analysis_complete"]:
                item["status"] = "incomplete"

    if validation and validation["status"] == "failed":

        with stage(report, "failure-investigation") as item:

            item["result"] = investigate_failure(
                validation["run_id"]
            )

    with stage(report, "source-integrity") as item:

        current = fingerprint(root)

        unchanged = (
            current["sha256"] == original["sha256"]
            and not current["omissions"]
        )

        report["source_integrity_verified"] = unchanged

        item["result"] = {
            "before": original["sha256"],
            "after": current["sha256"],
            "unchanged": unchanged
        }

        if not unchanged:
            item["status"] = "failed"

    report.update(evaluate(report))

    report["finished_at"] = now()

    report["duration_seconds"] = round(
        time.monotonic() - started, 3
    )

    save(report)

    return report
