"""Bounded, read-only repository explorer export."""

import ast
import hashlib
import json
import os
import re
import subprocess
import tempfile

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project
)

from backend.engines.knowledge.engine import (
    connect, safe_read, statistics
)

PROJECTS = [
    "98dcc8bfc8c7c70d",
    "ffe1918aba652502"
]

TARGET = ROOT / "frontend/dist/chronos-v3/repositories"

MAX_TOTAL_BYTES = 12 * 1024 * 1024
MAX_FILES = 3000

ALLOWED = {
    ".py", ".js", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".md", ".toml",
    ".yaml", ".yml", ".sql"
}

EXCLUDED = {
    ".git", "storage", "node_modules",
    "dist", "build", ".venv", "venv",
    "__pycache__", ".cache"
}


def git(root, args):

    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=True
        )

        return result.stdout.strip()

    except (OSError, subprocess.SubprocessError):
        return None


def allowed_path(name):

    path = Path(name)

    return (
        not path.is_absolute()
        and ".." not in path.parts
        and not EXCLUDED.intersection(path.parts)
        and not any(
            part.startswith(".")
            for part in path.parts
        )
        and path.suffix.lower() in ALLOWED
        and not re.search(
            r"secret|credential|password|private.key",
            name,
            re.I
        )
    )


def python_imports(source):

    try:
        tree = ast.parse(source)

    except SyntaxError:
        return []

    imports = set()

    for node in ast.walk(tree):

        if isinstance(node, ast.Import):

            imports.update(
                item.name for item in node.names
            )

        elif isinstance(node, ast.ImportFrom):

            if node.level == 0 and node.module:
                imports.add(node.module)

    return sorted(imports)


def publish(path, value):

    path.parent.mkdir(
        parents=True, exist_ok=True
    )

    fd, temporary = tempfile.mkstemp(
        prefix=".repository-",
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


def export(project_id):

    project = get_project(project_id)

    if not project:
        raise ValueError("Unknown repository")

    root = Path(project["path"]).resolve()
    before = statistics(project_id)

    with closing(connect()) as db:

        rows = db.execute("""
            SELECT path, sha256
            FROM source_files
            WHERE project_id=?
            ORDER BY path
            LIMIT ?
        """, (
            project_id,
            MAX_FILES + 1
        )).fetchall()

    if len(rows) > MAX_FILES:
        raise ValueError("File inventory exceeds export limit")

    files = []
    excluded = 0
    total = 0

    for record in rows:

        name = record["path"]

        if not allowed_path(name):
            excluded += 1
            continue

        try:

            raw, source = safe_read(root, name)

        except (OSError, ValueError):

            excluded += 1
            continue

        digest = hashlib.sha256(raw).hexdigest()

        if digest != record["sha256"]:
            excluded += 1
            continue

        if total + len(raw) > MAX_TOTAL_BYTES:
            raise ValueError("Source export exceeds byte limit")

        total += len(raw)

        files.append({
            "path": name,
            "sha256": digest,
            "bytes": len(raw),
            "lines": len(source.splitlines()),
            "source": source,
            "imports": (
                python_imports(source)
                if name.endswith(".py")
                else []
            )
        })

    modules = {}

    for file in files:

        name = file["path"]

        if name.endswith(".py"):

            module = name[:-3].replace("/", ".")

            if module.endswith(".__init__"):
                module = module[:-9]

            modules[module] = name

    edges = []

    for file in files:

        for imported in file["imports"]:

            if imported in modules:

                edges.append({
                    "source": file["path"],
                    "target": modules[imported]
                })

    log = git(root, [
        "log", "-30",
        "--format=%h%x09%cI"
    ])

    commits = []

    for line in (log or "").splitlines():

        fields = line.split("\t", 1)

        if len(fields) == 2:

            commits.append({
                "commit": fields[0],
                "date": fields[1]
            })

    status = git(root, [
        "status", "--porcelain"
    ])

    after = statistics(project_id)

    if before["source_hash"] != after["source_hash"]:
        raise ValueError("Index changed during export")

    report = {
        "schema_version": 1,
        "project_id": project_id,
        "name": project.get("name", root.name),
        "exported_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "index_fingerprint": after["source_hash"],
        "indexed_at": after["indexed_at"],
        "git": {
            "branch": git(root, [
                "branch", "--show-current"
            ]),
            "head": git(root, [
                "rev-parse", "HEAD"
            ]),
            "dirty": (
                bool(status)
                if status is not None else None
            ),
            "commits": commits
        },
        "file_count": len(files),
        "excluded_count": excluded,
        "total_bytes": total,
        "files": files,
        "dependencies": edges,
        "scope": "Permitted indexed source export",
        "read_only": True
    }

    publish(
        TARGET / (project_id + ".json"),
        report
    )

    return report


if __name__ == "__main__":

    for project_id in PROJECTS:

        result = export(project_id)

        print(
            "[PASS]", result["name"],
            "| Files:", result["file_count"],
            "| Excluded:", result["excluded_count"],
            "| Dependencies:", len(
                result["dependencies"]
            ),
            "| Bytes:", result["total_bytes"]
        )
