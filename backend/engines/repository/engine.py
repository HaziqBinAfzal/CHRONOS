"""Read-only repository intelligence for trusted local projects."""

import hashlib
import json
import os
import sqlite3
import stat
import subprocess

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
DATABASE = ROOT / "storage/projects/projects.db"

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sh": "Shell",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML"
}

MANIFESTS = {
    "package.json": "Node.js",
    "package-lock.json": "npm",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "Pipfile": "Pipenv",
    "poetry.lock": "Poetry",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Maven",
    "build.gradle": "Gradle",
    "Dockerfile": "Docker",
    "compose.yaml": "Docker Compose",
    "compose.yml": "Docker Compose",
    "docker-compose.yml": "Docker Compose"
}

EXCLUDED = {
    ".git", "node_modules", ".venv",
    "venv", "__pycache__", "dist",
    "build", "storage", ".next",
    "coverage", ".cache", "vendor",
    "test-results", "playwright-report"
}

MAX_FILES = 20000
MAX_FILE_SIZE = 1024 * 1024


def now():
    return datetime.now(timezone.utc).isoformat()


def git(path, *args):

    result = subprocess.run(
        ["git", "--no-optional-locks", "-C",
         str(path), *args],
        capture_output=True,
        text=True,
        timeout=30,
        env={
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0"
        }
    )

    if result.returncode:
        raise ValueError(
            "Git inspection failed: " + args[0]
        )

    return result.stdout.strip()


def connect():

    DATABASE.parent.mkdir(
        parents=True, exist_ok=True
    )

    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row

    db.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            report TEXT NOT NULL
        )
    """)

    return db


def sensitive(path):

    name = path.name.lower()

    return (
        name.startswith(".env")
        or name in {
            ".npmrc", ".pypirc",
            "credentials.json",
            "secrets.json",
            "id_rsa", "id_ed25519"
        }
        or path.suffix.lower() in {
            ".pem", ".key", ".p12",
            ".pfx", ".kdbx"
        }
        or any(
            p.lower() in {
                "secrets", "credentials",
                ".ssh", ".aws"
            }
            for p in path.parts
        )
    )


def inventory(path):

    raw = subprocess.check_output(
        [
            "git", "-C", str(path),
            "ls-files", "-z", "--cached",
            "--others", "--exclude-standard"
        ],
        timeout=30
    )

    names = sorted(set(
        os.fsdecode(item)
        for item in raw.split(b"\0")
        if item
    ))

    files = []
    excluded = 0
    truncated = False

    for name in names:

        relative = Path(name)

        if (
            relative.is_absolute()
            or ".." in relative.parts
            or set(relative.parts) & EXCLUDED
            or sensitive(relative)
        ):
            excluded += 1
            continue

        candidate = path / relative

        try:
            if any(
                item.is_symlink()
                for item in (
                    path / Path(*relative.parts[:i])
                    for i in range(
                        1, len(relative.parts) + 1
                    )
                )
            ):
                excluded += 1
                continue

            metadata = candidate.lstat()

            if (
                not stat.S_ISREG(metadata.st_mode)
                or not candidate.resolve()
                .is_relative_to(path)
                or metadata.st_size > MAX_FILE_SIZE
            ):
                excluded += 1
                continue

        except OSError:
            excluded += 1
            continue

        if len(files) >= MAX_FILES:
            truncated = True
            break

        files.append({
            "path": name,
            "bytes": metadata.st_size,
            "language": LANGUAGES.get(
                candidate.suffix.lower()
            ),
            "manifest": (
                "Docker"
                if candidate.name.lower().endswith(".dockerfile")
                else MANIFESTS.get(candidate.name)
            )
        })

    return files, excluded, truncated


def inspect_repository(directory):

    path = Path(directory).expanduser().resolve()

    if not path.is_dir():
        raise ValueError("Project directory not found")

    repository_root = Path(
        git(path, "rev-parse", "--show-toplevel")
    ).resolve()

    if repository_root != path:
        raise ValueError(
            "Provide the repository root directory"
        )

    files, excluded, truncated = inventory(path)

    languages = Counter()
    frameworks = set()
    manifests = []

    for file in files:

        if file["language"]:
            languages[file["language"]] += 1

        if file["manifest"]:
            frameworks.add(file["manifest"])
            manifests.append(file["path"])

        if Path(file["path"]).name == "package.json":

            try:
                package = json.loads(
                    (path / file["path"]).read_text()
                )

                dependencies = {
                    **package.get("dependencies", {}),
                    **package.get("devDependencies", {})
                }

                for name, framework in {
                    "react": "React",
                    "next": "Next.js",
                    "vue": "Vue",
                    "vite": "Vite",
                    "express": "Express",
                    "typescript": "TypeScript",
                    "@playwright/test": "Playwright"
                }.items():

                    if name in dependencies:
                        frameworks.add(framework)

            except (OSError, ValueError, TypeError):
                pass

    try:
        head = git(path, "rev-parse", "HEAD")

        commits = git(
            path, "log", "-20",
            "--format=%h%x09%aI%x09%s"
        ).splitlines()

        commit_count = int(
            git(path, "rev-list", "--count", "HEAD")
        )

    except ValueError:
        head = None
        commits = []
        commit_count = 0

    branch = git(
        path, "rev-parse", "--abbrev-ref", "HEAD"
    ) if head else git(
        path, "symbolic-ref", "--short", "HEAD"
    )

    status = git(
        path, "status", "--porcelain"
    )

    return {
        "schema_version": 1,
        "name": path.name,
        "path": str(path),
        "inspected_at": now(),
        "git": {
            "branch": branch,
            "head": head,
            "dirty": bool(status),
            "commit_count": commit_count,
            "recent_commits": commits
        },
        "inventory": {
            "files": len(files),
            "bytes": sum(
                item["bytes"] for item in files
            ),
            "excluded_files": excluded,
            "truncated": truncated,
            "languages": dict(
                languages.most_common()
            ),
            "technologies": sorted(frameworks),
            "manifests": manifests
        },
        "files": files
    }


def register(directory):

    report = inspect_repository(directory)

    project_id = hashlib.sha256(
        report["path"].encode()
    ).hexdigest()[:16]

    report["project_id"] = project_id

    with connect() as db:

        db.execute("""
            INSERT INTO projects
                (id, name, path, created_at,
                 updated_at, report)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                updated_at=excluded.updated_at,
                report=excluded.report
        """, (
            project_id,
            report["name"],
            report["path"],
            now(),
            now(),
            json.dumps(report)
        ))

    return report


def list_projects():

    with connect() as db:

        rows = db.execute("""
            SELECT id, name, path,
                   created_at, updated_at
            FROM projects
            ORDER BY updated_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def get_project(project_id):

    with connect() as db:

        row = db.execute(
            "SELECT report FROM projects WHERE id=?",
            (project_id,)
        ).fetchone()

    if not row:
        raise ValueError("Project not found")

    return json.loads(row["report"])
