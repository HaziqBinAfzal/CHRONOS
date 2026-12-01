import unittest

from backend.engines.benchmark.engine import (
    benchmark,
    percentile,
    summarize,
    fingerprint
)


class BenchmarkTests(unittest.TestCase):

    def test_median(self):

        self.assertEqual(
            percentile([1, 2, 3, 4, 5], 50),
            3
        )

    def test_interpolation(self):

        self.assertEqual(
            percentile([10, 20], 50),
            15
        )

    def test_percentile_boundaries(self):

        self.assertEqual(
            percentile([3, 7, 9], 0), 3
        )

        self.assertEqual(
            percentile([3, 7, 9], 100), 9
        )

    def test_invalid_percentile(self):

        with self.assertRaises(ValueError):
            percentile([1, 2], 101)

    def test_empty_samples(self):

        with self.assertRaises(ValueError):
            percentile([], 50)

    def test_statistics(self):

        result = summarize([2, 4, 6, 8, 10])

        self.assertEqual(result["sample_count"], 5)
        self.assertEqual(result["mean_ms"], 6)
        self.assertEqual(result["p50_ms"], 6)

    def test_constant_samples(self):

        result = summarize([5, 5, 5])

        self.assertEqual(result["stddev_ms"], 0)

        self.assertEqual(
            result["coefficient_of_variation_pct"],
            0
        )

    def test_invalid_timing(self):

        for value in (0, -1, float("nan")):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):
                    summarize([value])

    def test_fingerprint_stability(self):

        self.assertEqual(
            fingerprint({"a": 1, "b": 2}),
            fingerprint({"b": 2, "a": 1})
        )

    def test_real_benchmark(self):

        result = benchmark(
            1000,
            repetitions=10,
            warmups=1
        )

        self.assertEqual(
            result["workload_size"], 1000
        )

        self.assertEqual(
            len(result["samples_ms"]), 10
        )

        self.assertGreater(
            result["latency"]["p50_ms"], 0
        )

        self.assertGreater(
            result["memory"]["peak_bytes"], 0
        )

        self.assertGreater(
            result["throughput_transactions_per_second"],
            0
        )

        self.assertEqual(
            result["correctness"]["status"],
            "verified"
        )

    def test_invalid_workload(self):

        with self.assertRaises(ValueError):
            benchmark(0)

    def test_invalid_repetitions(self):

        with self.assertRaises(ValueError):
            benchmark(1000, repetitions=2)

    def test_invalid_warmup_count(self):

        with self.assertRaises(ValueError):
            benchmark(1000, warmups=0)


if __name__ == "__main__":
    unittest.main()
