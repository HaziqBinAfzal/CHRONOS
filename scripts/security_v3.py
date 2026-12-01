"""Read-only normalized security evidence exporter."""

import json
import os
import re
import tempfile

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import ROOT

PROJECTS = (
    "98dcc8bfc8c7c70d",
    "ffe1918aba652502"
)

STORAGE = ROOT / "storage/security"

TARGET = (
    ROOT / "frontend/dist/chronos-v3/security"
)

FINAL = {
    "passed",
    "blocked",
    "review-required"
}

FINDING_FIELDS = (
    "engine", "category", "severity",
    "rule", "path", "line",
    "package", "installed_version",
    "fixed_version"
)


def read_json(path):

    if path.is_symlink():
        raise ValueError("Symbolic links rejected")

    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Report exceeds size limit")

    return json.loads(path.read_text())


def atomic_write(path, value):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        prefix=".security-",
        dir=path.parent
    )

    try:

        with os.fdopen(fd, "w") as output:

            json.dump(
                value,
                output,
                ensure_ascii=True,
                allow_nan=False
            )

        os.replace(temporary, path)

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def finding_metadata(item, number):

    result = {
        key: item.get(key)
        for key in FINDING_FIELDS
    }

    result["number"] = number

    if item.get("category") == "credential-exposure":

        result["message"] = (
            "Potential credential exposure. "
            "Credential content excluded."
        )

        result["secret_redacted"] = True

    else:

        result["message"] = (
            "Inspect the normalized rule and source location."
        )

    return result


def sbom_metadata(directory, report):

    if not report.get("sbom_generated"):
        return None

    try:

        document = read_json(
            directory / "sbom.json"
        )

        if document.get("bomFormat") != "CycloneDX":
            return None

        components = document.get("components") or []

        return {
            "format": "CycloneDX",
            "spec_version": document.get("specVersion"),
            "total_components": len(components),
            "components": [
                {
                    "name": item.get("name"),
                    "version": item.get("version"),
                    "type": item.get("type"),
                    "purl": item.get("purl")
                }
                for item in components[:5000]
            ],
            "truncated": len(components) > 5000
        }

    except (OSError, ValueError, TypeError):

        return None


def export(project_id):

    reports = []

    for path in STORAGE.glob("*/report.json"):

        if path.parent.is_symlink():
            continue

        if not re.fullmatch(
            r"[a-f0-9]{16}", path.parent.name
        ):
            continue

        try:

            report = read_json(path)

            if (
                report.get("project_id") != project_id
                or report.get("scan_id") != path.parent.name
                or report.get("status") not in FINAL
                or report.get("deployment_authorized")
                   is not False
            ):
                continue

            reports.append((path, report))

        except (OSError, ValueError, TypeError):

            continue

    reports.sort(
        key=lambda item: item[1].get("created_at") or "",
        reverse=True
    )

    records = []

    for path, report in reports[:30]:

        original = report.get("findings") or []

        findings = [
            finding_metadata(item, i)
            for i, item in enumerate(
                original[:2000], 1
            )
        ]

        severity = {}

        for item in original:

            level = item.get("severity") or "unknown"

            severity[level] = (
                severity.get(level, 0) + 1
            )

        snapshot = report.get("snapshot") or {}

        records.append({
            "scan_id": report["scan_id"],
            "project_id": project_id,
            "project": report.get("project"),
            "created_at": report.get("created_at"),
            "finished_at": report.get("finished_at"),
            "status": report["status"],
            "finding_count": len(original),
            "severity": severity,
            "findings": findings,
            "findings_truncated": len(original) > 2000,
            "database_age_hours": report.get(
                "database_age_hours"
            ),
            "snapshot": {
                "files": snapshot.get("files"),
                "bytes": snapshot.get("bytes"),
                "sha256": snapshot.get("sha256"),
                "omission_count": len(
                    snapshot.get("omissions") or []
                )
            },
            "engines": [
                {
                    key: engine.get(key)
                    for key in (
                        "engine", "status",
                        "duration_seconds",
                        "finding_count", "exit_code"
                    )
                }
                for engine in report.get("engines", [])
            ],
            "blocking_reasons": report.get(
                "blocking_reasons", []
            ),
            "review_reasons": report.get(
                "review_reasons", []
            ),
            "sbom": sbom_metadata(path.parent, report),
            "limitations": report.get("limitations", []),
            "deployment_authorized": False
        })

    result = {
        "schema_version": 1,
        "project_id": project_id,
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "reports": records,
        "read_only": True
    }

    atomic_write(
        TARGET / (project_id + ".json"),
        result
    )

    return result


if __name__ == "__main__":

    for project_id in PROJECTS:

        data = export(project_id)

        print(
            "[PASS]", project_id,
            "| Assessments:", len(data["reports"])
        )

        if not data["reports"]:
            continue

        latest = data["reports"][0]

        print(
            "LATEST:", latest["scan_id"],
            "|", latest["status"],
            "| Findings:", latest["finding_count"]
        )

        for finding in latest["findings"]:

            print(
                " -",
                finding["severity"],
                finding["rule"],
                finding["path"],
                "line", finding["line"]
            )
