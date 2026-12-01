"""Conservative repository freshness management."""

import json
import os
import re
import tempfile
from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project
)

from backend.engines.devsecops.engine import (
    source_snapshot
)

from backend.engines.knowledge.engine import (
    index, statistics
)

from backend.engines.knowledge.semantic import build


STORAGE = ROOT / "storage" / "freshness"


def fingerprint(project_id):

    if not isinstance(project_id, str):
        raise ValueError("Invalid project identifier")

    if not re.fullmatch(r"[a-f0-9]{16}", project_id):
        raise ValueError("Invalid project identifier")

    project = get_project(project_id)

    if not project:
        raise ValueError("Unknown project")

    with tempfile.TemporaryDirectory(
        prefix="chronos-freshness-"
    ) as temporary:

        target = Path(temporary) / "snapshot"
        target.mkdir(mode=0o700)

        snapshot = source_snapshot(
            Path(project["path"]),
            target
        )

        return snapshot


def save_record(path, record):

    path.parent.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        dir=path.parent,
        prefix=".freshness-"
    )

    try:

        with os.fdopen(fd, "w") as output:
            json.dump(record, output, indent=2)

        os.replace(temporary, path)

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def ensure_fresh(project_id):

    before = fingerprint(project_id)

    if not isinstance(before, dict):
        raise ValueError("Unsupported snapshot structure")

    if "omissions" not in before:
        raise ValueError("Missing snapshot omission metadata")

    if before["omissions"]:
        raise ValueError("Source snapshot contains omissions")

    digest = (
        before.get("source_sha256")
        or before.get("source_hash")
        or before.get("sha256")
        or before.get("fingerprint")
    )

    if not isinstance(digest, str) or not re.fullmatch(
        r"[a-f0-9]{64}", digest
    ):
        raise ValueError("Missing repository fingerprint")

    target = STORAGE / (project_id + ".json")

    previous = {}

    if target.exists():

        try:
            previous = json.loads(target.read_text())

        except (ValueError, OSError):
            previous = {}

    try:
        current = statistics(project_id)
    except (ValueError, KeyError):
        current = {}

    if (
        previous.get("source_fingerprint") == digest
        and current.get("source_hash")
        and previous.get("index_fingerprint")
            == current["source_hash"]
    ):
        return {
            **previous,
            "status": "unchanged"
        }

    lexical = index(project_id)
    semantic = build(project_id)

    after = fingerprint(project_id)

    if before != after:

        # Compare stable content identifiers rather than
        # timing metadata if present.
        after_digest = (
            after.get("source_sha256")
            or after.get("source_hash")
            or after.get("sha256")
            or after.get("fingerprint")
        )

        if after_digest != digest or after.get("omissions"):
            raise ValueError(
                "Repository changed during indexing"
            )

    indexed = statistics(project_id)

    if not indexed.get("source_hash"):
        raise ValueError("Index verification failed")

    record = {
        "project_id": project_id,
        "source_fingerprint": digest,
        "index_fingerprint": indexed["source_hash"],
        "indexed_at": indexed["indexed_at"],
        "status": "refreshed"
    }

    save_record(target, record)

    return record
