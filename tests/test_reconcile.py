"""The bank balance check, with made-up accounts."""

import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from finance import reconcile as rec


def tx(day, amount, description="x", source="A", category="Other"):
    return (datetime.strptime(day, "%Y-%m-%d"), amount, description, category, source)


ROWS = [tx("2026-01-01", 1000.0, "pay"), tx("2026-01-10", -0.1), tx("2026-01-11", -0.2),
        tx("2026-02-05", -50.0, "shop"), tx("2026-03-05", -20.0, "fund", category="Investments"),
        tx("2026-03-31", 5.0, "late", source="B")]


def statuses(balances, rows=ROWS):
    return [c["status"] for c in rec.check_account(rows, "A", balances)]


class Comparing(unittest.TestCase):
    def test_balance_counts_the_whole_day_and_investments(self):
        self.assertEqual(rec.balance_on(ROWS, "A", date(2026, 1, 9)), 1000.0)
        self.assertEqual(rec.balance_on(ROWS, "A", date(2026, 1, 11)), 999.7)
        self.assertEqual(rec.balance_on(ROWS, "A", date(2026, 3, 31)), 929.7)
        self.assertEqual(rec.balance_on(ROWS, "B", date(2026, 3, 30)), 0.0)

    def test_match_is_exact_to_the_cent(self):
        self.assertEqual(statuses({"2026-01-31": 999.7}), ["match"])
        self.assertEqual(statuses({"2026-01-31": 999.69}), ["first"])

    def test_difference_is_dated_to_the_period_it_appeared_in(self):
        checks = rec.check_account(ROWS, "A", {"2026-01-31": 999.7, "2026-02-28": 939.7,
                                               "2026-03-31": 919.7})
        self.assertEqual([c["status"] for c in checks], ["match", "new", "same"])
        self.assertEqual((checks[1]["diff"], checks[1]["step"], checks[1]["since"]),
                         (-10.0, -10.0, date(2026, 1, 31)))

    def test_opening_balance_is_not_reported_as_new_every_time(self):
        self.assertEqual(statuses({"2026-01-31": 1099.7, "2026-02-28": 1049.7}),
                         ["first", "same"])

    def test_difference_that_goes_away_matches(self):
        self.assertEqual(statuses({"2026-01-31": 1099.7, "2026-02-28": 949.7}),
                         ["first", "match"])

    def test_check_after_the_data_ends_is_not_compared(self):
        checks = rec.check_account(ROWS, "A", {"2026-01-31": 999.7, "2026-06-30": 1.0})
        self.assertEqual([c["status"] for c in checks], ["match", "not_covered"])
        self.assertEqual(rec.latest(checks)["date"], date(2026, 1, 31))
        self.assertIsNone(rec.latest(checks[1:]))

    def test_zero_is_a_real_balance(self):
        rows = [tx("2026-01-01", 10.0), tx("2026-01-02", -10.0)]
        self.assertEqual(statuses({"2026-01-02": 0.0}, rows), ["match"])


class Explaining(unittest.TestCase):
    def why(self, rows, balances):
        return [(i["why"], i["description"])
                for i in rec.explain(rows, rec.check_account(rows, "A", balances)[-1])]

    def test_doubled_row(self):
        rows = ROWS + [tx("2026-02-05", -50.0, "shop")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 949.7}),
                         [("Saved more than once", "shop")])

    def test_missing_half_of_a_transfer(self):
        rows = ROWS + [tx("2026-02-10", -300.0, "to A", source="B")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 1249.7}),
                         [("Other half of a transfer missing here", "to A")])

    def test_transfer_with_both_halves_is_not_suggested(self):
        rows = ROWS + [tx("2026-02-10", -300.0, "to A", source="B"), tx("2026-02-12", 300.0, "in")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 1549.7}), [])

    def test_transfer_that_went_to_another_account_is_not_suggested(self):
        rows = ROWS + [tx("2026-02-10", -300.0, "to C", source="B"),
                       tx("2026-02-11", 300.0, "in", source="C")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 1249.7}), [])

    def test_dated_just_after_the_check(self):
        rows = ROWS + [tx("2026-03-02", -7.0, "card")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 942.7}),
                         [("Dated just after the check", "card")])

    def test_wrong_sign(self):
        rows = ROWS + [tx("2026-02-06", 30.0, "flipped")]
        self.assertEqual(self.why(rows, {"2026-01-31": 999.7, "2026-02-28": 919.7}),
                         [("Saved with the wrong sign", "flipped")])

    def test_only_looks_at_the_period_the_difference_appeared_in(self):
        rows = ROWS + [tx("2026-01-20", -50.0, "older")]
        self.assertEqual(self.why(rows, {"2026-01-31": 949.7, "2026-02-28": 949.7}),
                         [("Same amount: may not belong here", "shop")])

    def test_nothing_to_explain(self):
        self.assertEqual(self.why(ROWS, {"2026-01-31": 999.7}), [])
        self.assertEqual(self.why(ROWS, {"2026-06-30": 1.0}), [])


class Storing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "bank_balances.json"
        patcher = mock.patch.object(rec, "BALANCES_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_replace_and_delete(self):
        rec.save_balances(date(2026, 1, 31), {"A": 10.0, "B": 0})
        rec.save_balances(date(2026, 1, 31), {"A": 12.346})
        rec.save_balances(date(2026, 2, 28), {"A": 9})
        self.assertEqual(rec.load_balances(), {"A": {"2026-01-31": 12.35, "2026-02-28": 9.0},
                                               "B": {"2026-01-31": 0.0}})
        rec.delete_balance("B", "2026-01-31")
        self.assertEqual(list(rec.load_balances()), ["A"])
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["bank_balances.json"])

    def test_missing_damaged_and_odd_files(self):
        self.assertEqual(rec.load_balances(), {})
        self.file.write_text(json.dumps({"A": {"2026-01-31": "x", "soon": 1, "2026-02-01": 2},
                                         "B": 5}))
        self.assertEqual(rec.load_balances(), {"A": {"2026-02-01": 2.0}})
        self.file.write_text("{bad")
        self.assertEqual(rec.load_balances(), {})


if __name__ == "__main__":
    unittest.main()
