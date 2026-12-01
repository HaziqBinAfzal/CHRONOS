"""CHRONOS live deployment acceptance."""

import json
import subprocess
import sys
import time

from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))

from backend.engines.deployment.engine import (
    deploy,
    rollback,
    state,
    health
)


def request(path):

    with urlopen(
        "http://127.0.0.1:8780" + path,
        timeout=5
    ) as response:

        assert response.status == 200

        return json.loads(response.read())


def main():

    release = "bcbfa47e400643e7"

    blocked_release = "98f4e65c451544df"

    print(
        "\n=== SCENARIO A / APPROVED DEPLOYMENT ===",
        flush=True
    )

    result = deploy(release)

    assert result["status"] == "deployed", result

    first = state()["active"]

    assert first["run_id"] == release
    assert health(first["port"])

    print("[PASS] Approved artifact deployed")
    print("[PASS] Real application health verified")
    print("Active slot:", first["slot"])

    print(
        "\n=== SCENARIO B / BLUE-GREEN SWITCH ===",
        flush=True
    )

    result = deploy(release)

    assert result["status"] == "deployed", result

    second = state()["active"]

    assert second["slot"] != first["slot"]

    assert state()["previous"]["container_id"] == (
        first["container_id"]
    )

    assert health(first["port"])
    assert health(second["port"])

    print("[PASS] Both release slots operational")
    print("[PASS] Active slot switched")

    print(
        "\n=== SCENARIO C / EXPLICIT ROLLBACK ===",
        flush=True
    )

    result = rollback()

    assert result["status"] == "rolled-back"

    assert state()["active"]["container_id"] == (
        first["container_id"]
    )

    print("[PASS] Previous release restored")

    print(
        "\n=== SCENARIO D / FAILED CANDIDATE ===",
        flush=True
    )

    result = deploy(
        release, fail_health=True
    )

    assert result["status"] == "blocked", result

    assert result["previous_service_healthy"] is True

    assert state()["active"]["container_id"] == (
        first["container_id"]
    )

    print("[PASS] Unhealthy candidate rejected")
    print("[PASS] Existing live release preserved")

    print(
        "\n=== SCENARIO E / UNAPPROVED RELEASE ===",
        flush=True
    )

    result = deploy(blocked_release)

    assert result["status"] == "blocked"

    assert state()["active"]["container_id"] == (
        first["container_id"]
    )

    print("[PASS] Security-blocked release rejected")

    print(
        "\n=== SCENARIO F / LIVE TRAFFIC GATEWAY ===",
        flush=True
    )

    gateway = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "backend.engines.deployment.gateway"
        ],
        cwd=ROOT
    )

    try:

        time.sleep(1)

        assert gateway.poll() is None, (
            "Gateway failed to start"
        )

        result = request("/health")

        assert result["status"] == "ok"

        result = request("/api/analytics")

        assert result["transaction_count"] == 10000

        result = request(
            "/__chronos/deployment"
        )

        assert result["active"]["run_id"] == release

        print("[PASS] Gateway health verified")
        print("[PASS] Real analytics endpoint accessible")
        print("[PASS] Active release identity verified")

    finally:

        gateway.terminate()
        gateway.wait(timeout=10)

    print("\n=== DEPLOYMENT ACCEPTANCE PASSED ===")

    print(
        json.dumps(state(), indent=2)
    )


if __name__ == "__main__":
    main()
