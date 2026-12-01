"""Bounded, project-isolated conversation ancestry."""

import re

MAX_DEPTH = 24


def ancestry(identifier, lookup):

    chain = []
    seen = set()

    while True:

        if (
            not isinstance(identifier, str)
            or not re.fullmatch(
                r"[a-f0-9]{32}", identifier
            )
            or identifier in seen
            or len(chain) >= MAX_DEPTH
        ):
            raise ValueError(
                "Invalid or excessively long conversation"
            )

        seen.add(identifier)

        record = lookup(identifier)

        if (
            record is None
            or record.get("job_id") != identifier
            or record.get("status") != "completed"
            or record.get("deployment_authorized") is not False
            or not isinstance(record.get("result"), dict)
        ):
            raise ValueError(
                "Completed conversation evidence required"
            )

        chain.append(record)

        if record.get("kind") != "followup":
            break

        identifier = record.get("parent_id")

    chain.reverse()

    root = chain[0]
    project = root["result"]["project_id"]
    fingerprint = root["result"]["source_fingerprint"]

    for record in chain[1:]:

        result = record["result"]
        context = result.get("context") or {}

        if (
            record["project_id"] != project
            or result["project_id"] != project
            or context.get("source_fingerprint") != fingerprint
            or result.get("deployment_authorized") is not False
            or result.get("parent_investigation_id")
                != record["parent_id"]
        ):
            raise ValueError(
                "Conversation project or source mismatch"
            )

    return root, chain[1:]


def resolve_question(question, turns):

    if not isinstance(question, str):
        raise ValueError("Invalid question")

    if not 0 < len(question.strip()) <= 700:
        raise ValueError("Invalid question length")

    question = question.strip()

    # Explicit references take precedence.
    if re.search(
        r"\b(?:S\d+|finding\s+\d+|issue\s+\d+)\b",
        question,
        re.I
    ):
        return question, None

    referential = re.search(
        r"\b(?:it|that|this|the fix|the patch|"
        r"the finding|the issue|the vulnerability)\b",
        question,
        re.I
    )

    if not referential:
        return question, None

    for turn in reversed(turns):

        result = turn["result"]

        resolved = result.get("resolved_question")

        previous = resolved or turn.get("question", "")

        references = sorted(set(
            re.findall(r"\bS\d+\b", previous, re.I)
        ))

        if len(references) == 1:

            reference = references[0].upper()

            combined = question + " (Security finding " + reference + ")"

            if len(combined) > 700:
                raise ValueError("Contextual question too long")

            return combined, reference

        if len(references) > 1:
            break

    return question, None


def history_summary(turns):

    return [
        {
            "job_id": item["job_id"],
            "question": item.get("question", ""),
            "resolved_question": item["result"].get(
                "resolved_question"
            ),
            "deployment_authorized": False
        }
        for item in turns[-MAX_DEPTH:]
    ]
