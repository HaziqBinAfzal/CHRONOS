"""Bounded adaptive engineering investigation."""

import json
import re
import uuid

from contextlib import closing
from urllib.error import URLError

from backend.engines.ai.client import infer
from backend.engines.knowledge.answer_quality import (
    SYSTEM_PROMPT, validate_quality
)

from backend.engines.repository.engine import (
    ROOT, now
)

from backend.engines.knowledge.engine import (
    connect, statistics
)

from backend.engines.knowledge.semantic import (
    hybrid_search
)


MAX_ROUNDS = 3
CONTEXT_BUDGET = 10000


def terms(text):

    return set(re.findall(
        r"[a-z0-9_]{3,}",
        text.lower()
    ))


def expand_context(project_id, hit, query):

    with closing(connect()) as db:

        symbols = db.execute("""
            SELECT name, start_line, end_line
            FROM symbols
            WHERE project_id = ?
              AND path = ?
              AND start_line <= ?
              AND end_line >= ?
            ORDER BY end_line - start_line
        """, (
            project_id,
            hit["path"],
            hit["end_line"],
            hit["start_line"]
        )).fetchall()

        start = max(1, hit["start_line"] - 10)
        end = hit["end_line"] + 10

        for symbol in symbols:

            length = (
                symbol["end_line"]
                - symbol["start_line"] + 1
            )

            if length <= 60:

                start = min(
                    start, symbol["start_line"]
                )

                end = max(
                    end, symbol["end_line"]
                )

                break

        end = min(end, start + 79)

        chunks = db.execute("""
            SELECT start_line, end_line, content
            FROM chunks
            WHERE project_id = ?
              AND path = ?
              AND start_line <= ?
              AND end_line >= ?
            ORDER BY start_line
        """, (
            project_id,
            hit["path"],
            end,
            start
        )).fetchall()

    lines = {}

    for chunk in chunks:

        for number, line in enumerate(
            chunk["content"].split("\n"),
            chunk["start_line"]
        ):

            if start <= number <= end:

                if (
                    number in lines
                    and lines[number] != line
                ):
                    raise ValueError(
                        "Inconsistent indexed source"
                    )

                lines[number] = line

    if not lines:
        return None

    numbers = sorted(lines)

    # Select a contiguous excerpt near relevant code.
    target = terms(query)

    anchor = max(
        numbers,
        key=lambda n: (
            len(target & terms(lines[n])),
            -abs(n - hit["start_line"])
        )
    )

    left = anchor
    right = anchor

    if len(lines[anchor]) > 2200:
        return None

    while True:

        changed = False

        for candidate in (
            left - 1,
            right + 1
        ):

            if candidate not in lines:
                continue

            a = min(left, candidate)
            b = max(right, candidate)

            excerpt = "\n".join(
                lines[n]
                for n in range(a, b + 1)
            )

            if len(excerpt) <= 2200:

                left, right = a, b
                changed = True

        if not changed:
            break

    return {
        "path": hit["path"],
        "symbol": hit["symbol"],
        "start_line": left,
        "end_line": right,
        "source": "\n".join(
            lines[n]
            for n in range(left, right + 1)
        )
    }


def discover_imports(project_id, paths):

    discovered = set()

    with closing(connect()) as db:

        for path in paths:

            rows = db.execute("""
                SELECT module
                FROM imports
                WHERE project_id=? AND path=?
            """, (project_id, path)).fetchall()

            for row in rows:

                module = row["module"]

                if module.startswith((
                    "backend.", "engines.",
                    "applications.", "workers."
                )):
                    discovered.add(module)

    return sorted(discovered)[:16]


def collect_evidence(project_id, hits, query):

    evidence = {}
    used = 0
    selected = []

    for hit in hits:

        excerpt = expand_context(
            project_id, hit, query
        )

        if not excerpt:
            continue

        overlapping = any(
            previous["path"] == excerpt["path"]
            and previous["start_line"]
                <= excerpt["end_line"]
            and previous["end_line"]
                >= excerpt["start_line"]
            for previous in selected
        )

        if overlapping:
            continue

        size = len(excerpt["source"])

        if used + size > CONTEXT_BUDGET:
            continue

        evidence["E" + str(len(evidence) + 1)] = (
            excerpt
        )

        selected.append(excerpt)
        used += size

        if len(evidence) >= 8:
            break

    return evidence



def validate_answer_quality(answer):

    text = answer["answer"].strip()

    if not text:
        raise ValueError("Empty explanation")

    if text.count("`") % 2:
        raise ValueError("Incomplete inline code")

    if text.endswith(("[", "{", "(", ":", ",", "=")):
        raise ValueError("Incomplete explanation")

    if answer["status"] == "answered":

        if not text.endswith((".", "!", "?")):
            raise ValueError(
                "Explanation must end with a complete sentence"
            )

        if answer["next_queries"]:
            raise ValueError(
                "Completed answer cannot request further retrieval"
            )

    return True


def reason(project_id, question):

    question = question.strip()

    if not question or len(question) > 1000:
        raise ValueError("Invalid question")

    snapshot = statistics(project_id)

    queries = [question]
    searched = set()
    history = []
    previous_hits = []

    result = None
    evidence = {}

    for round_number in range(1, MAX_ROUNDS + 1):

        current_hits = []

        for query in queries[:2]:

            if query in searched:
                continue

            searched.add(query)

            current_hits.extend(
                hybrid_search(
                    project_id,
                    query,
                    limit=12
                )
            )

        # Balance new retrieval results with earlier evidence.
        # Do not discard the original question's context.
        pool = []

        for position in range(
            max(len(current_hits), len(previous_hits))
        ):
            if position < len(current_hits):
                pool.append(current_hits[position])

            if position < len(previous_hits):
                pool.append(previous_hits[position])

        unique = {}

        for hit in pool:

            key = (
                hit["path"],
                hit["start_line"]
            )

            unique.setdefault(key, hit)

        previous_hits = list(
            unique.values()
        )[:36]

        candidate_evidence = collect_evidence(
            project_id,
            previous_hits,
            question + " " + " ".join(queries)
        )

        if not candidate_evidence:
            break

        evidence = candidate_evidence

        imports = discover_imports(
            project_id,
            {
                item["path"]
                for item in evidence.values()
            }
        )

        schema = {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": [
                        "answered",
                        "insufficient-evidence"
                    ]
                },
                "answer": {
                    "type": "string"
                },
                "citations": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": list(evidence)
                    },
                    "maxItems": 8
                },
                "next_queries": {
                    "type": "array",
                    "items": {
                        "type": "string"
                    },
                    "maxItems": 2
                }
            },
            "required": [
                "status", "answer",
                "citations", "next_queries"
            ],
            "additionalProperties": False
        }

        prompt = json.dumps({
            "question": question,
            "round": round_number,
            "maximum_rounds": MAX_ROUNDS,
            "source_evidence": evidence,
            "observed_imports": imports
        })

        retry_instruction = ""

        for attempt in range(1, 4):

            try:

                result = infer(
                    SYSTEM_PROMPT,
                    prompt + retry_instruction,
                    schema
                )

                answer = result["answer"]

                if not isinstance(answer, dict):
                    raise ValueError("Invalid answer")

                if set(answer) != set(
                    schema["required"]
                ):
                    raise ValueError("Invalid fields")

                if answer["status"] not in (
                    "answered",
                    "insufficient-evidence"
                ):
                    raise ValueError("Invalid status")

                if (
                    not isinstance(answer["answer"], str)
                    or not answer["answer"].strip()
                ):
                    raise ValueError("Empty answer")

                refs = answer["citations"]

                if (
                    not isinstance(refs, list)
                    or len(refs) > 8
                    or not all(
                        isinstance(ref, str)
                        and ref in evidence
                        for ref in refs
                    )
                ):
                    raise ValueError("Invalid citations")

                if (
                    answer["status"] == "answered"
                    and not refs
                ):
                    raise ValueError("Missing citations")

                followups = answer["next_queries"]

                if (
                    not isinstance(followups, list)
                    or len(followups) > 2
                    or not all(
                        isinstance(q, str)
                        and len(q) <= 300
                        for q in followups
                    )
                ):
                    raise ValueError(
                        "Invalid retrieval queries"
                    )

                validate_answer_quality(answer)

                validate_quality(answer, evidence)
                break

            except (ValueError, KeyError, TypeError):

                retry_instruction = (
                    "\\nPrevious response failed validation. "
                    "Regenerate the entire answer. "
                    "Use complete sentences, valid citations "
                    "and the exact required JSON schema."
                )

                if attempt == 3:
                    raise ValueError(
                        "Intelligence response failed quality validation"
                    )

        history.append({
            "round": round_number,
            "queries": queries,
            "status": answer["status"],
            "evidence_count": len(evidence),
            "evidence": [
                {
                    "id": key,
                    "path": value["path"],
                    "start_line": value["start_line"],
                    "end_line": value["end_line"]
                }
                for key, value in evidence.items()
            ],
            "inference_attempts": attempt,
            "elapsed_seconds": result["elapsed_seconds"]
        })

        print(
            "[REASONING]",
            "Round", round_number,
            "|", answer["status"],
            "| Evidence:", len(evidence),
            flush=True
        )

        if answer["status"] == "answered":
            break

        queries = [
            q.strip()
            for q in followups
            if q.strip()
            and q.strip() not in searched
        ][:2]

        if not queries:

            queries = [
                question + " implementation function",
                question + " execution logic"
            ]

            queries = [
                q for q in queries
                if q not in searched
            ]

        if not queries:
            break

    if statistics(project_id)["source_hash"] != (
        snapshot["source_hash"]
    ):
        raise ValueError(
            "Source index changed during investigation"
        )

    if not history:
        return {
            "project_id": project_id,
            "question": question,
            "authoritative": False,
            "answer": {
                "status": "insufficient-evidence",
                "answer": "No usable source evidence was found.",
                "citations": [],
                "next_queries": []
            },
            "citations": [],
            "evidence": {},
            "indexed_at": snapshot["indexed_at"],
            "limitations": [
                "No usable source evidence was retrieved.",
                "No project code was executed."
            ],
            "rounds": []
        }

    refs = result["answer"]["citations"]

    report = {
        "query_id": uuid.uuid4().hex,
        "project_id": project_id,
        "question": question,
        "created_at": now(),
        "indexed_at": snapshot["indexed_at"],
        "source_fingerprint": snapshot["source_hash"],
        "authoritative": False,
        "retrieval_strategy": "adaptive-hybrid",
        "rounds": history,
        "citations": [
            {
                "id": ref,
                "path": evidence[ref]["path"],
                "start_line": evidence[ref]["start_line"],
                "end_line": evidence[ref]["end_line"]
            }
            for ref in refs
        ],
        "evidence": evidence,
        "limitations": [
            "Based on bounded indexed source excerpts.",
            "Working tree may have changed since indexing.",
            "Citations are validated, not proof of correctness.",
            "No project code was executed."
        ],
        **result
    }

    directory = (
        ROOT / "storage/projects"
        / project_id / "investigations"
    )

    directory.mkdir(
        parents=True, exist_ok=True
    )

    target = directory / (
        report["query_id"] + ".json"
    )

    temporary = target.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(report, indent=2)
    )

    temporary.replace(target)

    return report
