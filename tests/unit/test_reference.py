import unittest

from applications.reference.engine import analyze_transactions
from applications.reference.dataset import generate_transactions


class ReferenceTests(unittest.TestCase):

    def test_empty_dataset(self):

        result = analyze_transactions([])

        self.assertEqual(
            result["transaction_count"], 0
        )

        self.assertEqual(
            result["total_cents"], 0
        )

        self.assertEqual(
            result["categories"], {}
        )

    def test_single_transaction(self):

        result = analyze_transactions([
            {
                "id": "one",
                "category": "technology",
                "amount_cents": 2500
            }
        ])

        self.assertEqual(
            result["transaction_count"], 1
        )

        self.assertEqual(
            result["total_cents"], 2500
        )

    def test_category_aggregation(self):

        result = analyze_transactions([
            {
                "id": "one",
                "category": "technology",
                "amount_cents": 100
            },
            {
                "id": "two",
                "category": "technology",
                "amount_cents": 200
            }
        ])

        self.assertEqual(
            result["categories"]["technology"],
            {"count": 2, "total_cents": 300}
        )

    def test_multiple_categories(self):

        result = analyze_transactions([
            {
                "id": "one",
                "category": "technology",
                "amount_cents": 100
            },
            {
                "id": "two",
                "category": "operations",
                "amount_cents": 200
            }
        ])

        self.assertEqual(
            len(result["categories"]), 2
        )

        self.assertEqual(
            result["total_cents"], 300
        )

    def test_duplicate_id_rejected(self):

        item = {
            "id": "duplicate",
            "category": "technology",
            "amount_cents": 100
        }

        with self.assertRaises(ValueError):
            analyze_transactions([item, item])

    def test_negative_amount_rejected(self):

        with self.assertRaises(ValueError):

            analyze_transactions([
                {
                    "id": "one",
                    "category": "technology",
                    "amount_cents": -100
                }
            ])

    def test_invalid_amount_rejected(self):

        for amount in ("100", 100.5, True, None):

            with self.subTest(amount=amount):

                with self.assertRaises(ValueError):

                    analyze_transactions([
                        {
                            "id": "one",
                            "category": "technology",
                            "amount_cents": amount
                        }
                    ])

    def test_missing_category_rejected(self):

        with self.assertRaises(ValueError):

            analyze_transactions([
                {
                    "id": "one",
                    "amount_cents": 100
                }
            ])

    def test_missing_identifier_rejected(self):

        with self.assertRaises(ValueError):

            analyze_transactions([
                {
                    "category": "technology",
                    "amount_cents": 100
                }
            ])

    def test_invalid_dataset_rejected(self):

        for data in (None, {}, "invalid"):

            with self.assertRaises(ValueError):
                analyze_transactions(data)

    def test_invalid_record_rejected(self):

        with self.assertRaises(ValueError):
            analyze_transactions([None])

    def test_deterministic_dataset(self):

        self.assertEqual(
            generate_transactions(100),
            generate_transactions(100)
        )

    def test_large_workload(self):

        transactions = generate_transactions(10000)

        result = analyze_transactions(transactions)

        self.assertEqual(
            result["transaction_count"], 10000
        )

        self.assertEqual(
            result["total_cents"],
            sum(
                x["amount_cents"]
                for x in transactions
            )
        )

        self.assertEqual(
            len(result["categories"]), 5
        )

    def test_invalid_dataset_size(self):

        with self.assertRaises(ValueError):
            generate_transactions(-1)


if __name__ == "__main__":
    unittest.main()
