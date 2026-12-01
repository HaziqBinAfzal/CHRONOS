"""Read-only resolution of project-specific remediation evidence."""

import json
import re

from pathlib import Path

from backend.services.remediation_orchestrator import qualify

ROOT = Path(__file__).resolve().parents[2]


def resolve(project_id, source_fingerprint, finding=None):

    if not re.fullmatch(r"[a-f0-9]{16}", project_id):
        raise ValueError("Invalid project identity")

    if not re.fullmatch(r"[a-f0-9]{64}", source_fingerprint):
        raise ValueError("Invalid source fingerprint")

    records = []

    root = ROOT / "storage/remediation"

    if not root.is_dir() or root.is_symlink():
        return records

    for directory in sorted(root.iterdir()):

        if (
            directory.is_symlink()
            or not directory.is_dir()
            or not re.fullmatch(
                r"[a-f0-9]{16}", directory.name
            )
        ):
            continue

        path = directory / "report.json"

        try:

            if (
                not path.is_file()
                or path.is_symlink()
                or path.stat().st_size > 32 * 1024 * 1024
            ):
                continue

            raw = json.loads(path.read_text())

            if raw.get("project_id") != project_id:
                continue

            record = qualify(directory.name)

            if record["project_id"] != project_id:
                continue

            if finding is not None:

                original = record["finding"]

                if (
                    original["rule"] != finding.get("rule")
                    or original["path"] != finding.get("path")
                ):
                    continue

            record["matches_investigation_source"] = (
                record["source_fingerprint"]
                == source_fingerprint
            )

            records.append(record)

        except (
            OSError, ValueError, KeyError,
            TypeError, AssertionError
        ):
            continue

    return records
