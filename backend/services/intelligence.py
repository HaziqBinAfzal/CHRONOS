"""Controlled frontend access to CHRONOS V2 intelligence."""

import re
import threading

from backend.engines.repository.engine import (
    get_project
)

from backend.engines.knowledge.reasoning import (
    reason
)

from backend.engines.control.engine import (
    execute
)

from backend.services.workspace import workspace

from backend.services.freshness import (
    ensure_fresh, fingerprint
)

from backend.engines.knowledge.engine import statistics


ENGINE_LOCK = threading.Lock()


def validate_project(project_id):

    if not isinstance(project_id, str):

        raise ValueError("Project identifier required")

    if not re.fullmatch(
        r"[a-f0-9]{16}", project_id
    ):

        raise ValueError("Invalid project identifier")

    project = get_project(project_id)

    if not project:

        raise ValueError("Unknown project")

    return project


def dispatch(payload):

    if not isinstance(payload, dict):

        raise ValueError("Invalid request")

    action = payload.get("action")

    project_id = payload.get("project_id")

    allowed = {
        "workspace",
        "ask",
        "workflow"
    }

    if not isinstance(action, str) or action not in allowed:

        raise ValueError("Unsupported action")

    if action == "workspace":

        if project_id is not None:

            validate_project(project_id)

        return {
            "action": action,
            "status": "completed",
            "data": workspace(project_id)
        }

    validate_project(project_id)

    if action == "ask":

        question = payload.get("question")

        if not isinstance(question, str):

            raise ValueError("Question required")

        question = question.strip()

        if not question or len(question) > 1000:

            raise ValueError(
                "Question must contain 1–1000 characters"
            )

    if action == "workflow":

        approved = payload.get(
            "approve_execution", False
        )

        if type(approved) is not bool:

            raise ValueError("Invalid execution approval")

    if not ENGINE_LOCK.acquire(blocking=False):

        raise RuntimeError(
            "Another intelligence operation is running"
        )

    try:

        if action == "ask":

            freshness = ensure_fresh(project_id)

            result = reason(
                project_id,
                question
            )

            current = fingerprint(project_id)

            if (
                current["omissions"]
                or current["sha256"]
                    != freshness["source_fingerprint"]
                or statistics(project_id)["source_hash"]
                    != freshness["index_fingerprint"]
            ):
                raise ValueError(
                    "Source changed during investigation. "
                    "Please retry."
                )

            result["freshness"] = {
                **freshness,
                "post_investigation_verified": True
            }

            result["authoritative"] = False

        else:

            result = execute(
                project_id,
                approve_execution=approved
            )

        return {
            "action": action,
            "status": "completed",
            "project_id": project_id,
            "data": result,
            "deployment_authorized": False
        }

    finally:

        ENGINE_LOCK.release()
