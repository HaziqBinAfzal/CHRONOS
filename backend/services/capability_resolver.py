"""Evidence-based engineering capability status."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def resolve(report):

    project = report["project_id"]
    workflow = report["workflow"]

    if (
        workflow["project_id"] != project
        or report["deployment_authorized"] is not False
    ):
        raise ValueError("Invalid project evidence")

    synthesis = report.get("synthesis") or {}

    verified = (
        synthesis.get("project_id") == project
        and synthesis.get("source_fingerprint")
            == report["source_fingerprint"]
        and synthesis.get("deployment_authorized") is False
    )

    findings = synthesis.get("findings", []) if verified else []

    advisories = [
        item for item in findings
        if item.get("analysis_status") == "analyzed"
    ]

    stages = {
        item["name"]: item
        for item in workflow.get("stages", [])
    }

    validation = stages.get("software-validation", {})

    return {
        "project_id": project,
        "source_fingerprint": report["source_fingerprint"],
        "engineering_decision": workflow["status"],
        "performance": {
            "engine_available": (
                ROOT / "backend/engines/release/performance.py"
            ).is_file(),
            "benchmark_executed": False,
            "status": "measurement-required"
        },
        "remediation": {
            "advisory_count": len(advisories),
            "validated_patch_count": 0,
            "automatic_changes_applied": False
        },
        "validation": {
            "status": validation.get(
                "status", "not-executed"
            ),
            "reason": validation.get("reason")
        },
        "deployment_authorized": False
    }


# PERFORMANCE_EVIDENCE_BRIDGE_V1

_resolve_capabilities = resolve


def resolve(report):

    from backend.services.performance_evidence import (
        resolve as resolve_performance
    )

    result = _resolve_capabilities(report)

    evidence = resolve_performance(
        report["project_id"],
        report["source_fingerprint"]
    )

    result["performance"]["verified_evidence"] = evidence

    latest = evidence["latest_matching_execution"]

    if latest is not None:

        result["performance"]["status"] = (
            latest["decision"]["status"]
        )

        result["performance"][
            "matching_artifact_benchmark_available"
        ] = True

    else:

        result["performance"][
            "matching_artifact_benchmark_available"
        ] = False

    # Existing execution records do not mean that a
    # benchmark was performed during this investigation.

    result["performance"]["benchmark_executed"] = False

    return result
