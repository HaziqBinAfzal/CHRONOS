"""Unified CHRONOS repository investigation."""

import argparse
import hashlib
import json
import os
import re
import tempfile
import time
import uuid

from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from backend.engines.repository.engine import (
    ROOT, register, get_project
)

from backend.services.freshness import fingerprint


BASE = "http://127.0.0.1:8791"

DEFAULT_QUESTION = (
    "Analyze this repository's architecture, important components, "
    "security controls, engineering weaknesses and release readiness. "
    "Explain concrete source findings and recommend improvements. "
    "Distinguish observed implementation from unverified behavior."
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def request(path, payload=None):

    headers = {
        "Accept": "application/json",
        "Origin": BASE
    }

    body = None

    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"

    req = Request(
        BASE + path,
        data=body,
        headers=headers
    )

    with urlopen(req, timeout=30) as response:
        data = response.read(32 * 1024 * 1024 + 1)

    require(
        len(data) <= 32 * 1024 * 1024,
        "Response exceeds limit"
    )

    result = json.loads(data)

    require(isinstance(result, dict), "Invalid API response")

    return result


def run_job(project_id, action, **fields):

    payload = {
        "action": action,
        "project_id": project_id,
        **fields
    }

    job = request("/api/v2/jobs", payload)

    identifier = job["job_id"]

    require(
        re.fullmatch(r"[a-f0-9]{32}", identifier),
        "Invalid investigation job ID"
    )

    deadline = time.monotonic() + 1800
    previous = None

    while time.monotonic() < deadline:

        job = request("/api/v2/jobs/" + identifier)

        require(
            job["job_id"] == identifier
            and job["project_id"] == project_id
            and job["action"] == action
            and job["deployment_authorized"] is False,
            "Investigation job identity mismatch"
        )

        status = job["status"]

        if status != previous:
            print(
                f"[{action.upper()}] {status}",
                flush=True
            )
            previous = status

        if status == "completed":

            result = job["result"]

            require(
                result["project_id"] == project_id
                and result["action"] == action
                and result["deployment_authorized"] is False,
                "Invalid investigation result"
            )

            return identifier, result["data"]

        if status in ("failed", "interrupted"):
            raise RuntimeError(
                action + " investigation " + status
            )

        require(
            status in ("queued", "running"),
            "Unexpected investigation state"
        )

        time.sleep(2)

    raise TimeoutError(
        "Investigation polling deadline exceeded: "
        + identifier
    )


def save_report(path, report):

    path.parent.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        prefix=".investigation-",
        dir=path.parent
    )

    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(
                report, stream,
                indent=2, allow_nan=False
            )
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, path)

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def investigate(project_id, question, approved=False, progress=None):

    require(
        type(approved) is bool,
        "Invalid execution approval"
    )

    require(
        1 <= len(question.strip()) <= 1000,
        "Question must contain 1-1000 characters"
    )

    project = get_project(project_id)

    investigation_id = uuid.uuid4().hex

    directory = (
        ROOT / "storage/projects"
        / project_id / "autonomous"
    )

    target = directory / (investigation_id + ".json")

    report = {
        "schema_version": 1,
        "investigation_id": investigation_id,
        "project_id": project_id,
        "project": project["name"],
        "question": question,
        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "running",
        "execution_approved": approved,
        "authoritative": False,
        "deployment_authorized": False,
        "stages": []
    }

    save_report(target, report)

    def stage(name, status, **details):

        if progress is not None:
            progress(name, status)


        report["stages"].append({
            "stage": name,
            "status": status,
            **details
        })

        save_report(target, report)

        print(
            f"[{status.upper()}] {name}",
            flush=True
        )

    try:

        before = fingerprint(project_id)

        require(
            not before["omissions"],
            "Repository snapshot contains omissions"
        )

        report["source_fingerprint"] = before["sha256"]

        stage("Repository fingerprint", "completed")

        print(
            "\n=== AUTOMATIC ENGINEERING WORKFLOW ===",
            flush=True
        )

        if progress is not None:
            progress("Engineering workflow", "running")
        workflow_job, workflow = run_job(
            project_id,
            "workflow",
            approve_execution=approved
        )

        require(
            workflow["project_id"] == project_id
            and workflow["deployment_authorized"] is False,
            "Workflow identity mismatch"
        )

        report["workflow_job_id"] = workflow_job
        report["workflow"] = workflow

        stage(
            "Engineering workflow",
            "completed",
            decision=workflow.get("status"),
            workflow_id=workflow.get("workflow_id")
        )

        print(
            "\n=== AUTOMATIC AI SOURCE INVESTIGATION ===",
            flush=True
        )

        index_stage = next(
            (
                item for item in workflow.get("stages", [])
                if item.get("name") == "source-index"
            ),
            None
        )

        index_result = (
            index_stage.get("result")
            if index_stage
            else None
        )

        if (
            isinstance(index_result, dict)
            and index_stage.get("status") == "completed"
            and index_result.get("indexed_files") == 0
            and index_result.get("chunks") == 0
        ):

            inventory = get_project(project_id)["inventory"]

            analysis = {
                "project_id": project_id,
                "authoritative": False,
                "generated_by": "deterministic-evidence-summary",
                "answer": {
                    "status": "insufficient-evidence",
                    "answer": (
                        "The repository was imported successfully. "
                        f"Repository discovery identified "
                        f"{inventory['files']} file(s) containing "
                        f"{inventory['bytes']} bytes. "
                        "No supported source content was indexed. "
                        "Architecture and implementation-level AI "
                        "analysis cannot be established from the "
                        "available evidence. Security results are "
                        "reported separately. No claim of software "
                        "quality or release readiness can be made."
                    )
                },
                "citations": [],
                "limitations": [
                    "No indexable source content",
                    "No AI inference performed",
                    "Architecture and runtime behavior unverified"
                ]
            }

            report["analysis"] = analysis

            stage(
                "Source-grounded AI reasoning",
                "skipped",
                reason="No indexable source content",
                citations=0,
                answer_status="insufficient-evidence"
            )

        else:

            if progress is not None:
                progress("AI source investigation", "running")
            ai_job, analysis = run_job(
                project_id,
                "ask",
                question=question
            )

            require(
                analysis["project_id"] == project_id
                and analysis["authoritative"] is False,
                "AI investigation context mismatch"
            )

            require(
                analysis["freshness"][
                    "post_investigation_verified"
                ] is True,
                "AI source freshness not verified"
            )

            require(
                analysis["freshness"]["source_fingerprint"]
                == before["sha256"],
                "AI analyzed a different source snapshot"
            )

            report["ai_job_id"] = ai_job
            report["analysis"] = analysis

            stage(
                "Source-grounded AI reasoning",
                "completed",
                citations=len(
                    analysis.get("citations", [])
                ),
                answer_status=analysis["answer"]["status"]
            )

        after = fingerprint(project_id)

        require(
            not after["omissions"]
            and after["sha256"] == before["sha256"],
            "Repository changed during investigation"
        )

        stage("Final source integrity", "completed")

        report["status"] = (
            "limited"
            if analysis["answer"]["status"] == "insufficient-evidence"
            else "completed"
        )

        report["assessment"] = {
            "engineering_decision": workflow.get("status"),
            "security": workflow.get("security"),
            "software_validation": workflow.get("validation"),
            "blocking_reasons": workflow.get(
                "blocking_reasons", []
            ),
            "performance": {
                "status": "not-assessed",
                "reason": (
                    "Project-specific benchmark qualification "
                    "is not yet connected to this operation."
                )
            },
            "remediation": {
                "status": "not-assessed",
                "reason": (
                    "Automatic remediation planning "
                    "is not yet connected."
                )
            },
            "release_authorized": False,
            "deployment_authorized": False
        }

        report["completed_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        save_report(target, report)

        print("\n=== CHRONOS ENGINEERING ASSESSMENT ===")

        print(
            "\nEngineering decision:",
            workflow.get("status")
        )

        print("\nSecurity:")
        print(json.dumps(workflow.get("security"), indent=2))

        print("\nSoftware validation:")
        print(json.dumps(workflow.get("validation"), indent=2))

        print("\nAI findings:\n")
        print(analysis["answer"]["answer"])

        print("\nSource references:")

        for citation in analysis.get("citations", []):

            print(
                citation["id"],
                citation["path"],
                f'{citation["start_line"]}-{citation["end_line"]}'
            )

        print("\nRemaining assessment limitations:")

        print("- Performance qualification not executed")
        print("- Automated remediation not executed")
        print("- Release and deployment not authorized")

        print("\nFull evidence report:", target)

        return report

    except Exception as error:

        report["status"] = "failed"
        report["error"] = str(error)
        save_report(target, report)

        raise


def main():

    parser = argparse.ArgumentParser(
        description="CHRONOS autonomous repository intelligence"
    )

    parser.add_argument("repository")

    parser.add_argument(
        "--question",
        default=DEFAULT_QUESTION
    )

    parser.add_argument(
        "--approve-execution",
        action="store_true"
    )

    args = parser.parse_args()

    value = args.repository

    if value.startswith("https://"):

        from backend.services.repository_ingestion import (
            import_repository
        )

        if args.approve_execution:
            raise ValueError(
                "Imported repository execution requires "
                "separate review and approval"
            )

        imported = import_repository(value)

        print("=== GITHUB REPOSITORY IMPORT ===")

        print(json.dumps(imported, indent=2))

        project_id = imported["project_id"]

    elif re.fullmatch(r"[a-f0-9]{16}", value):

        project_id = value
        get_project(project_id)

    else:

        path = Path(value).expanduser().resolve(strict=True)

        require(
            path.is_dir()
            and (path / ".git").exists(),
            "Supply a local Git repository"
        )

        project = register(str(path))
        project_id = project["project_id"]

    print("CHRONOS / AUTONOMOUS INTELLIGENCE")
    print("Project:", project_id)
    print("Execution approved:", args.approve_execution)

    investigate(
        project_id,
        args.question,
        approved=args.approve_execution
    )


if __name__ == "__main__":
    main()
