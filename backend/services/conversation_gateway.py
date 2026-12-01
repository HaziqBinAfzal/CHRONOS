"""Local conversational access to the existing investigation pipeline."""

import copy
import re
import threading
import uuid

from backend.engines.repository.engine import get_project
from backend.services.repository_ingestion import (
    normalize_url, import_repository
)
from scripts.investigate_repository import (
    investigate, DEFAULT_QUESTION
)

LOCK = threading.Lock()
JOBS = {}
MAX_HISTORY = 16


def validate(payload):

    if not isinstance(payload, dict):
        raise ValueError("Expected JSON object")

    if set(payload) - {"repository", "question"}:
        raise ValueError("Unexpected request fields")

    repository = payload.get("repository")
    question = payload.get("question") or DEFAULT_QUESTION

    if not isinstance(repository, str):
        raise ValueError("Repository required")

    repository = repository.strip()

    if re.fullmatch(r"[a-f0-9]{16}", repository):
        get_project(repository)
    else:
        repository = normalize_url(repository)

    if (
        not isinstance(question, str)
        or not 1 <= len(question.strip()) <= 1000
    ):
        raise ValueError("Question must contain 1–1000 characters")

    return repository, question.strip()


def update(identifier, **fields):
    with LOCK:
        JOBS[identifier].update(fields)


def worker(identifier, repository, question):

    def progress(name, status):
        with LOCK:
            name = {
                "AI source investigation":
                    "Source-grounded AI reasoning"
            }.get(name, name)

            JOBS[identifier]["progress"].append({
                "name": name,
                "status": status
            })

    try:

        update(identifier, status="running")

        if repository.startswith("https://"):

            progress("Importing GitHub repository", "running")

            imported = import_repository(repository)
            project_id = imported["project_id"]

            progress("Importing GitHub repository", "completed")

        else:

            project_id = repository

        update(identifier, project_id=project_id)

        result = investigate(
            project_id,
            question,
            approved=False,
            progress=progress
        )

        if (
            result["project_id"] != project_id
            or result["deployment_authorized"] is not False
        ):
            raise ValueError("Investigation identity mismatch")

        from backend.services.assessment_synthesis import synthesize

        progress("Engineering evidence synthesis", "running")

        try:
            result["synthesis"] = synthesize(result)

        except Exception as error:

            print(
                "[SYNTHESIS ERROR]",
                type(error).__name__,
                flush=True
            )

            result["synthesis"] = {
                "status": "unavailable",
                "reason": "Evidence synthesis could not be verified.",
                "deployment_authorized": False
            }

            progress("Engineering evidence synthesis", "failed")

        else:
            progress("Engineering evidence synthesis", "completed")

        from backend.services.specialist_coordinator import coordinate
        from scripts.investigate_repository import save_report
        from pathlib import Path

        progress("Specialist investigations", "running")

        try:

            result["specialist_assessment"] = coordinate(
                result,
                question,
                progress=progress
            )

        except Exception as error:

            result["specialist_assessment"] = {
                "status": "unavailable",
                "reason": "Specialist evidence could not be verified.",
                "deployment_authorized": False
            }

            progress("Specialist investigations", "failed")

            print(
                "[SPECIALIST ERROR]",
                type(error).__name__,
                flush=True
            )

        else:

            progress(
                "Specialist investigations",
                result["specialist_assessment"]["status"]
            )

        root = Path(__file__).resolve().parents[2]

        destination = (
            root / "storage/projects" /
            project_id / "autonomous" /
            (result["investigation_id"] + ".json")
        )

        from backend.services.central_intelligence import generate
        from backend.services.freshness import fingerprint

        progress("Central intelligence synthesis", "running")

        try:

            before = fingerprint(project_id)

            if (
                before.get("omissions")
                or before["sha256"] != result["source_fingerprint"]
            ):
                raise ValueError("Source changed before synthesis")

            result["central_intelligence"] = generate(result)

            after = fingerprint(project_id)

            if (
                after.get("omissions")
                or after["sha256"] != before["sha256"]
            ):
                raise ValueError("Source changed during synthesis")

        except Exception as error:

            result["central_intelligence"] = {
                "status": "unavailable",
                "reason": "Central intelligence could not be verified.",
                "deployment_authorized": False
            }

            progress("Central intelligence synthesis", "failed")

            print(
                "[CENTRAL ERROR]",
                type(error).__name__,
                flush=True
            )

        else:

            progress(
                "Central intelligence synthesis",
                result["central_intelligence"]["status"]
            )

        from backend.services.capability_resolver import resolve

        result["capabilities"] = resolve(result)

        progress(
            "Engineering capability resolution",
            "completed"
        )

        save_report(destination, result)

        update(
            identifier,
            status="completed",
            result=result
        )

    except Exception as error:

        print(
            "[CONVERSATION ERROR]",
            type(error).__name__,
            flush=True
        )

        update(
            identifier,
            status="failed",
            message=(
                "Investigation could not complete. "
                "Check local service logs or select an existing repository."
            )
        )


def submit(payload):

    repository, question = validate(payload)

    with LOCK:

        if any(
            job["status"] in ("queued", "running")
            for job in JOBS.values()
        ):
            raise RuntimeError("An investigation is already running")

        while len(JOBS) >= MAX_HISTORY:
            del JOBS[next(iter(JOBS))]

        identifier = uuid.uuid4().hex

        JOBS[identifier] = {
            "job_id": identifier,
            "repository": repository,
            "question": question,
            "project_id": None,
            "status": "queued",
            "progress": [],
            "result": None,
            "deployment_authorized": False
        }

        initial = copy.deepcopy(JOBS[identifier])

    threading.Thread(
        target=worker,
        args=(identifier, repository, question),
        daemon=True
    ).start()

    return initial


def get_job(identifier):

    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise ValueError("Invalid investigation identifier")

    with LOCK:

        if identifier not in JOBS:
            raise KeyError("Investigation not found")

        return copy.deepcopy(JOBS[identifier])


# Persistent investigation history extension.

from backend.services import conversation_memory as _memory

_original_get_job = get_job
_original_update = update


def update(identifier, **changes):

    result = _original_update(identifier, **changes)

    record = _original_get_job(identifier)

    if record is not None:

        try:

            _memory.store(record)

        except (ValueError, OSError, KeyError, TypeError) as error:

            print(
                "[CONVERSATION MEMORY ERROR]",
                type(error).__name__,
                flush=True
            )

    return result


def _persistent_get_job(identifier):

    try:

        current = _original_get_job(identifier)

    except (KeyError, ValueError):

        current = None

    if current is not None:
        return current

    return _memory.recover(identifier)


get_job = _persistent_get_job


def contextual_followup(identifier, question):

    from backend.services.contextual_intelligence import (
        build_context,
        build_query
    )

    from backend.services.freshness import fingerprint
    from scripts.investigate_repository import run_job

    record = get_job(identifier)

    if record is None:
        raise ValueError("Investigation not found")

    context = build_context(record, question)

    project_id = context["project_id"]

    expected = context["source_fingerprint"]

    before = fingerprint(project_id)

    if (
        before.get("omissions")
        or before["sha256"] != expected
    ):
        raise ValueError(
            "Repository changed. A fresh investigation is required."
        )

    from backend.services.evidence_first import answer

    analysis = answer(record, question)

    if analysis is None:

        job_id, analysis = run_job(
            project_id,
            "ask",
            question=build_query(context)
        )

    else:

        job_id = uuid.uuid4().hex

        verified = fingerprint(project_id)

        if (
            verified.get("omissions")
            or verified["sha256"] != expected
        ):
            raise ValueError("Stored evidence is stale")

        analysis["freshness"][
            "post_investigation_verified"
        ] = True

    freshness = analysis.get("freshness", {})

    if (
        analysis["project_id"] != project_id
        or analysis["authoritative"] is not False
        or freshness.get("post_investigation_verified") is not True
        or freshness.get("source_fingerprint") != expected
    ):
        raise ValueError("Follow-up evidence mismatch")

    after = fingerprint(project_id)

    if (
        after.get("omissions")
        or after["sha256"] != expected
    ):
        raise ValueError("Source changed during follow-up")

    return {
        "parent_investigation_id": identifier,
        "job_id": job_id,
        "project_id": project_id,
        "question": question,
        "context": context,
        "analysis": analysis,
        "deployment_authorized": False,
        "authoritative": False
    }


def submit_followup(payload):

    if (
        not isinstance(payload, dict)
        or set(payload) != {
            "parent_id", "question"
        }
    ):
        raise ValueError("Invalid follow-up request")

    parent = payload["parent_id"]
    question = payload["question"]

    if (
        not isinstance(parent, str)
        or not re.fullmatch(r"[a-f0-9]{32}", parent)
        or not isinstance(question, str)
        or not 0 < len(question.strip()) <= 700
    ):
        raise ValueError("Invalid follow-up input")

    record = get_job(parent)

    if (
        record is None
        or record.get("status") != "completed"
        or record.get("deployment_authorized") is not False
    ):
        raise ValueError("Completed investigation required")

    project = record["result"]["project_id"]

    with LOCK:

        if any(
            item["status"] in ("queued", "running")
            for item in JOBS.values()
        ):
            raise RuntimeError("Investigation already active")

        while len(JOBS) >= MAX_HISTORY:
            del JOBS[next(iter(JOBS))]

        identifier = uuid.uuid4().hex

        JOBS[identifier] = {
            "job_id": identifier,
            "parent_id": parent,
            "kind": "followup",
            "project_id": project,
            "question": question.strip(),
            "status": "queued",
            "progress": [],
            "result": None,
            "deployment_authorized": False
        }

        queued = copy.deepcopy(JOBS[identifier])

    try:
        _memory.store(queued)
    except Exception:
        with LOCK:
            JOBS.pop(identifier, None)
        raise

    threading.Thread(
        target=_followup_worker,
        args=(identifier, parent, question.strip()),
        daemon=True
    ).start()

    return queued


def _followup_worker(identifier, parent, question):

    try:

        update(
            identifier,
            status="running",
            progress=[{
                "name": "Contextual source reasoning",
                "status": "running"
            }]
        )

        result = contextual_followup(parent, question)

        if result["deployment_authorized"] is not False:
            raise ValueError("Invalid follow-up authorization")

        update(
            identifier,
            status="completed",
            result=result,
            progress=[{
                "name": "Contextual source reasoning",
                "status": "completed"
            }]
        )

    except Exception as error:

        print(
            "[FOLLOWUP ERROR]",
            type(error).__name__,
            flush=True
        )

        update(
            identifier,
            status="failed",
            message=(
                "Follow-up could not be verified. "
                "Check source freshness and local service logs."
            )
        )


# LINKED_CONVERSATION_THREADS_V1

_contextual_followup_before_threads = contextual_followup


def contextual_followup(identifier, question):

    from backend.services.conversation_threads import (
        ancestry,
        resolve_question,
        history_summary
    )

    root, turns = ancestry(identifier, get_job)

    resolved, reference = resolve_question(
        question, turns
    )

    result = _contextual_followup_before_threads(
        root["job_id"],
        resolved
    )

    result["root_investigation_id"] = root["job_id"]
    result["parent_investigation_id"] = identifier
    result["question"] = question
    result["resolved_question"] = resolved
    result["resolved_finding_reference"] = reference
    result["conversation_history"] = history_summary(turns)

    return result
