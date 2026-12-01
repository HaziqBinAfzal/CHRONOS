"""Deterministic benchmark workloads."""

from itertools import cycle


def generate_transactions(size=10000):

    if type(size) is not int or size < 0:
        raise ValueError("Invalid dataset size")

    categories = (
        "technology",
        "infrastructure",
        "operations",
        "research",
        "services"
    )

    records = []
    amount = 0

    for i, category in zip(range(size), cycle(categories)):

        records.append({
            "id": "transaction-" + str(i),
            "category": category,
            "amount_cents": amount + 1
        })

        amount += 7919

        if amount >= 100000:
            amount -= 100000

    return records
