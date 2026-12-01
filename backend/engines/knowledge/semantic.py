"""Local semantic retrieval with snapshot-aware vector storage."""

import json
import math
import sqlite3

from contextlib import closing
from urllib.request import Request, urlopen

from backend.engines.knowledge.engine import (
    connect, statistics, search as lexical_search
)

from backend.engines.repository.engine import ROOT


MODEL = "nomic-embed-text:latest"
DATABASE = ROOT / "storage/projects/semantic.db"
BASE = "http://127.0.0.1:11434"


def embed(texts, query=False):

    prefix = (
        "search_query: "
        if query
        else "search_document: "
    )

    payload = {
        "model": MODEL,
        "input": [
            prefix + text for text in texts
        ],
        "truncate": False,
        "keep_alive": "5m"
    }

    request = Request(
        BASE + "/api/embed",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json"
        }
    )

    with urlopen(request, timeout=300) as response:
        result = json.loads(response.read())

    vectors = result["embeddings"]

    if len(vectors) != len(texts):
        raise ValueError("Embedding count mismatch")

    normalized = []

    for vector in vectors:

        if not vector or not all(
            math.isfinite(v) for v in vector
        ):
            raise ValueError("Invalid embedding")

        norm = math.sqrt(
            sum(v * v for v in vector)
        )

        if norm <= 0:
            raise ValueError("Empty embedding")

        normalized.append([
            v / norm for v in vector
        ])

    return normalized


def database():

    db = sqlite3.connect(
        DATABASE, timeout=30
    )

    db.row_factory = sqlite3.Row

    db.executescript("""
        CREATE TABLE IF NOT EXISTS vector_snapshots (
            project_id TEXT PRIMARY KEY,
            source_hash TEXT NOT NULL,
            model TEXT NOT NULL,
            dimensions INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vectors (
            project_id TEXT NOT NULL,
            path TEXT NOT NULL,
            symbol TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding TEXT NOT NULL,
            PRIMARY KEY (
                project_id, path, start_line
            )
        );
    """)

    return db


def build(project_id):

    snapshot = statistics(project_id)

    with closing(connect()) as source:

        rows = source.execute("""
            SELECT path, symbol, start_line,
                   end_line, content
            FROM chunks
            WHERE project_id=?
            ORDER BY path, start_line
        """, (project_id,)).fetchall()

    if not rows:
        raise ValueError("No source chunks")

    prepared = []
    dimensions = None

    batch_size = 16

    for offset in range(0, len(rows), batch_size):

        batch = rows[offset:offset + batch_size]

        texts = [
            row["path"] + "\n"
            + row["symbol"] + "\n"
            + row["content"][:1800]
            for row in batch
        ]

        vectors = embed(texts)

        for row, vector in zip(batch, vectors):

            if dimensions is None:
                dimensions = len(vector)

            if len(vector) != dimensions:
                raise ValueError(
                    "Embedding dimension mismatch"
                )

            prepared.append((
                project_id,
                row["path"],
                row["symbol"],
                row["start_line"],
                row["end_line"],
                row["content"],
                json.dumps(vector)
            ))

        print(
            "[EMBEDDING]",
            len(prepared), "/", len(rows),
            flush=True
        )

    if statistics(project_id)["source_hash"] != (
        snapshot["source_hash"]
    ):
        raise ValueError(
            "Source index changed during embedding"
        )

    with closing(database()) as db:

        with db:

            db.execute(
                "DELETE FROM vectors WHERE project_id=?",
                (project_id,)
            )

            db.executemany("""
                INSERT INTO vectors
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, prepared)

            db.execute("""
                INSERT OR REPLACE INTO vector_snapshots
                VALUES (?, ?, ?, ?)
            """, (
                project_id,
                snapshot["source_hash"],
                MODEL,
                dimensions
            ))

    return {
        "project_id": project_id,
        "model": MODEL,
        "vectors": len(prepared),
        "dimensions": dimensions,
        "source_hash": snapshot["source_hash"]
    }


def semantic_search(project_id, query, limit=20):

    snapshot = statistics(project_id)

    with closing(database()) as db:

        metadata = db.execute("""
            SELECT * FROM vector_snapshots
            WHERE project_id=?
        """, (project_id,)).fetchone()

        if not metadata:
            raise ValueError(
                "Semantic index not built"
            )

        if (
            metadata["source_hash"] != snapshot["source_hash"]
            or metadata["model"] != MODEL
        ):
            raise ValueError(
                "Semantic index stale; rebuild required"
            )

        query_vector = embed(
            [query], query=True
        )[0]

        if len(query_vector) != metadata["dimensions"]:
            raise ValueError("Model dimension changed")

        rows = db.execute("""
            SELECT * FROM vectors
            WHERE project_id=?
        """, (project_id,)).fetchall()

    results = []

    for row in rows:

        vector = json.loads(
            row["embedding"]
        )

        if len(vector) != len(query_vector):
            raise ValueError("Stored dimension mismatch")

        similarity = sum(
            a * b
            for a, b in zip(query_vector, vector)
        )

        results.append({
            "path": row["path"],
            "symbol": row["symbol"],
            "start_line": row["start_line"],
            "end_line": row["end_line"],
            "content": row["content"],
            "similarity": similarity
        })

    results.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    return results[:limit]


def hybrid_search(project_id, query, limit=8):

    semantic = semantic_search(
        project_id, query, limit=30
    )

    lexical = lexical_search(
        project_id, query, limit=30
    )

    combined = {}

    for results in (semantic, lexical):

        for rank, item in enumerate(results, 1):

            key = (
                item["path"],
                item["start_line"]
            )

            if key not in combined:

                combined[key] = {
                    **item,
                    "fusion_score": 0.0
                }

            combined[key]["fusion_score"] += (
                1 / (60 + rank)
            )

    question = query.lower()

    testing_question = any(
        term in question
        for term in (
            "test case", "unit test",
            "test suite", "test coverage",
            "how is it tested"
        )
    )

    for item in combined.values():

        path = item["path"].lower()

        if not testing_question:

            if path.startswith("tests/"):
                item["fusion_score"] *= 0.65

            elif path.startswith((
                "backend/", "applications/"
            )):
                item["fusion_score"] *= 1.25

    ranked = sorted(
        combined.values(),
        key=lambda item: item["fusion_score"],
        reverse=True
    )

    selected = []

    for item in ranked:

        duplicate = any(
            other["path"] == item["path"]
            and abs(
                other["start_line"]
                - item["start_line"]
            ) < 30
            for other in selected
        )

        if not duplicate:
            selected.append(item)

        if len(selected) >= limit:
            break

    return selected
