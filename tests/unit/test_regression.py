import copy
import json
import unittest

from pathlib import Path

from backend.engines.regression.engine import (
    compare,
    percentage_change
)


def fixture():

    return {
        "schema_version": 1,
        "environment": {
            "python_version": "3.12",
            "architecture": "x86_64"
        },
        "provenance": {
            "cpu_limit": 1,
            "memory_limit_mib": 512,
            "network": "none"
        },
        "results": [
            {
                "workload_size": 10000,
                "repetitions": 40,
                "warmups": 5,
                "latency": {
                    "p50_ms": 4.0,
                    "p95_ms": 5.0,
                    "coefficient_of_variation_pct": 5
                },
                "throughput_transactions_per_second":
                    2500000,
                "memory": {
                    "peak_bytes": 1000000
                },
                "correctness": {
                    "status": "verified",
                    "result_sha256": "test-fixture"
                }
            }
        ]
    }


class RegressionTests(unittest.TestCase):

    def setUp(self):

        self.baseline = fixture()
        self.candidate = copy.deepcopy(
            self.baseline
        )

        self.policy = json.loads(
            Path(
                "config/regression-policy.json"
            ).read_text()
        )

    def decision(self):

        return compare(
            self.baseline,
            self.candidate,
            self.policy
        )

    def test_identical_revision(self):

        result = self.decision()

        self.assertTrue(
            result["release_permitted"]
        )

        self.assertEqual(
            result["findings"], []
        )

    def test_latency_regression(self):

        self.candidate["results"][0][
            "latency"
        ]["p50_ms"] = 8

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_tail_latency_regression(self):

        self.candidate["results"][0][
            "latency"
        ]["p95_ms"] = 12

        self.assertEqual(
            self.decision()["status"],
            "regression-detected"
        )

    def test_memory_regression(self):

        self.candidate["results"][0][
            "memory"
        ]["peak_bytes"] = 2000000

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_throughput_regression(self):

        self.candidate["results"][0][
            "throughput_transactions_per_second"
        ] = 1000000

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_performance_improvement(self):

        self.candidate["results"][0][
            "latency"
        ]["p50_ms"] = 2

        self.assertTrue(
            self.decision()["release_permitted"]
        )

    def test_noise_blocks_release(self):

        self.candidate["results"][0][
            "latency"
        ]["coefficient_of_variation_pct"] = 40

        self.assertEqual(
            self.decision()["status"],
            "inconclusive"
        )

    def test_environment_mismatch(self):

        self.candidate["environment"][
            "python_version"
        ] = "3.14"

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_correctness_mismatch(self):

        self.candidate["results"][0][
            "correctness"
        ]["result_sha256"] = "different"

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_workload_mismatch(self):

        self.candidate["results"][0][
            "workload_size"
        ] = 20000

        self.assertEqual(
            self.decision()["status"],
            "inconclusive"
        )

    def test_constraint_mismatch(self):

        self.candidate["provenance"][
            "cpu_limit"
        ] = 2

        self.assertFalse(
            self.decision()["release_permitted"]
        )

    def test_invalid_measurement(self):

        with self.assertRaises(ValueError):
            percentage_change(0, 2)


if __name__ == "__main__":
    unittest.main()
