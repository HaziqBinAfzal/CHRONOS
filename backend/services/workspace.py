"""Read-only workspace data aggregation."""

import json
import re

from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, list_projects
)


def reports(folder, filename):

    directory = ROOT / "storage" / folder

    results = []

    for path in directory.glob("*/" + filename):

        try:

            if path.is_symlink():
                continue

            if path.stat().st_size > 32 * 1024 * 1024:
                continue

            data = json.loads(path.read_text())

            if isinstance(data, dict):
                results.append(data)

        except (OSError, ValueError):
            continue

    return sorted(
        results,
        key=lambda item: (
            item.get("created_at") or ""
        ),
        reverse=True
    )


def select(data, keys):

    return {
        key: data.get(key)
        for key in keys
    }


def workspace(project_id=None):

    if project_id is not None:

        if not re.fullmatch(
            r"[a-f0-9]{16}", project_id
        ):

            raise ValueError("Invalid project identifier")

    projects = list_projects()

    if project_id is not None:

        projects = [
            item for item in projects
            if item.get("project_id", item.get("id"))
            == project_id
        ]

        if not projects:
            raise ValueError("Project not found")

    def scoped(folder, filename):

        data = reports(folder, filename)

        if project_id is not None:

            data = [
                item for item in data
                if item.get("project_id") == project_id
            ]

        return data[:30]

    workflows = scoped(
        "workflows", "workflow.json"
    )

    security = scoped(
        "security", "report.json"
    )

    remediation = scoped(
        "remediation", "report.json"
    )

    releases = scoped(
        "governance", "release.json"
    )

    applications = scoped(
        "application-releases", "application.json"
    )

    return {
        "schema_version": 1,
        "project_id": project_id,
        "projects": [
            {
                "id": item.get(
                    "project_id", item.get("id")
                ),
                "name": item.get("name"),
                "updated_at": item.get("updated_at")
            }
            for item in projects
        ],
        "workflows": [
            select(item, (
                "workflow_id", "project_id",
                "project", "status", "created_at",
                "duration_seconds", "blocking_reasons",
                "source_integrity_verified",
                "deployment_authorized"
            ))
            for item in workflows
        ],
        "security": [
            select(item, (
                "scan_id", "project_id", "project",
                "status", "created_at",
                "finding_count", "sbom_generated"
            ))
            for item in security
        ],
        "remediation": [
            select(item, (
                "patch_id", "project_id",
                "project", "status", "created_at",
                "finding", "comparison",
                "compatibility_status"
            ))
            for item in remediation
        ],
        "releases": [
            select(item, (
                "release_id", "project_id",
                "project", "status",
                "created_at", "artifact_sha256",
                "approval_recorded",
                "deployment_authorized"
            ))
            for item in releases
        ],
        "applications": [
            select(item, (
                "application_id", "project_id",
                "project", "status",
                "created_at", "artifact_bytes",
                "deployment_authorized"
            ))
            for item in applications
        ],
        "capabilities": {
            "repository_intelligence": True,
            "engineering_workflows": True,
            "security_assessment": True,
            "remediation_advisory": True,
            "deployment_activation": False
        }
    }
