"""CHRONOS mandatory software validation pipeline."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.engines.regression.engine import compare
from backend.engines.security.scanner import inspect_source


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(
            lambda: handle.read(1024 * 1024), b""
        ):
            digest.update(chunk)

    return digest.hexdigest()


class Pipeline:

    def __init__(self, source, baseline):

        self.source = source.resolve()
        self.baseline = baseline.resolve()

        self.run_id = uuid4().hex[:16]

        self.directory = (
            ROOT / "storage/pipelines" / self.run_id
        )

        self.directory.mkdir(
            parents=True, exist_ok=False
        )

        self.image = (
            "chronos-pipeline:" + self.run_id
        )

        self.benchmark_image = (
            "chronos-benchmark:" + self.run_id
        )

        self.container = None

        self.report = {
            "schema_version": 1,
            "run_id": self.run_id,
            "started_at": utc_now(),
            "finished_at": None,
            "status": "running",
            "source": str(self.source),
            "release_permitted": False,
            "artifact": None,
            "stages": [],
            "findings": [],
            "blocking_reasons": []
        }

        self.persist()

    def persist(self):

        destination = self.directory / "pipeline.json"
        temporary = self.directory / "pipeline.json.tmp"

        temporary.write_text(
            json.dumps(self.report, indent=2) + "\n"
        )

        temporary.replace(destination)

    def command(self, command, cwd=None, env=None):

        return subprocess.run(
            command,
            cwd=cwd or ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=600
        ).stdout

    def stage(self, name, action):

        record = {
            "name": name,
            "status": "running",
            "started_at": utc_now()
        }

        self.report["stages"].append(record)
        self.persist()

        started = time.monotonic()

        print(f"\n=== {name.upper()} ===", flush=True)

        try:

            result = action()

            record["status"] = "passed"

            if result is not None:
                record["output"] = str(result)

            print("[PASS]", name, flush=True)

            return result

        except Exception as error:

            record["status"] = "failed"
            record["error"] = str(error)

            if isinstance(
                error, subprocess.CalledProcessError
            ):
                record["stdout"] = error.stdout
                record["stderr"] = error.stderr

            print("[FAIL]", name, str(error), flush=True)

            raise

        finally:

            record["duration_seconds"] = round(
                time.monotonic() - started, 4
            )

            record["finished_at"] = utc_now()
            self.persist()

    def security_inspection(self):

        result = inspect_source(self.source)

        (self.directory / "security.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )

        self.report["security_status"] = result["status"]
        self.report["security_findings"] = result["findings"]

        self.persist()

        if not result["release_permitted"]:
            raise RuntimeError(
                "Security gate blocked: "
                + str(len(result["findings"]))
                + " finding(s)"
            )

        return {
            "inspected_files": result["inspected_files"],
            "findings": len(result["findings"])
        }

    def source_validation(self):

        required = [
            "applications/reference/engine.py",
            "applications/reference/dataset.py",
            "applications/reference/server.py",
            "infrastructure/docker/reference.Dockerfile",
            "infrastructure/docker/benchmark.Dockerfile"
        ]

        for filename in required:

            if not (self.source / filename).is_file():
                raise RuntimeError(
                    "Missing source: " + filename
                )

        return self.command(
            [
                sys.executable, "-m", "compileall",
                "-q", "applications", "tests"
            ],
            cwd=self.source
        )

    def build(self):

        output = self.command(
            [
                "docker", "build",
                "-f",
                "infrastructure/docker/reference.Dockerfile",
                "-t", self.image, "."
            ],
            cwd=self.source
        )

        return output

    def functional_tests(self):

        # Mount platform validation code separately.
        # This also supports benchmark and regression tests.
        return self.command([
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "256m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            "--mount",
            f"type=bind,src={ROOT / 'backend'},"
            "dst=/app/backend,readonly",
            "--mount",
            f"type=bind,src={ROOT / 'config'},"
            "dst=/app/config,readonly",
            "--env", "PYTHONPATH=/app",
            self.image,
            "python", "-m", "unittest",
            "discover", "-s", "tests/unit", "-v"
        ])

    def http_validation(self):

        self.container = self.command([
            "docker", "run", "-d",
            "--memory", "256m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            "-p", "127.0.0.1::8080",
            self.image
        ]).strip()

        address = self.command([
            "docker", "port",
            self.container, "8080/tcp"
        ]).splitlines()[0]

        env = os.environ.copy()

        env["CHRONOS_TEST_URL"] = "http://" + address
        env["PYTHONPATH"] = str(ROOT)

        try:

            return self.command(
                [
                    sys.executable,
                    str(ROOT / "scripts/verify_http.py")
                ],
                env=env
            )

        finally:
            self.cleanup_container()

    def cleanup_container(self):

        if self.container:

            subprocess.run(
                ["docker", "rm", "-f", self.container],
                capture_output=True
            )

            self.container = None

    def benchmark(self):

        self.command(
            [
                "docker", "build",
                "-f",
                "infrastructure/docker/benchmark.Dockerfile",
                "-t", self.benchmark_image, "."
            ],
            cwd=self.source
        )

        output = self.command([
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "512m",
            "--memory-swap", "512m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            self.benchmark_image,
            "--sizes", "1000", "10000", "100000",
            "--repetitions", "40",
            "--warmups", "5"
        ])

        report = json.loads(output)

        report["provenance"] = {
            "image_id": self.command([
                "docker", "image", "inspect",
                self.benchmark_image,
                "--format", "{{.Id}}"
            ]).strip(),
            "cpu_limit": 1,
            "memory_limit_mib": 512,
            "network": "none"
        }

        path = self.directory / "benchmark.json"

        path.write_text(
            json.dumps(report, indent=2) + "\n"
        )

        return report

    def regression_gate(self):

        baseline = json.loads(
            self.baseline.read_text()
        )

        policy = json.loads(
            (ROOT / "config/regression-policy.json")
            .read_text()
        )

        decision = None

        for attempt in range(1, 4):

            candidate = self.benchmark()

            shutil.copy2(
                self.directory / "benchmark.json",
                self.directory /
                f"benchmark-attempt-{attempt}.json"
            )

            decision = compare(
                baseline, candidate, policy
            )

            decision["attempt"] = attempt

            path = self.directory / (
                f"regression-attempt-{attempt}.json"
            )

            path.write_text(
                json.dumps(decision, indent=2) + "\n"
            )

            if decision["status"] != "inconclusive":
                break

        (self.directory / "regression.json").write_text(
            json.dumps(decision, indent=2) + "\n"
        )

        self.report["findings"] = decision["findings"]

        self.report["blocking_reasons"] = (
            decision["blocking_reasons"]
        )

        self.report["regression_status"] = (
            decision["status"]
        )

        self.persist()

        if not decision["release_permitted"]:

            raise RuntimeError(
                "Regression gate: " + decision["status"]
            )

        return decision["status"]

    def package(self):

        directory = self.directory / "release"
        directory.mkdir()

        artifact = directory / "chronos-reference.tar.gz"
        temporary = directory / "artifact.tmp"

        try:

            with temporary.open("wb") as handle:

                save = subprocess.Popen(
                    ["docker", "save", self.image],
                    stdout=subprocess.PIPE
                )

                try:

                    compress = subprocess.run(
                        ["gzip", "-n"],
                        stdin=save.stdout,
                        stdout=handle,
                        check=True,
                        timeout=300
                    )

                finally:

                    save.stdout.close()

                    if save.poll() is None:
                        try:
                            save.wait(timeout=30)
                        except subprocess.TimeoutExpired:
                            save.kill()
                            save.wait()

                if save.returncode != 0:
                    raise RuntimeError(
                        "Docker image export failed"
                    )

            subprocess.run(
                ["gzip", "-t", str(temporary)],
                check=True
            )

            temporary.replace(artifact)

            digest = sha256(artifact)

            (directory / "SHA256SUMS").write_text(
                f"{digest}  {artifact.name}\n"
            )

            self.report["artifact"] = {
                "filename": artifact.name,
                "size_bytes": artifact.stat().st_size,
                "sha256": digest,
                "image": self.image,
                "image_id": self.command([
                    "docker", "image", "inspect",
                    self.image,
                    "--format", "{{.Id}}"
                ]).strip()
            }

            return str(artifact)

        except Exception:

            shutil.rmtree(directory, ignore_errors=True)
            raise

    def run(self):

        try:

            self.stage(
                "security-inspection",
                self.security_inspection
            )

            self.stage(
                "source-validation",
                self.source_validation
            )

            self.stage(
                "container-build", self.build
            )

            self.stage(
                "functional-tests",
                self.functional_tests
            )

            self.stage(
                "http-integration",
                self.http_validation
            )

            self.stage(
                "performance-regression-gate",
                self.regression_gate
            )

            self.stage(
                "release-package",
                self.package
            )

            self.report["status"] = "passed"
            self.report["release_permitted"] = True

            return 0

        except Exception as error:

            self.report["status"] = "blocked"

            self.report["release_permitted"] = False

            self.report["blocking_reasons"].append(
                str(error)
            )

            return 2

        finally:

            self.cleanup_container()

            self.report["finished_at"] = utc_now()

            self.persist()

            print("\n=== PIPELINE DECISION ===")
            print("Run:", self.run_id)
            print("Status:", self.report["status"])
            print(
                "Release permitted:",
                self.report["release_permitted"]
            )
            print("Evidence:", self.directory)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source", type=Path, default=ROOT
    )

    parser.add_argument(
        "--baseline",
        type=Path,
        default=ROOT /
        "storage/baselines/reference-good.json"
    )

    args = parser.parse_args()

    return Pipeline(
        args.source, args.baseline
    ).run()


if __name__ == "__main__":
    raise SystemExit(main())
