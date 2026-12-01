"""Evidence-bound engineering assessment synthesis."""

import json
import re
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]

SEVERITY = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
    "unknown": 5
}


def load_json(path):

    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 32 * 1024 * 1024
    ):
        raise ValueError("Invalid evidence file")

    value = json.loads(path.read_text())

    if not isinstance(value, dict):
        raise ValueError("Invalid evidence object")

    return value


def text(value, limit=4000):

    if not isinstance(value, str):
        return ""

    return value[:limit]


def synthesize(report):

    project = report["project_id"]
    workflow = report["workflow"]
    security = workflow.get("security") or {}

    if (
        workflow["project_id"] != project
        or report["deployment_authorized"] is not False
        or workflow["deployment_authorized"] is not False
        or not workflow.get("source_integrity_verified")
    ):
        raise ValueError("Unverified investigation evidence")

    scan_id = security.get("scan_id", "")

    if not re.fullmatch(r"[a-f0-9]{16}", scan_id):
        raise ValueError("Invalid security scan identity")

    directory = ROOT / "storage/security" / scan_id

    scan = load_json(directory / "report.json")

    if (
        scan["project_id"] != project
        or scan["scan_id"] != scan_id
        or scan["status"] != security["status"]
        or scan["deployment_authorized"] is not False
        or scan["snapshot"]["sha256"]
            != workflow["source_snapshot"]["sha256"]
        or report["source_fingerprint"]
            != workflow["source_snapshot"]["sha256"]
    ):
        raise ValueError("Security evidence identity mismatch")

    raw_findings = scan.get("findings", [])

    if len(raw_findings) != security["findings"]:
        raise ValueError("Finding count mismatch")

    advisories = {}

    path = directory / "remediation.json"

    if path.exists():

        advisory = load_json(path)

        if (
            advisory["scan_id"] != scan_id
            or advisory["project_id"] != project
            or advisory["security_status"] != scan["status"]
            or advisory["deployment_authorized"] is not False
            or advisory["automatic_changes_applied"] is not False
        ):
            raise ValueError("Advisory identity mismatch")

        for item in advisory.get("findings", []):

            number = item.get("finding_number")

            if type(number) is not int:
                raise ValueError("Invalid finding number")

            if number in advisories:
                raise ValueError("Duplicate advisory")

            advisories[number] = item

    findings = []

    for number, raw in enumerate(raw_findings, 1):

        severity = str(
            raw.get("severity", "unknown")
        ).lower()

        if severity not in SEVERITY:
            severity = "unknown"

        rule = raw.get("rule") or raw.get("rule_id")

        result = {
            "id": f"S{number}",
            "severity": severity,
            "engine": text(raw.get("engine"), 100),
            "category": text(raw.get("category"), 150),
            "rule": text(rule, 250),
            "path": text(raw.get("path"), 500),
            "line": raw.get("line"),
            "package": text(raw.get("package"), 200),
            "installed_version": text(
                raw.get("installed_version"), 100
            ),
            "fixed_version": text(
                raw.get("fixed_version"), 100
            ),
            "analysis_status": "not-analyzed",
            "classification": "needs-review",
            "summary": "Scanner finding requires human review.",
            "impact": "Exploitability has not been established.",
            "recommendation": (
                "Inspect the affected source and verify "
                "the finding before applying changes."
            ),
            "validation_steps": [],
            "advisory": True
        }

        item = advisories.get(number, {})

        if item.get("status") == "analyzed":

            evidence = item.get("evidence", {})

            e1 = evidence.get("E1", {})

            answer = item.get("answer", {})

            refs = answer.get("citations", [])

            identity_matches = (
                e1.get("rule") == rule
                and e1.get("path") == raw.get("path")
                and e1.get("severity") == raw.get("severity")
                and e1.get("engine") == raw.get("engine")
                and e1.get("line") == raw.get("line")
            )

            citations_valid = (
                isinstance(refs, list)
                and bool(refs)
                and all(
                    isinstance(ref, str) and ref in evidence
                    for ref in refs
                )
            )

            if identity_matches and citations_valid:

                for key in (
                    "summary", "impact",
                    "recommendation", "classification"
                ):
                    if isinstance(answer.get(key), str):
                        result[key] = text(answer[key])

                result["validation_steps"] = [
                    text(step, 1000)
                    for step in answer.get("validation_steps", [])
                    if isinstance(step, str)
                ][:12]

                result["analysis_status"] = "analyzed"

                result["method"] = text(
                    item.get("method"), 100
                )

        findings.append(result)

    findings.sort(
        key=lambda item: SEVERITY[item["severity"]]
    )

    counts = dict(Counter(
        item["severity"] for item in findings
    ))

    analyzed = sum(
        item["analysis_status"] == "analyzed"
        for item in findings
    )

    stages = {
        item["name"]: item
        for item in workflow.get("stages", [])
    }

    index = stages.get(
        "source-index", {}
    ).get("result") or {}

    snapshot = workflow["source_snapshot"]

    validation = workflow.get("validation")

    actions = []

    if findings:

        actions.append({
            "priority": "Review first",
            "action": (
                "Review scanner findings in severity order. "
                "Verify exploitability before remediation."
            ),
            "evidence": [
                item["id"] for item in findings
            ]
        })

    if not validation or validation.get("status") != "passed":

        actions.append({
            "priority": "Before release",
            "action": (
                "Establish supported software validation "
                "and obtain execution approval before testing."
            ),
            "evidence": ["software-validation"]
        })

    actions.append({
        "priority": "Before production",
        "action": (
            "Establish project-specific performance "
            "and deployment qualification."
        ),
        "evidence": ["assessment-scope"]
    })

    return {
        "schema_version": 1,
        "project_id": project,
        "scan_id": scan_id,
        "source_fingerprint": snapshot["sha256"],
        "engineering_decision": workflow["status"],
        "security_status": scan["status"],
        "inventory": {
            "files": snapshot["files"],
            "bytes": snapshot["bytes"],
            "indexed_files": index.get("indexed_files", 0),
            "chunks": index.get("chunks", 0)
        },
        "finding_count": len(findings),
        "analyzed_count": analyzed,
        "severity_counts": counts,
        "findings": findings,
        "recommended_actions": actions,
        "validation_status": (
            validation.get("status")
            if validation else "not-executed"
        ),
        "limitations": [
            "Scanner findings are not confirmed exploits.",
            "AI recommendations are advisory.",
            "Checksum integrity does not establish authenticity.",
            "No automatic changes were applied.",
            "Performance qualification was not performed."
        ],
        "automatic_changes_applied": False,
        "deployment_authorized": False
    }
