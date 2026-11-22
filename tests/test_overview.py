"""What the home screen says, with made-up transactions."""

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from finance import overview as ov, reconcile, valuation


def tx(day, amount, category="Groceries", description="x", source="A"):
    return (datetime.strptime(day, "%Y-%m-%d"), amount, description, category, source)


TODAY = date(2026, 6, 16)
MONTHS = [f"2025-{m:02d}" for m in range(7, 13)] + [f"2026-{m:02d}" for m in range(1, 6)]
ROWS = ([tx(f"{m}-{d:02d}", -10.0) for m in MONTHS for d in (5, 10, 20, 28)]
        + [tx("2026-06-05", -10.0), tx("2026-06-15", -25.0)])
CHECKED = {"A": {"2026-06-15": reconcile.balance_on(ROWS, "A", date(2026, 6, 15))}}


class MonthSoFar(unittest.TestCase):
    def test_compares_with_the_same_days_of_earlier_months(self):
        m = ov.month_so_far(ROWS, today=TODAY)
        self.assertEqual((m["month"], m["now"], m["months_compared"]), ("2026-06", 35.0, 6))
        self.assertAlmostEqual(m["usual"], 20.0)

    def test_refunds_income_and_investments(self):
        rows = ROWS + [tx("2026-06-06", 5.0), tx("2026-06-06", 900.0, "Income"),
                       tx("2026-06-06", -99.0, "Investments")]
        self.assertEqual(ov.month_so_far(rows, today=TODAY)["now"], 30.0)

    def test_excluded_months_are_not_part_of_usual(self):
        rows = ROWS + [tx("2026-05-02", -600.0)]
        self.assertAlmostEqual(ov.month_so_far(rows, today=TODAY)["usual"], 120.0)
        self.assertAlmostEqual(ov.month_so_far(rows, {"2026-05"}, TODAY)["usual"], 20.0)

    def test_last_day_of_a_short_month_compares_whole_months(self):
        rows = [tx("2026-01-31", -70.0), tx("2026-02-10", -1.0), tx("2026-02-28", -1.0)]
        self.assertEqual(ov.month_so_far(rows, today=date(2026, 2, 28))["usual"], 70.0)

    def test_first_month_has_nothing_to_compare_with(self):
        self.assertIsNone(ov.month_so_far([tx("2026-06-05", -1.0)], today=TODAY)["usual"])


class Attention(unittest.TestCase):
    def texts(self, rows=ROWS, today=TODAY, balances=CHECKED, **kwargs):
        return [p["text"] for p in ov.attention(rows, today=today, balances=balances, **kwargs)]

    def assertSays(self, start, texts):
        self.assertTrue(any(start in t for t in texts), f"{start!r} not in {texts}")

    def test_nothing_to_say(self):
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.texts([]), [])

    def test_old_data_comes_first(self):
        points = ov.attention(ROWS, today=TODAY + timedelta(days=40), balances={})
        self.assertIn("41 days ago", points[0]["text"])
        self.assertEqual(points[0]["level"], "warning")
        self.assertEqual(points[-1]["level"], "info")

    def test_quiet_account(self):
        self.assertSays("No transactions lately from B (since 01 Mar 2026)",
                        self.texts(ROWS + [tx("2026-03-01", -1.0, source="B")]))

    def test_bank_balance(self):
        self.assertSays("never been checked", self.texts(balances={}))
        self.assertSays("disagree: A by €5.00",
                        self.texts(balances={"A": {"2026-06-15": CHECKED["A"]["2026-06-15"] + 5}}))
        day = date(2026, 1, 31)
        self.assertSays("last check against your bank was on 31 Jan 2026", self.texts(
            balances={"A": {day.isoformat(): reconcile.balance_on(ROWS, "A", day)}}))

    def test_repeats(self):
        rows = ROWS + [tx("2026-06-15", -25.0)]
        balances = {"A": {"2026-06-15": CHECKED["A"]["2026-06-15"] - 25}}
        self.assertSays("1 transaction is saved more than once", self.texts(rows, balances=balances))
        key = ("2026-06-15", -25.0, "x", "A")
        self.assertEqual(self.texts(rows, balances=balances, dismissed={key}), [])

    def test_price_rise(self):
        days = [f"{m}-03" for m in MONTHS] + ["2026-06-03"]
        rows = ROWS + [tx(d, -20.0 if d < "2026-04" else -24.0, "Phone", "Some Phone") for d in days]
        self.assertSays("Some Phone went up from €20.00 to €24.00 on 03 Apr 2026", self.texts(
            rows, balances={"A": {"2026-06-15": reconcile.balance_on(rows, "A", date(2026, 6, 15))}}))

    def test_fund_valuations(self):
        rows = ROWS + [tx("2026-06-01", -100.0, "Investments", "F")]
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(valuation, "VALUES_FILE", Path(folder) / "v.json"):
            def said():
                return self.texts(rows, balances={"A": {"2026-06-15": reconcile.balance_on(
                    rows, "A", date(2026, 6, 15))}}, detect_fund=lambda d, s: (d, s))
            self.assertSays("no recorded value yet", said())
            valuation.save_snapshot("2026-06", {"F": 101.0})
            self.assertEqual(said(), [])
            valuation.delete_snapshot("2026-06")
            valuation.save_snapshot("2026-02", {"F": 101.0})
            self.assertSays("last valued in 2026-02", said())


if __name__ == "__main__":
    unittest.main()
