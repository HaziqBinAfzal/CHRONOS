"""Read-only source intelligence for registered local projects."""

import ast
import hashlib
import os
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

from backend.engines.repository.engine import (
    ROOT, get_project, register, sensitive, now
)

DATABASE = ROOT / "storage/projects/knowledge.db"

EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx",
    ".go", ".rs", ".java", ".cs", ".sh",
    ".yaml", ".yml", ".toml", ".json", ".md",
    ".html", ".css"
}

MAX_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_CHUNKS = 30000

SECRET_PATTERNS = [
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    ),
    re.compile(
        r"\bgh[pousr]_[A-Za-z0-9_]{20,}"
    ),
    re.compile(
        r"\bgithub_pat_[A-Za-z0-9_]{20,}"
    ),
    re.compile(
        r"\b(?:AKIA|ASIA)[A-Z0-9]{16}"
    ),
    re.compile(
        r"(?i)\b(?:password|api_key|secret_key|"
        r"access_token|client_secret)\s*[:=]\s*"
        r"['\"][^'\"]{8,}['\"]"
    )
]


def connect():

    DATABASE.parent.mkdir(
        parents=True, exist_ok=True
    )

    db = sqlite3.connect(DATABASE, timeout=30)

    db.row_factory = sqlite3.Row

    db.executescript("""
        CREATE TABLE IF NOT EXISTS snapshots (
            project_id TEXT PRIMARY KEY,
            indexed_at TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            files INTEGER NOT NULL,
            chunks INTEGER NOT NULL,
            skipped INTEGER NOT NULL,
            head TEXT,
            dirty INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS source_files (
            project_id TEXT NOT NULL,
            path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            language TEXT,
            lines INTEGER NOT NULL,
            PRIMARY KEY (project_id, path)
        );

        CREATE TABLE IF NOT EXISTS symbols (
            project_id TEXT NOT NULL,
            path TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS imports (
            project_id TEXT NOT NULL,
            path TEXT NOT NULL,
            module TEXT NOT NULL,
            line INTEGER NOT NULL
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks
        USING fts5(
            project_id UNINDEXED,
            path,
            symbol,
            start_line UNINDEXED,
            end_line UNINDEXED,
            content
        );
    """)

    return db


def safe_read(root, name):

    relative = Path(name)

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or sensitive(relative)
    ):
        raise ValueError("Restricted path")

    if any(
        (root / Path(*relative.parts[:i])).is_symlink()
        for i in range(1, len(relative.parts) + 1)
    ):
        raise ValueError("Symbolic link denied")

    path = root / relative

    if not path.resolve().is_relative_to(root):
        raise ValueError("Path outside project")

    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    )

    with os.fdopen(fd, "rb") as handle:

        metadata = os.fstat(handle.fileno())

        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_size > MAX_BYTES
        ):
            raise ValueError("Unsupported source file")

        raw = handle.read(MAX_BYTES + 1)

    if len(raw) > MAX_BYTES or b"\0" in raw:
        raise ValueError("Unsupported source content")

    text = raw.decode("utf-8")

    if any(
        pattern.search(text)
        for pattern in SECRET_PATTERNS
    ):
        raise ValueError("Potential sensitive content")

    return raw, text


def python_structure(text):

    symbols = []
    imports = []

    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return symbols, imports

    for node in ast.walk(tree):

        if isinstance(
            node,
            (ast.FunctionDef,
             ast.AsyncFunctionDef,
             ast.ClassDef)
        ):

            kind = (
                "class"
                if isinstance(node, ast.ClassDef)
                else "function"
            )

            symbols.append({
                "name": node.name,
                "kind": kind,
                "start": node.lineno,
                "end": node.end_lineno or node.lineno
            })

        elif isinstance(node, ast.Import):

            for item in node.names:
                imports.append({
                    "module": item.name,
                    "line": node.lineno
                })

        elif isinstance(node, ast.ImportFrom):

            imports.append({
                "module": (
                    "." * node.level
                    + (node.module or "")
                ),
                "line": node.lineno
            })

    return symbols, imports


def make_chunks(text, symbols):

    lines = text.splitlines()

    for offset in range(0, len(lines), 30):

        start = offset + 1
        end = min(offset + 40, len(lines))

        matching = [
            item["name"]
            for item in symbols
            if item["start"] <= end
            and item["end"] >= start
        ]

        yield (
            " ".join(matching),
            start,
            end,
            "\n".join(lines[start - 1:end])
        )


def index(project_id):

    project = get_project(project_id)

    # Refresh stale repository metadata.
    project = register(project["path"])

    root = Path(project["path"]).resolve()

    digest = hashlib.sha256()

    file_count = chunk_count = skipped = 0
    symbol_count = import_count = 0
    total_bytes = 0

    with closing(connect()) as db:

        with db:

            for table in (
                "source_files", "symbols",
                "imports", "chunks", "snapshots"
            ):
                db.execute(
                    f"DELETE FROM {table} WHERE project_id=?",
                    (project_id,)
                )

            for item in project["files"]:

                name = item["path"]
                relative = Path(name)

                if (
                    relative.suffix.lower()
                    not in EXTENSIONS
                    and not relative.name.lower()
                    .endswith("dockerfile")
                ):
                    skipped += 1
                    continue

                if relative.name in {
                    "package-lock.json",
                    "composer.lock"
                }:
                    skipped += 1
                    continue

                try:
                    raw, text = safe_read(root, name)

                except (OSError, ValueError):
                    skipped += 1
                    continue

                chunks = []

                symbols, imports = (
                    python_structure(text)
                    if relative.suffix == ".py"
                    else ([], [])
                )

                chunks = list(
                    make_chunks(text, symbols)
                )

                if (
                    total_bytes + len(raw)
                    > MAX_TOTAL_BYTES
                    or chunk_count + len(chunks)
                    > MAX_CHUNKS
                ):
                    skipped += 1
                    continue

                fingerprint = hashlib.sha256(
                    raw
                ).hexdigest()

                digest.update(
                    name.encode() + b"\0"
                    + fingerprint.encode() + b"\n"
                )

                db.execute("""
                    INSERT INTO source_files
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    project_id, name, fingerprint,
                    item["language"],
                    len(text.splitlines())
                ))

                for symbol in symbols:

                    db.execute("""
                        INSERT INTO symbols
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        project_id, name,
                        symbol["name"],
                        symbol["kind"],
                        symbol["start"],
                        symbol["end"]
                    ))

                for dependency in imports:

                    db.execute("""
                        INSERT INTO imports
                        VALUES (?, ?, ?, ?)
                    """, (
                        project_id, name,
                        dependency["module"],
                        dependency["line"]
                    ))

                for symbol, start, end, content in chunks:

                    db.execute("""
                        INSERT INTO chunks
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        project_id, name,
                        symbol, start, end, content
                    ))

                total_bytes += len(raw)
                file_count += 1
                chunk_count += len(chunks)
                symbol_count += len(symbols)
                import_count += len(imports)

            db.execute("""
                INSERT INTO snapshots
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                project_id, now(),
                digest.hexdigest(),
                file_count, chunk_count, skipped,
                project["git"]["head"],
                int(project["git"]["dirty"])
            ))

    return {
        "project_id": project_id,
        "project": project["name"],
        "indexed_files": file_count,
        "indexed_bytes": total_bytes,
        "chunks": chunk_count,
        "python_symbols": symbol_count,
        "python_imports": import_count,
        "skipped_files": skipped,
        "source_fingerprint": digest.hexdigest()
    }


def search(project_id, query, limit=8):

    get_project(project_id)

    terms = re.findall(
        r"[A-Za-z0-9_]+", query.lower()
    )

    stop = {
        "what", "where", "how", "does", "the",
        "is", "a", "an", "in", "of", "and",
        "this", "which", "can", "you", "to"
    }

    terms = list(dict.fromkeys(
        t for t in terms
        if t not in stop and len(t) >= 2
    ))[:16]

    if not terms:
        return []

    expression = " OR ".join(
        '"' + term + '"' for term in terms
    )

    with closing(connect()) as db:

        rows = db.execute("""
            SELECT path, symbol, start_line,
                   end_line, content,
                   bm25(chunks) AS rank
            FROM chunks
            WHERE chunks MATCH ?
              AND project_id = ?
            ORDER BY rank
            LIMIT ?
        """, (
            expression,
            project_id,
            max(1, min(int(limit), 30))
        )).fetchall()

        return [dict(row) for row in rows]


def statistics(project_id):

    with closing(connect()) as db:

        snapshot = db.execute("""
            SELECT * FROM snapshots
            WHERE project_id=?
        """, (project_id,)).fetchone()

        if not snapshot:
            raise ValueError("Project not indexed")

        result = dict(snapshot)

        for table in ("symbols", "imports"):

            result[table] = db.execute(
                f"SELECT COUNT(*) FROM {table} "
                "WHERE project_id=?",
                (project_id,)
            ).fetchone()[0]

        return result
