"""CHRONOS reference transaction analytics engine."""

from collections import defaultdict


def analyze_transactions(transactions):
    """Validate and aggregate financial transactions."""

    if not isinstance(transactions, list):
        raise ValueError("Transactions must be a list")

    totals = defaultdict(int)
    counts = defaultdict(int)
    seen = set()
    total = 0

    for item in transactions:

        if not isinstance(item, dict):
            raise ValueError("Invalid transaction")

        identifier = item.get("id")
        category = item.get("category")
        amount = item.get("amount_cents")

        if not isinstance(identifier, str) or not identifier:
            raise ValueError("Invalid transaction ID")

        if identifier in seen:
            raise ValueError("Duplicate transaction ID")

        if not isinstance(category, str) or not category.strip():
            raise ValueError("Invalid category")

        if (
            type(amount) is not int
            or amount < 0
        ):
            raise ValueError("Invalid amount")

        seen.add(identifier)

        totals[category] += amount
        counts[category] += 1
        total += amount

    return {
        "transaction_count": len(transactions),
        "total_cents": total,
        "categories": {
            category: {
                "count": counts[category],
                "total_cents": totals[category]
            }
            for category in sorted(totals)
        }
    }
