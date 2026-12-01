"""Deterministic answers for verified engineering facts."""

import re

from backend.services.contextual_intelligence import build_context


def answer(record, question):

    context = build_context(record, question)

    report = record["result"]
    workflow = report["workflow"]
    synthesis = report.get("synthesis") or {}
    capabilities = report.get("capabilities") or {}

    normalized = question.lower().strip()

    citations = []
    evidence = {}

    def cite(identifier, path, data):

        evidence[identifier] = {
            "path": path,
            "source": data
        }

        citations.append({
            "id": identifier,
            "path": path,
            "start_line": None,
            "end_line": None
        })

    explicit_finding = (
        re.search(r"\bs\d+\b", normalized)
        or re.search(
            r"\b(?:finding|issue)\s+\d+\b",
            normalized
        )
        or re.search(
            r"\b(?:first|second|third|fourth|fifth)"
            r"\s+(?:security\s+)?(?:finding|issue)\b",
            normalized
        )
    )

    if explicit_finding:

        unresolved = context.get(
            "unresolved_references", []
        )

        findings = context.get(
            "referenced_findings", []
        )

        if unresolved or not findings:

            response = (
                "The requested security finding was not "
                "found in this investigation. "
                "No finding has been fabricated."
            )

            cite(
                "F1",
                "Stored security investigation",
                {
                    "available_findings": synthesis.get(
                        "finding_count"
                    ),
                    "unresolved": unresolved
                }
            )

        else:

            parts = []

            for item in findings:

                original = next(
                    finding
                    for finding in synthesis["findings"]
                    if finding["id"] == item["id"]
                )

                identifier = item["id"]

                parts.append(
                    f"## Security finding {identifier}\n\n"
                    f"**Rule:** {item['rule']}\n\n"
                    f"**Severity:** {item['severity']}\n\n"
                    f"**Location:** {item['path']}:"
                    f"{item['line']}\n\n"
                    f"**Scanner advisory:** "
                    f"{item['summary']}\n\n"
                    f"**Potential impact:** "
                    f"{original['impact']}\n\n"
                    f"**Recommended action:** "
                    f"{item['recommendation']}\n\n"
                    "This is a scanner finding and advisory, "
                    "not a confirmed exploit. "
                    f"[{identifier}]"
                )

                cite(
                    identifier,
                    item["path"],
                    original
                )

            response = "\n\n".join(parts)

    elif (
        any(word in normalized for word in (
            "deployment", "release", "deploy"
        ))
        and any(word in normalized for word in (
            "why", "blocked", "authorized",
            "approved", "ready"
        ))
    ):

        blockers = workflow.get(
            "blocking_reasons", []
        )

        response = (
            "**Engineering decision:** "
            + workflow["status"]
            + ".\n\n"
            "**Security assessment:** "
            + workflow.get(
                "security", {}
            ).get("status", "not-assessed")
            + ".\n\n"
            "## Recorded engineering blockers\n\n"
            + "\n".join(
                "- " + str(item)
                for item in blockers
            )
            + "\n\nDeployment is not authorized. "
            "The decision concerns software engineering "
            "qualification, not network attack predictions. "
            "[F1]"
        )

        cite(
            "F1",
            "Engineering workflow decision",
            {
                "decision": workflow["status"],
                "security": workflow.get("security"),
                "blocking_reasons": blockers,
                "deployment_authorized": False
            }
        )

    elif (
        any(word in normalized for word in (
            "performance", "benchmark",
            "latency", "throughput"
        ))
        and any(word in normalized for word in (
            "measured", "executed", "tested",
            "performed", "results"
        ))
    ):

        measured = capabilities.get(
            "performance", {}
        )

        if measured.get("benchmark_executed") is False:

            response = (
                "No runtime performance benchmark was "
                "executed during this CHRONOS investigation.\n\n"
                "The performance specialist performed "
                "source-level analysis only. "
                "Historical measurements in repository files "
                "are not current CHRONOS benchmark results.\n\n"
                "Project-specific runtime measurements "
                "are still required. [F2]"
            )

        else:

            response = (
                "Current runtime benchmark status "
                "cannot be established from the "
                "available investigation records. [F2]"
            )

        cite(
            "F2",
            "Performance qualification record",
            measured
        )

    elif (
        any(word in normalized for word in (
            "test", "validation"
        ))
        and any(word in normalized for word in (
            "passed", "executed", "run",
            "completed", "performed"
        ))
    ):

        stage = next(
            (
                item
                for item in workflow.get("stages", [])
                if item["name"] == "software-validation"
            ),
            {}
        )

        response = (
            "**Software validation status:** "
            + stage.get("status", "not-established")
            + ".\n\n"
        )

        if stage.get("reason"):

            response += (
                "**Reason:** "
                + stage["reason"]
                + ".\n\n"
            )

        response += (
            "Only executed and recorded validation "
            "results establish current test outcomes. [F3]"
        )

        cite(
            "F3",
            "Software validation record",
            stage
        )

    else:

        return None

    return {
        "project_id": report["project_id"],
        "generated_by": "deterministic-engineering-evidence",
        "authoritative": False,
        "answer": {
            "status": "answered",
            "answer": response
        },
        "citations": citations,
        "evidence": evidence,
        "limitations": [
            "Based on the stored investigation.",
            "Scanner advisories require human review.",
            "No automatic source changes were performed.",
            "Deployment is not authorized."
        ],
        "freshness": {
            "source_fingerprint": report[
                "source_fingerprint"
            ],
            "post_investigation_verified": False
        },
        "deployment_authorized": False
    }


# PERFORMANCE_CONVERSATION_V1

_previous_evidence_answer = answer


def answer(record, question):

    from backend.services.performance_evidence import (
        resolve
    )

    result = _previous_evidence_answer(record, question)

    if result is None:
        return None

    references = {
        item["id"]
        for item in result.get("citations", [])
    }

    if "F2" not in references:
        return result

    report = record["result"]

    evidence = resolve(
        report["project_id"],
        report["source_fingerprint"]
    )

    latest = evidence["latest_matching_execution"]

    if latest is None:

        result["answer"]["answer"] = (
            "No runtime benchmark was executed during "
            "this CHRONOS investigation. "
            "No verified artifact benchmark matching "
            "the investigated source fingerprint "
            "is available. [F2]"
        )

    else:

        decision = latest["decision"]

        lines = [
            "**Verified artifact performance evidence**",
            "",
            "Application: " + latest["application_id"],
            "",
            "Performance decision: " + decision["status"],
            "",
            "Passed workloads: "
            + str(decision["passed_workloads"])
            + "/"
            + str(decision["total_workloads"]),
            "",
            "Measured executions: "
            + str(decision["measured_executions"]),
            "",
            "This is a previously executed artifact "
            "benchmark, not a new measurement performed "
            "during the current conversation."
        ]

        for workload in decision["workloads"]:

            lines.append(
                "- "
                + str(workload["workload"])
                + ": "
                + str(workload["status"])
                + "; baseline P50 "
                + str(workload["baseline_p50_ms"])
                + " ms; candidate P50 "
                + str(workload["candidate_p50_ms"])
                + " ms."
            )

        lines.append(
            "Deployment remains unauthorized. [F2]"
        )

        result["answer"]["answer"] = "\n".join(lines)

    result["evidence"]["F2"] = {
        "path": "Verified performance qualification",
        "source": evidence
    }

    return result


# REMEDIATION_CONVERSATION_V1

_evidence_answer_before_remediation = answer


def answer(record, question):

    import re

    from backend.services.remediation_evidence import resolve

    result = _evidence_answer_before_remediation(
        record, question
    )

    normalized = question.lower()

    remediation_question = any(
        term in normalized
        for term in (
            "fix", "remediation", "patch",
            "resolved", "compatibility"
        )
    )

    if not remediation_question:
        return result

    report = record["result"]
    synthesis = report.get("synthesis") or {}

    references = sorted(set(
        re.findall('\\bS\\d+\\b', question.upper())
    ))

    selected = [
        item for item in synthesis.get("findings", [])
        if item["id"] in references
    ]

    if references and len(selected) != len(references):
        return result

    if not references:

        # Do not imply that a general patch question
        # refers to an arbitrary security finding.
        return result

    if result is None:
        return None

    sections = []

    for finding in selected:

        records = resolve(
            report["project_id"],
            report["source_fingerprint"],
            finding
        )

        matching = [
            item for item in records
            if item["matches_investigation_source"]
        ]

        lines = [
            "## Remediation evidence for " + finding["id"],
            "",
            "Recommended action: "
            + str(finding.get("recommendation")
                  or "Manual review required."),
            ""
        ]

        if not matching:

            lines.extend([
                "No source-matched validated patch is available "
                "for this finding.",
                "The recommendation is advisory, not an "
                "executed or verified fix."
            ])

        else:

            for item in matching:

                lines.extend([
                    "Candidate: " + item["patch_id"],
                    "Qualification: "
                    + item["qualification_status"],
                    "Compatibility: "
                    + item["compatibility_status"],
                    "Full application tests executed: "
                    + str(item["full_test_suite_executed"]),
                    "Recorded blockers:",
                    *[
                        "- " + str(reason)
                        for reason in item["blocking_reasons"]
                    ]
                ])

        if records and not matching:

            lines.append(
                "Historical remediation evidence exists "
                "but cannot qualify this source version."
            )

        ref = "R" + finding["id"][1:]

        result["evidence"][ref] = {
            "path": "Stored remediation qualification",
            "source": {
                "finding_id": finding["id"],
                "records": records
            }
        }

        result["citations"].append({
            "id": ref,
            "path": "Stored remediation qualification",
            "start_line": None,
            "end_line": None
        })

        lines.append(
            "No automatic changes or deployment. [" + ref + "]"
        )

        sections.append('\n'.join(lines))

    if sections:

        result["answer"]["answer"] = (
            '\n\n'.join(sections)
        )

    return result


# ADVISORY_PRESENTATION_V1

_answer_before_presentation = answer


def answer(record, question):

    result = _answer_before_presentation(record, question)

    if result is None:
        return None

    if result.get("generated_by") != (
        "deterministic-engineering-evidence"
    ):
        return result

    text = result.get("answer", {}).get("answer")

    if not isinstance(text, str):
        return result

    replacements = {
        "confirmed insecure code pattern":
            "potentially insecure code pattern",
        "confirmed security risk":
            "potential security risk",
        "enabling Cross-Site Scripting (XSS) attacks":
            "potentially permitting Cross-Site Scripting (XSS)",
        "These scripts would execute":
            "Such input could execute if the required exploit conditions are present"
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    result["answer"]["answer"] = text

    return result
