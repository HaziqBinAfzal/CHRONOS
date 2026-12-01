"""Targeted source credential inspection for CHRONOS."""

import re
from pathlib import Path


RULES = {
    "private-key": re.compile(
        r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    ),
    "github-token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}"
        r"|github_pat_[A-Za-z0-9_]{40,255})\b"
    ),
    "aws-access-key": re.compile(
        r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    ),
    "hardcoded-credential": re.compile(
        r"""(?i)\b(?:password|api_key|secret_key|access_token)"""
        r"""\s*[:=]\s*["'][^"'\r\n]{12,}["']"""
    )
}

SCOPES = (
    "applications",
    "infrastructure",
    "config"
)

IGNORED = {
    "__pycache__",
    ".pytest_cache",
    ".git",
    "node_modules",
    ".venv"
}

MAX_FILE_BYTES = 2 * 1024 * 1024


def inspect_source(root):

    root = Path(root).resolve()

    findings = []
    inspected = 0

    def finding(rule, path, line=None):

        findings.append({
            "rule": rule,
            "file": path.relative_to(root).as_posix(),
            "line": line,
            "severity": "high"
        })

    for scope in SCOPES:

        directory = root / scope

        if directory.is_symlink():
            finding("unexpected-symlink", directory)
            continue

        if not directory.is_dir():
            finding("missing-source-scope", directory)
            continue

        for path in sorted(directory.rglob("*")):

            relative = path.relative_to(root)

            if any(
                part in IGNORED
                for part in relative.parts
            ):
                continue

            if path.is_symlink():
                finding("unexpected-symlink", path)
                continue

            if not path.is_file():
                continue

            if path.suffix == ".pyc":
                continue

            inspected += 1

            if path.stat().st_size > MAX_FILE_BYTES:
                finding("inspection-size-limit", path)
                continue

            if path.name in (
                "id_rsa", "id_ed25519", "id_ecdsa"
            ) or path.suffix.lower() in (
                ".key", ".p12", ".pfx"
            ):
                finding("sensitive-key-file", path)

            try:
                content = path.read_text(
                    encoding="utf-8"
                )
            except UnicodeError:
                finding("uninspectable-file", path)
                continue

            for number, line in enumerate(
                content.splitlines(), start=1
            ):

                for name, pattern in RULES.items():

                    if pattern.search(line):
                        finding(name, path, number)

    return {
        "schema_version": 1,
        "engine": "source-credential-inspection",
        "status": (
            "blocked" if findings else "passed"
        ),
        "inspected_files": inspected,
        "scopes": list(SCOPES),
        "findings": findings,
        "release_permitted": not bool(findings)
    }
