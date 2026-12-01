"""End-to-end acceptance test for CHRONOS."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_pipeline(source):

    storage = ROOT / "storage/pipelines"

    existing = set(storage.iterdir())

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/pipeline.py"),
            "--source", str(source)
        ],
        cwd=ROOT
    )

    created = set(storage.iterdir()) - existing

    assert len(created) == 1

    directory = created.pop()

    report = json.loads(
        (directory / "pipeline.json").read_text()
    )

    return result.returncode, directory, report


def main():

    print(
        "\n=== SCENARIO A / HEALTHY RELEASE ===",
        flush=True
    )

    code, directory, report = run_pipeline(ROOT)

    assert code == 0, report
    assert report["status"] == "passed"
    assert report["release_permitted"] is True

    artifact = (
        directory / "release/chronos-reference.tar.gz"
    )

    assert artifact.is_file()

    digest = hashlib.sha256(
        artifact.read_bytes()
    ).hexdigest()

    assert digest == report["artifact"]["sha256"]

    print("[PASS] Healthy release permitted")
    print("[PASS] Release artifact integrity verified")

    with tempfile.TemporaryDirectory() as temporary:

        candidate = Path(temporary)

        for name in (
            "applications",
            "backend",
            "scripts",
            "infrastructure",
            "tests",
            "config"
        ):

            shutil.copytree(
                ROOT / name,
                candidate / name,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc"
                )
            )

        shutil.copy2(
            ROOT / ".dockerignore",
            candidate / ".dockerignore"
        )

        engine = (
            candidate /
            "applications/reference/engine.py"
        )

        source = engine.read_text()

        needle = "    return {\n"

        assert source.count(needle) == 1

        engine.write_text(
            source.replace(
                needle,
                """    # Controlled regression test.
    for transaction in transactions:
        value = transaction["amount_cents"]
        for _ in range(35):
            value = (value * 17 + 23) % 1000003

    return {
""",
                1
            )
        )

        print(
            "\n=== SCENARIO B / DEFECTIVE RELEASE ===",
            flush=True
        )

        code, directory, report = run_pipeline(
            candidate
        )

        assert code == 2
        assert report["status"] == "blocked"

        assert report["release_permitted"] is False

        assert report["regression_status"] == (
            "regression-detected"
        ), report

        assert report["findings"]

        assert report["artifact"] is None

        assert not (
            directory / "release"
        ).exists()

        stages = {
            stage["name"]: stage["status"]
            for stage in report["stages"]
        }

        assert stages["functional-tests"] == "passed"
        assert stages["http-integration"] == "passed"

        assert stages[
            "performance-regression-gate"
        ] == "failed"

        assert "release-package" not in stages

        print("[PASS] Functional tests passed")
        print("[PASS] HTTP integration passed")
        print("[PASS] Actual regression detected")
        print("[PASS] Defective release blocked")
        print("[PASS] No release artifact generated")
        print("[PASS] Diagnostic evidence preserved")

        print("Findings:", len(report["findings"]))

    print("\n=== UNIFIED PIPELINE ACCEPTANCE PASSED ===")


if __name__ == "__main__":
    main()
