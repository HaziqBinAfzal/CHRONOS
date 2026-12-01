"""Controlled public GitHub repository ingestion."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import fcntl

from pathlib import Path
from urllib.parse import urlsplit

from backend.engines.repository.engine import (
    ROOT, register
)

IMPORTS = ROOT / "storage/imports"

MAX_BYTES = 100 * 1024 * 1024
MAX_FILES = 20000


def normalize_url(value):

    if not isinstance(value, str):
        raise ValueError("Repository URL required")

    value = value.strip()

    if len(value) > 300:
        raise ValueError("Repository URL too long")

    parsed = urlsplit(value)

    if (
        parsed.scheme != "https"
        or parsed.netloc.lower() != "github.com"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Use a public HTTPS GitHub repository URL"
        )

    path = parsed.path.rstrip("/")

    if path.endswith(".git"):
        path = path[:-4]

    match = re.fullmatch(
        r"/([A-Za-z0-9][A-Za-z0-9-]{0,38})/"
        r"([A-Za-z0-9_.-]{1,100})",
        path
    )

    if not match:
        raise ValueError("Invalid GitHub repository path")

    owner, repository = match.groups()

    if repository in (".", ".."):
        raise ValueError("Invalid repository name")

    return (
        f"https://github.com/{owner}/{repository}.git"
    )


def git_environment():

    return {
        "PATH": "/usr/bin:/bin",
        "HOME": "/nonexistent",
        "LANG": "C.UTF-8",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_ALLOW_PROTOCOL": "https"
    }


def git(*args, timeout=120):

    result = subprocess.run(
        [
            "/usr/bin/git",
            "-c", "credential.helper=",
            "-c", "core.hooksPath=/dev/null",
            "-c", "http.followRedirects=false",
            "-c", "protocol.file.allow=never",
            "-c", "protocol.ext.allow=never",
            "-c", "submodule.recurse=false",
            *map(str, args)
        ],
        env=git_environment(),
        capture_output=True,
        text=True,
        timeout=timeout
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Git operation failed: "
            + result.stderr[-1500:]
        )

    return result.stdout.strip()


def verify_inventory(directory):

    total = 0
    count = 0

    for root, directories, files in os.walk(
        directory,
        followlinks=False
    ):

        for name in directories + files:

            path = Path(root) / name

            if path.is_symlink():
                raise ValueError(
                    "Repository contains symbolic links"
                )

            if path.is_file():

                count += 1
                total += path.stat().st_size

                if count > MAX_FILES:
                    raise ValueError("Too many files")

                if total > MAX_BYTES:
                    raise ValueError(
                        "Repository exceeds size limit"
                    )

    return {
        "files": count,
        "bytes": total
    }


def import_repository(value):

    url = normalize_url(value)

    key = hashlib.sha256(
        url.lower().encode()
    ).hexdigest()[:20]

    IMPORTS.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    if IMPORTS.is_symlink():
        raise ValueError("Invalid import directory")

    with open(IMPORTS / ".import.lock", "a") as lock:

        fcntl.flock(lock, fcntl.LOCK_EX)

        temporary = Path(tempfile.mkdtemp(
            prefix=".incoming-",
            dir=IMPORTS
        ))

        try:

            clone = temporary / "repository"

            git(
                "clone",
                "--depth", "1",
                "--single-branch",
                "--no-tags",
                "--no-recurse-submodules",
                "--no-checkout",
                "--",
                url,
                clone
            )

            verify_inventory(clone)

            commit = git(
                "-C", clone,
                "rev-parse", "HEAD"
            )

            if not re.fullmatch(
                r"[a-f0-9]{40,64}", commit
            ):
                raise ValueError(
                    "Invalid commit identity"
                )

            entries = git(
                "-C", clone,
                "ls-tree", "-r", "-l", "HEAD"
            )

            total = 0
            count = 0

            for entry in entries.splitlines():

                metadata = entry.split("\t", 1)[0]
                fields = metadata.split()

                if len(fields) != 4:
                    raise ValueError(
                        "Invalid Git tree entry"
                    )

                mode, kind, _, size = fields

                if mode not in ("100644", "100755"):
                    raise ValueError(
                        "Unsupported symbolic link or submodule"
                    )

                if kind != "blob":
                    raise ValueError(
                        "Unsupported repository object"
                    )

                total += int(size)
                count += 1

                if (
                    total > MAX_BYTES
                    or count > MAX_FILES
                ):
                    raise ValueError(
                        "Repository exceeds import limits"
                    )

            if count == 0:
                raise ValueError("Empty repository")

            git(
                "-C", clone,
                "checkout",
                "--detach", commit
            )

            inventory = verify_inventory(clone)

            destination = (
                IMPORTS / key / commit /
                url.rsplit("/", 1)[-1][:-4]
            )

            if destination.exists():

                raise ValueError(
                    "This exact commit is already imported. "
                    "Use its registered project identifier."
                )

            destination.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            clone.rename(destination)

            project = register(str(destination))

            return {
                "schema_version": 1,
                "repository_url": url,
                "commit": commit,
                "project_id": project["project_id"],
                "project": project["name"],
                "inventory": inventory,
                "history_scope": "shallow",
                "source_execution": False,
                "deployment_authorized": False
            }

        finally:

            shutil.rmtree(
                temporary,
                ignore_errors=True
            )
