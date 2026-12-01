"""Deterministic central assessment from engineering records."""

def generate(report):

    project = report["project_id"]
    fingerprint = report["source_fingerprint"]
    workflow = report["workflow"]

    if (
        workflow["project_id"] != project
        or workflow.get("source_integrity_verified") is not True
        or report["deployment_authorized"] is not False
    ):
        raise ValueError("Unverified engineering evidence")

    security = workflow.get("security") or {}

    synthesis = report.get("synthesis") or {}

    blockers = workflow.get("blocking_reasons", [])

    validation = next(
        (
            stage
            for stage in workflow.get("stages", [])
            if stage["name"] == "software-validation"
        ),
        {}
    )

    facts = {
        "F1": {
            "type": "engineering-decision",
            "decision": workflow["status"],
            "security_status": security.get("status"),
            "blocking_reasons": blockers
        },
        "F2": {
            "type": "software-validation",
            "status": validation.get(
                "status", "not-assessed"
            ),
            "reason": validation.get("reason")
        },
        "F3": {
            "type": "security-evidence",
            "findings": security.get("findings"),
            "sbom_generated": security.get(
                "sbom_generated"
            )
        },
        "F4": {
            "type": "execution-boundaries",
            "performance_benchmarked": False,
            "automatic_changes_applied": False,
            "deployment_authorized": False
        }
    }

    sections = [
        {
            "title": "Engineering assessment",
            "findings": [{
                "statement": (
                    "Recorded engineering decision: "
                    + workflow["status"]
                    + ". Deployment is not authorized."
                ),
                "citations": ["F1", "F4"]
            }]
        },
        {
            "title": "Security assessment",
            "findings": [{
                "statement": (
                    "Security status: "
                    + str(security.get("status"))
                    + ". Scanner findings: "
                    + str(security.get("findings"))
                    + ". Findings are not necessarily "
                    "confirmed exploitable vulnerabilities."
                ),
                "citations": ["F1", "F3"]
            }]
        },
        {
            "title": "Software validation",
            "findings": [{
                "statement": (
                    "Current validation status: "
                    + str(validation.get(
                        "status", "not-assessed"
                    ))
                    + ". "
                    + str(validation.get("reason") or "")
                ),
                "citations": ["F2"]
            }]
        },
        {
            "title": "Performance qualification",
            "findings": [{
                "statement": (
                    "No runtime benchmark was executed "
                    "by this autonomous investigation. "
                    "Source-level performance analysis "
                    "does not establish runtime performance."
                ),
                "citations": ["F4"]
            }]
        }
    ]

    if blockers:

        sections.append({
            "title": "Engineering blockers",
            "findings": [
                {
                    "statement": str(blocker),
                    "citations": ["F1"]
                }
                for blocker in blockers
            ]
        })

    summary = (
        "The recorded engineering decision is "
        + workflow["status"]
        + ". Security status is "
        + str(security.get("status"))
        + ", with "
        + str(security.get("findings"))
        + " scanner findings. "
        "This assessment is generated from verified "
        "engineering records because AI synthesis "
        "was unavailable. Deployment is not authorized."
    )

    return {
        "schema_version": 1,
        "project_id": project,
        "source_fingerprint": fingerprint,
        "engineering_decision": workflow["status"],
        "security_status": security.get("status"),
        "status": "limited",
        "generated_by": "deterministic-engineering-fallback",
        "model": None,
        "authoritative": False,
        "answer": {
            "executive_summary": summary,
            "sections": sections
        },
        "evidence": facts,
        "finding_count": sum(
            len(section["findings"])
            for section in sections
        ),
        "citation_count": 4,
        "factual_assurance": {
            "method": "deterministic-record-projection",
            "summary_replaced": False,
            "semantic_entailment_verified": False,
            "human_factual_review_required": True
        },
        "automatic_changes_applied": False,
        "deployment_authorized": False,
        "limitations": [
            "AI synthesis was unavailable.",
            "Only recorded engineering facts are summarized.",
            "Specialist advisories require human review.",
            "No runtime benchmark was executed.",
            "Deployment is not authorized."
        ]
    }
