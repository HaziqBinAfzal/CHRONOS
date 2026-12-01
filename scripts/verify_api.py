"""Live API acceptance tests."""

import json
import subprocess
import sys
import time

from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]

BASE = "http://127.0.0.1:8790"


def request(path, token=None, data=None):

    headers = {}

    if token:
        headers["Authorization"] = (
            "Bearer " + token
        )

    if data is not None:

        headers["Content-Type"] = "application/json"

        data = json.dumps(data).encode()

    req = Request(
        BASE + path,
        headers=headers,
        data=data
    )

    with urlopen(req, timeout=10) as response:

        return (
            response.status,
            json.loads(response.read())
        )


def reject(path, status, token=None, data=None):

    try:
        request(path, token, data)

    except HTTPError as error:
        assert error.code == status

    else:
        raise AssertionError(
            "Unexpected authorization or request success"
        )


def main():

    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "backend.api.server"
        ],
        cwd=ROOT
    )

    try:

        deadline = time.monotonic() + 15

        while True:

            assert process.poll() is None

            try:

                code, result = request(
                    "/api/health?test=1"
                )

                assert code == 200
                assert result["status"] == "ok"

                break

            except (URLError, OSError):

                if time.monotonic() >= deadline:
                    raise

                time.sleep(0.5)

        token = (
            ROOT / "storage/.api-token"
        ).read_text().strip()

        print("[PASS] API health")

        reject("/api/overview", 401)

        print("[PASS] Unauthenticated access blocked")

        endpoints = (
            "/api/overview",
            "/api/pipelines",
            "/api/benchmarks",
            "/api/regressions",
            "/api/investigations",
            "/api/security",
            "/api/deployments",
            "/api/deployment/status",
            "/api/jobs"
        )

        for endpoint in endpoints:

            code, result = request(
                endpoint, token
            )

            assert code == 200

            print("[PASS]", endpoint)

        _, overview = request(
            "/api/overview", token
        )

        assert overview["pipelines"]["passed"] >= 1
        assert overview["pipelines"]["blocked"] >= 1
        assert overview["investigations"] >= 1

        release = "bcbfa47e400643e7"

        _, detail = request(
            "/api/pipelines/" + release,
            token
        )

        assert detail["pipeline"]["status"] == "passed"
        assert detail["security"]["status"] == "passed"

        print("[PASS] Detailed release evidence")

        reject(
            "/api/jobs", 401,
            data={"action": "validate"}
        )

        reject(
            "/api/jobs", 400, token,
            {"action": "unsupported-command"}
        )

        reject(
            "/api/jobs", 400, token,
            {
                "action": "deploy",
                "run_id": "../../invalid"
            }
        )

        print("[PASS] Unsafe requests rejected")

        code, job = request(
            "/api/jobs",
            token,
            {
                "action": "verify-release",
                "run_id": release
            }
        )

        assert code == 202

        deadline = time.monotonic() + 60

        while True:

            _, result = request(
                "/api/jobs/" + job["id"],
                token
            )

            if result["status"] == "completed":
                break

            assert result["status"] in (
                "queued", "running"
            ), result

            if time.monotonic() > deadline:
                raise TimeoutError(
                    "Job did not complete"
                )

            time.sleep(0.5)

        assert result["exit_code"] == 0

        assert (
            "[PASS] Release integrity verified"
            in result["log"]
        )

        print("[PASS] Real execution job completed")
        print("[PASS] Persistent job evidence verified")
        print("[PASS] Execution logs retrieved")

        print(
            "\n=== CENTRAL API ACCEPTANCE PASSED ==="
        )

    finally:

        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    main()
