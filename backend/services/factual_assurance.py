"""Deterministic factual boundaries for AI-generated assessments."""

import re

from collections import Counter


def authoritative_facts(report):

    workflow = report["workflow"]
    security = workflow.get("security") or {}
    synthesis = report.get("synthesis") or {}

    validation_stage = next(
        (
            stage for stage in workflow.get("stages", [])
            if stage.get("name") == "software-validation"
        ),
        {}
    )

    return {
        "project_id": report["project_id"],
        "decision": workflow["status"],
        "security_status": security.get(
            "status", "not-assessed"
        ),
        "finding_count": security.get("findings"),
        "analyzed_count": synthesis.get("analyzed_count"),
        "validation_status": validation_stage.get(
            "status", "not-executed"
        ),
        "validation_result": (
            validation_stage.get("result") or {}
        ),
        "validation_reason": validation_stage.get("reason"),
        "source_integrity_verified": (
            workflow.get("source_integrity_verified") is True
        ),
        "execution_approved": (
            report.get("execution_approved") is True
        ),
        "performance_measured": False,
        "automatic_changes_applied": False,
        "deployment_authorized": False
    }


def inspect_claim(value, facts):

    value = str(value)
    violations = []

    patterns = {
        "unverified-exploitability": (
            r"\bconfirmed\s+(?:\w+[\s-]+){0,5}"
            r"(?:vulnerabilit(?:y|ies)|exploits?|XSS|RCE)\b"
            r"|\b(?:vulnerabilit(?:y|ies)|exploits?)"
            r"\s+(?:are|were|is)\s+confirmed\b"
        ),
        "unsupported-security-guarantee": (
            r"\b(?:completely secure|fully secure|"
            r"guaranteed secure|zero security risks|"
            r"prevents all tampering)\b"
        ),
        "unsupported-authorization": (
            r"\b(?:deployment|release)\s+"
            r"(?:is\s+)?(?:authorized|approved)\b"
        ),
        "unverified-missing-controls": (
            r"\b(?:no|lack of|lacks|missing|absence of)\s+"
            r"(?:runtime\s+)?(?:authentication|"
            r"authorization|RBAC|access controls?)\b"
        )
    }

    if facts["validation_status"] != "completed":

        patterns["unexecuted-test-success"] = (
            r"\b\d+\s*/\s*\d+\s+(?:tests?\s+)?passed\b"
            r"|\b(?:all|unit|integration|regression|"
            r"backend|software)\s+tests?\s+"
            r"(?:have\s+)?passed\b"
        )

    if facts["security_status"] == "review-required":

        patterns["incorrect-security-status"] = (
            r"\bsecurity\s+(?:assessment|validation|scan)"
            r"\s+(?:has\s+)?failed\b"
            r"|\bfails\s+security\s+validation\b"
        )

    if not facts["performance_measured"]:

        patterns["unsupported-benchmark"] = (
            r"\b(?:measured|achieved|demonstrated)\s+"
            r"(?:a\s+)?(?:latency|throughput|"
            r"speedup|performance improvement)\b"
        )

    for rule, pattern in patterns.items():

        if re.search(pattern, value, re.IGNORECASE):

            violations.append(rule)

    return sorted(set(violations))


def build_summary(facts):

    lines = [
        "Engineering decision: "
        + facts["decision"].replace("-", " ") + ".",

        "Security assessment: "
        + facts["security_status"].replace("-", " ") + "."
    ]

    if facts["finding_count"] is not None:

        lines.append(
            f"Security scanners reported "
            f"{facts['finding_count']} finding(s). "
            "Exploitability requires separate verification."
        )

    if facts["analyzed_count"] is not None:

        lines.append(
            f"{facts['analyzed_count']} finding(s) "
            "received evidence-linked advisory analysis."
        )

    if facts["validation_status"] != "completed":

        lines.append(
            "Software validation was not completed. "
            "No current test success is established."
        )

    lines.append(
        "Performance benchmarking was not performed. "
        "Automatic changes and deployment are not authorized."
    )

    return " ".join(lines)


def assure(report, central):

    if (
        central["project_id"] != report["project_id"]
        or central["source_fingerprint"]
            != report["source_fingerprint"]
        or central["deployment_authorized"] is not False
        or central["authoritative"] is not False
    ):
        raise ValueError("Invalid central evidence identity")

    facts = authoritative_facts(report)

    if (
        central["engineering_decision"] != facts["decision"]
        or central["security_status"] != facts["security_status"]
    ):
        raise ValueError("Engineering decision mismatch")

    sections = []
    rejected = []

    original_summary = central["answer"]["executive_summary"]

    summary_violations = inspect_claim(
        original_summary, facts
    )

    for section in central["answer"]["sections"]:

        title = section["title"]
        title_violations = inspect_claim(title, facts)

        accepted = []

        for finding in section["findings"]:

            statement = finding["statement"]

            violations = sorted(set(
                title_violations
                + inspect_claim(statement, facts)
            ))

            if violations:

                rejected.append({
                    "section": title,
                    "statement": statement,
                    "citations": finding["citations"],
                    "violations": violations
                })

                continue

            accepted.append({
                "statement": statement,
                "citations": finding["citations"],
                "verification": (
                    "citation-validated-advisory"
                )
            })

        if accepted:

            sections.append({
                "title": title,
                "findings": accepted
            })

    used = sorted({
        identifier
        for section in sections
        for finding in section["findings"]
        for identifier in finding["citations"]
    })

    for identifier in used:

        if identifier not in central["evidence"]:
            raise ValueError("Unknown evidence reference")

    accepted_count = sum(
        len(section["findings"])
        for section in sections
    )

    return {
        **central,
        "status": "completed" if sections else "limited",
        "answer": {
            "executive_summary": build_summary(facts),
            "sections": sections
        },
        "finding_count": accepted_count,
        "citations": used,
        "evidence": {
            identifier: central["evidence"][identifier]
            for identifier in used
        },
        "factual_assurance": {
            "status": (
                "filtered" if rejected or summary_violations
                else "checked"
            ),
            "method": "deterministic-claim-boundary-checks",
            "facts": facts,
            "accepted_findings": accepted_count,
            "rejected_findings": len(rejected),
            "summary_replaced": True,
            "summary_violations": summary_violations,
            "rejection_categories": dict(Counter(
                violation
                for item in rejected
                for violation in item["violations"]
            )),
            "human_factual_review_required": True,
            "semantic_entailment_verified": False
        },
        "limitations": [
            "Executive summary is generated from deterministic records.",
            "AI findings are advisory and citation-validated.",
            "Pattern checks detect selected unsupported claims only.",
            "Passing assurance does not establish factual correctness.",
            "Human review remains required."
        ],
        "authoritative": False,
        "automatic_changes_applied": False,
        "deployment_authorized": False
    }
