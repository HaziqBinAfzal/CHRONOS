"""Validate the actual running reference application."""

import json
import os
import time

from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from applications.reference.dataset import generate_transactions


BASE = os.environ["CHRONOS_TEST_URL"]


def get(path):
    with urlopen(BASE + path, timeout=5) as response:
        return response.status, json.loads(response.read())


def main():
    deadline = time.monotonic() + 30

    while True:
        try:
            status, health = get("/health")
            assert status == 200
            assert health["status"] == "ok"
            assert health["service"] == "chronos-reference"
            break
        except (URLError, OSError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)

    print("[PASS] Application health endpoint")

    status, root = get("/")

    assert status == 200
    assert root["application"] == "CHRONOS Reference"

    print("[PASS] Application root endpoint")

    status, data = get("/api/analytics")

    assert status == 200

    workload = generate_transactions(10000)

    assert data["transaction_count"] == len(workload)

    assert data["total_cents"] == sum(
        item["amount_cents"] for item in workload
    )

    assert len(data["categories"]) == 5

    expected = {}

    for item in workload:
        category = item["category"]

        if category not in expected:
            expected[category] = {
                "count": 0,
                "total_cents": 0
            }

        expected[category]["count"] += 1
        expected[category]["total_cents"] += item["amount_cents"]

    assert data["categories"] == expected

    print("[PASS] HTTP analytics accuracy")

    try:
        get("/invalid-endpoint")
        raise AssertionError("Expected HTTP 404")
    except HTTPError as error:
        assert error.code == 404

    print("[PASS] Invalid endpoint rejection")

    print("=== 4 HTTP INTEGRATION CHECKS PASSED ===")


if __name__ == "__main__":
    main()
