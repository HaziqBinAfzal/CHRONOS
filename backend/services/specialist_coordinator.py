"""Sequential source-grounded specialist investigations."""

from backend.services.investigation_planner import plan
from backend.services.freshness import fingerprint
from scripts.investigate_repository import run_job


def coordinate(report, question, progress=None):

    project_id = report["project_id"]
    workflow = report["workflow"]

    expected = report["source_fingerprint"]

    def emit(name, status):
        if progress is not None:
            progress(name, status)

    def check_source():

        current = fingerprint(project_id)

        if (
            current.get("omissions")
            or current.get("sha256") != expected
        ):
            raise RuntimeError(
                "Repository changed during investigation"
            )

    if (
        report["deployment_authorized"] is not False
        or workflow["project_id"] != project_id
        or not workflow.get("source_integrity_verified")
    ):
        raise ValueError("Invalid investigation evidence")

    stages = {
        item["name"]: item
        for item in workflow.get("stages", [])
    }

    discovery = (
        stages.get("repository-discovery", {})
        .get("result") or {}
    )

    index = (
        stages.get("source-index", {})
        .get("result") or {}
    )

    investigation_plan = plan(
        question,
        discovery.get("technologies", [])
    )

    result = {
        "schema_version": 1,
        "project_id": project_id,
        "source_fingerprint": expected,
        "plan": investigation_plan,
        "specialists": [],
        "authoritative": False,
        "deployment_authorized": False,
        "automatic_changes_applied": False
    }

    if not index.get("chunks"):

        result["status"] = "insufficient-evidence"
        return result

    check_source()

    for task in investigation_plan["tasks"]:

        specialist = task["specialist"]
        label = specialist.capitalize() + " intelligence"

        emit(label, "running")

        try:

            check_source()

            job_id, analysis = run_job(
                project_id,
                "ask",
                question=task["question"]
            )

            freshness = analysis.get("freshness", {})

            if (
                analysis["project_id"] != project_id
                or analysis["authoritative"] is not False
                or freshness.get(
                    "post_investigation_verified"
                ) is not True
                or freshness.get(
                    "source_fingerprint"
                ) != expected
            ):
                raise ValueError(
                    "Specialist evidence identity mismatch"
                )

            check_source()

            answer = analysis.get("answer", {})

            status = (
                "completed"
                if answer.get("status") == "answered"
                else "insufficient-evidence"
            )

            result["specialists"].append({
                "specialist": specialist,
                "job_id": job_id,
                "status": status,
                "analysis": analysis
            })

            emit(label, status)

        except Exception as error:

            result["specialists"].append({
                "specialist": specialist,
                "status": "failed",
                "error": type(error).__name__
            })

            emit(label, "failed")

            check_source()

    check_source()

    completed = sum(
        item["status"] == "completed"
        for item in result["specialists"]
    )

    result["completed_count"] = completed

    result["planned_count"] = len(
        investigation_plan["tasks"]
    )

    result["status"] = (
        "completed"
        if completed == result["planned_count"]
        else "partial"
    )

    result["source_integrity_verified"] = True

    result["limitations"] = [
        "Specialists use a shared local AI model.",
        "Answers are advisory source-level assessments.",
        "Citation validity does not establish factual correctness.",
        "Performance observations are not measured benchmarks.",
        "No repository code was executed or modified.",
        "No release or deployment was authorized."
    ]

    return result
