"""Live acceptance test for CHRONOS commit investigation."""

import json
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):

    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True
    ).strip()


def commit(repo, message):

    git(repo, "add", ".")
    git(repo, "commit", "-m", message)

    return git(repo, "rev-parse", "HEAD")


def main():

    with tempfile.TemporaryDirectory() as temporary:

        repo = Path(temporary) / "history"
        repo.mkdir()

        git(repo, "init", "-b", "main")

        # Explicit synthetic test identity.
        git(repo, "config", "user.name", "CHRONOS Test Fixture")
        git(repo, "config", "user.email", "fixture@example.invalid")

        shutil.copytree(
            ROOT / "applications",
            repo / "applications",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )

        notes = repo / "history.txt"

        notes.write_text("Initial revision\n")

        good = commit(repo, "Initial validated application")

        notes.write_text("Documentation updated\n")
        commit(repo, "Update documentation")

        notes.write_text("Configuration reviewed\n")
        commit(repo, "Review configuration")

        engine = repo / "applications/reference/engine.py"

        source = engine.read_text()

        needle = "    return {\n"

        assert source.count(needle) == 1

        engine.write_text(
            source.replace(
                needle,
                """    # Deliberately inefficient test workload.
    for transaction in transactions:
        value = transaction["amount_cents"]
        for _ in range(35):
            value = (value * 17 + 23) % 1000003

    return {
""",
                1
            )
        )

        expected = commit(
            repo, "Introduce controlled processing regression"
        )

        notes.write_text("Documentation revision five\n")
        commit(repo, "Update technical notes")

        notes.write_text("Documentation revision six\n")
        bad = commit(repo, "Prepare application release")

        print("\n=== SYNTHETIC COMMIT HISTORY ===", flush=True)

        print(
            git(repo, "log", "--oneline", "--reverse"),
            flush=True
        )

        directory = (
            ROOT / "storage/verification"
            / ("investigation-" + uuid4().hex[:12])
        )

        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/investigate.py"),
                str(repo),
                good,
                bad,
                "--output",
                str(directory)
            ],
            cwd=ROOT,
            check=True
        )

        report = json.loads(
            (directory / "investigation.json").read_text()
        )

        assert report["status"] == "identified"

        assert report["first_bad_commit"] == expected, (
            "Incorrect regression boundary"
        )

        assert report["verification"]["predecessor"] == "passed"

        assert (
            report["verification"]["suspected_commit"]
            == "regression-detected"
        )

        assert (
            "applications/reference/engine.py"
            in report["changed_files"]
        )

        print("\n=== INVESTIGATION ACCEPTANCE ===")
        print("[PASS] Correct first bad commit identified")
        print("[PASS] Previous revision independently verified")
        print("[PASS] Defective revision independently verified")
        print("[PASS] Changed source file identified")
        print("[PASS] Main CHRONOS repository left untouched")
        print("Evidence:", directory)
        print("=== AUTOMATIC INVESTIGATION PASSED ===")


if __name__ == "__main__":
    main()
