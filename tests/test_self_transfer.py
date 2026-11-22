"""Pairing the two halves of a transfer, with made-up accounts."""

import unittest
from datetime import datetime

from finance.self_transfer import find_transfers


def saved(day, amount, source="B", category="Other", description="x"):
    return (datetime.strptime(day, "%Y-%m-%d"), amount, description, category, source)


def row(day, amount, category=None):
    return {"date": day, "amount": amount, "description": "x", "category": category}


class FindTransfers(unittest.TestCase):
    def found(self, rows, stored, source="A"):
        return sorted(find_transfers(rows, source, stored))

    def test_opposite_amount_in_another_account(self):
        self.assertEqual(self.found([row("2026-01-02", -50)], [saved("2026-01-05", 50)]), [0])
        self.assertEqual(self.found([row("2026-01-02", 50)], [saved("2026-01-01", -50)]), [0])

    def test_things_that_are_not_transfers(self):
        for other in (saved("2026-01-02", 50, "A"), saved("2026-01-02", -50),
                      saved("2026-01-02", 50.01), saved("2026-01-08", 50)):
            self.assertEqual(self.found([row("2026-01-02", -50)], [other]), [], other)
        self.assertEqual(self.found([row("2026-01-02", 0)], [saved("2026-01-02", 0)]), [])

    def test_recognised_spending_is_never_a_transfer(self):
        self.assertEqual(self.found([row("2026-01-02", -50, "Groceries")],
                                    [saved("2026-01-02", 50)]), [])
        self.assertEqual(self.found([row("2026-01-02", -50)],
                                    [saved("2026-01-02", 50, category="Interest")]), [])

    def test_each_saved_row_is_used_once_nearest_date_first(self):
        rows = [row("2026-01-06", -50), row("2026-01-03", -50)]
        self.assertEqual(self.found(rows, [saved("2026-01-02", 50)]), [1])

    def test_saved_row_that_already_has_its_other_half_is_left_alone(self):
        stored = [saved("2026-01-02", 50, "B"), saved("2026-01-02", -50, "C")]
        self.assertEqual(self.found([row("2026-01-02", -50)], stored), [])

    def test_returns_the_matching_transaction(self):
        stored = [saved("2026-01-02", 50, description="other half")]
        match = find_transfers([row("2026-01-02", -50)], "A", stored)[0]
        self.assertEqual((match[2], match[4]), ("other half", "B"))


if __name__ == "__main__":
    unittest.main()
