"""Read-only remediation evidence exporter."""

import hashlib
import json
import os
import re
import tempfile

from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import ROOT

STORAGE = ROOT / "storage/remediation"

TARGET = (
    ROOT / "frontend/dist/chronos-v3/remediation"
)

PROJECTS = (
    "98dcc8bfc8c7c70d",
    "ffe1918aba652502"
)


def read_json(path):

    if path.is_symlink():
        raise ValueError("Symlink rejected")

    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Evidence exceeds limit")

    return json.loads(path.read_text())


def publish(path, record):

    path.parent.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        prefix=".remediation-",
        dir=path.parent
    )

    try:

        with os.fdopen(fd, "w") as output:

            json.dump(
                record,
                output,
                ensure_ascii=True,
                allow_nan=False
            )

        os.replace(temporary, path)

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def verified_patch(directory, report):

    path = directory / "candidate.patch"

    try:

        if path.is_symlink():
            return None

        if path.stat().st_size > 65536:
            return None

        raw = path.read_bytes()

        digest = hashlib.sha256(raw).hexdigest()

        if digest != report.get("patch_sha256"):
            return None

        finding = report["finding"]

        name = finding["package"]
        old = finding["old_version"]
        new = finding["proposed_version"]
        target = finding["path"]

        if not re.fullmatch(
            r"[A-Za-z0-9_.-]+", name
        ):
            return None

        if not all(
            re.fullmatch(r"[0-9.]+", value)
            for value in (old, new)
        ):
            return None

        relative = Path(target)

        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.name != "requirements.txt"
        ):
            return None

        text = raw.decode("utf-8")
        lines = text.splitlines()

        expected = {
            "--- a/" + target,
            "+++ b/" + target,
            "-" + name + "==" + old,
            "+" + name + "==" + new
        }

        for line in lines:

            if line in expected:
                continue

            if re.fullmatch(
                r"@@ -[0-9,]+ \+[0-9,]+ @@",
                line
            ):
                continue

            return None

        if not expected.issubset(set(lines)):
            return None

        return {
            "text": text,
            "sha256": digest,
            "fingerprint_verified": True
        }

    except (
        OSError, ValueError,
        TypeError, KeyError
    ):

        return None


def compatibility(directory, report):

    try:

        data = read_json(
            directory / "compatibility.json"
        )

        if (
            data.get("patch_id") != report["patch_id"]
            or data.get("project_id") != report["project_id"]
            or data.get("deployment_authorized") is not False
        ):
            return None

        environments = {}

        for name, item in (
            data.get("environments") or {}
        ).items():

            if name not in ("baseline", "candidate"):
                continue

            environments[name] = {
                key: value
                for key, value in item.items()
                if type(value) in (
                    bool, int, float
                )
            }

        return {
            "status": data.get("status"),
            "created_at": data.get("created_at"),
            "finished_at": data.get("finished_at"),
            "duration_seconds": data.get(
                "duration_seconds"
            ),
            "full_test_suite_executed": data.get(
                "full_test_suite_executed"
            ),
            "original_source_verified": data.get(
                "original_source_verified"
            ),
            "security_status": data.get(
                "security_status"
            ),
            "environments": environments,
            "limitations": data.get("limitations", [])
        }

    except (
        OSError, ValueError,
        TypeError, KeyError
    ):

        return None


def export(project_id):

    records = []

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
                or report.get("patch_id") != path.parent.name
                or report.get("deployment_authorized")
                   is not False
                or report.get("source_modified")
                   is not False
                or report.get("status") == "running"
            ):
                continue

            finding = report.get("finding") or {}

            record = {
                "patch_id": report["patch_id"],
                "project_id": project_id,
                "project": report.get("project"),
                "created_at": report.get("created_at"),
                "status": report.get("status"),
                "finding": {
                    key: finding.get(key)
                    for key in (
                        "rule", "path", "package",
                        "old_version", "proposed_version"
                    )
                },
                "scan_id": report.get("scan_id"),
                "baseline_scan_id": report.get(
                    "baseline_scan_id"
                ),
                "candidate_scan_id": report.get(
                    "candidate_scan_id"
                ),
                "comparison": report.get("comparison"),
                "original_source_verified": report.get(
                    "original_source_verified"
                ),
                "source_modified": False,
                "deployment_authorized": False,
                "human_approval_required": True,
                "patch": verified_patch(
                    path.parent, report
                ),
                "compatibility": compatibility(
                    path.parent, report
                ),
                "limitations": report.get(
                    "limitations", []
                )
            }

            records.append(record)

        except (
            OSError, ValueError,
            TypeError, KeyError
        ):

            continue

    records.sort(
        key=lambda item: item.get("created_at") or "",
        reverse=True
    )

    result = {
        "schema_version": 1,
        "project_id": project_id,
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "read_only": True,
        "records": records[:30]
    }

    publish(
        TARGET / (project_id + ".json"),
        result
    )

    return result


if __name__ == "__main__":

    for project in PROJECTS:

        result = export(project)

        print(
            "[PASS]", project,
            "| Remediation candidates:",
            len(result["records"])
        )

        for record in result["records"]:

            print(
                record["patch_id"],
                record["status"],
                "| Verified diff:",
                bool(record["patch"]),
                "| Compatibility:",
                (record["compatibility"] or {})
                .get("status", "Unavailable")
            )
