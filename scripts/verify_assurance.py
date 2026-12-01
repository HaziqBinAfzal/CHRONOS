"""Live release assurance acceptance scenarios."""

import json
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.engines.release.integrity import verify_release


def run_pipeline(source):

    storage = ROOT / "storage/pipelines"
    previous = set(storage.iterdir())

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/pipeline.py"),
            "--source", str(source)
        ],
        cwd=ROOT
    )

    created = set(storage.iterdir()) - previous

    assert len(created) == 1

    directory = created.pop()

    report = json.loads(
        (directory / "pipeline.json").read_text()
    )

    return result.returncode, directory, report


def main():

    print(
        "\n=== SCENARIO A / SECURE RELEASE ===",
        flush=True
    )

    code, directory, report = run_pipeline(ROOT)

    assert code == 0, report
    assert report["security_status"] == "passed"

    verified = verify_release(directory)

    assert verified["deployment_eligible"] is True

    print("[PASS] Security-approved release")
    print("[PASS] Artifact integrity verified")

    with tempfile.TemporaryDirectory() as temporary:

        candidate = Path(temporary) / "candidate"

        candidate.mkdir()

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

        token = "gh" + "p_" + "X" * 36

        fixture = (
            candidate / "applications/security_fixture.py"
        )

        fixture.write_text(
            "# Synthetic test credential only\n"
            "token = " + repr(token) + "\n"
        )

        print(
            "\n=== SCENARIO B / CREDENTIAL EXPOSURE ===",
            flush=True
        )

        code, blocked, report = run_pipeline(candidate)

        assert code == 2
        assert report["status"] == "blocked"
        assert report["security_status"] == "blocked"
        assert report["release_permitted"] is False
        assert report["artifact"] is None

        assert len(report["stages"]) == 1
        assert report["stages"][0]["name"] == (
            "security-inspection"
        )

        assert not (blocked / "release").exists()

        security = (
            blocked / "security.json"
        ).read_text()

        assert token not in security

        assert any(
            item["rule"] == "github-token"
            for item in report["security_findings"]
        )

        print("[PASS] Synthetic credential detected")
        print("[PASS] Pipeline stopped before build")
        print("[PASS] Sensitive value excluded from evidence")
        print("[PASS] No release generated")

        try:
            verify_release(blocked)
        except ValueError:
            print("[PASS] Blocked pipeline rejected")
        else:
            raise AssertionError(
                "Blocked pipeline was accepted"
            )

        print(
            "\n=== SCENARIO C / ARTIFACT TAMPERING ===",
            flush=True
        )

        copy = Path(temporary) / "tampered-release"

        shutil.copytree(directory, copy)

        artifact = (
            copy / "release/chronos-reference.tar.gz"
        )

        # Modify a byte without changing file size.
        with artifact.open("r+b") as handle:

            handle.seek(128)

            original = handle.read(1)

            assert original

            handle.seek(128)

            handle.write(
                bytes([original[0] ^ 1])
            )

        try:
            verify_release(copy)

        except ValueError as error:

            assert "checksum mismatch" in str(error)

            print("[PASS] Artifact tampering detected")
            print("[PASS] Deployment eligibility denied")

        else:

            raise AssertionError(
                "Modified artifact was accepted"
            )

    assert verify_release(directory)[
        "deployment_eligible"
    ] is True

    print("[PASS] Original artifact remains intact")

    print("\nApproved release:", directory.name)

    print("=== RELEASE ASSURANCE ACCEPTANCE PASSED ===")


if __name__ == "__main__":
    main()
