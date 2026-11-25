"""
One fund's value over time: a valuation that covers only that fund still counts
for it, while the whole-portfolio line keeps needing every holding.
Uses a temporary fund_values.json; yours is never touched.
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from finance import valuation


def tx(day, amount, desc):
    return (datetime.strptime(day, "%Y-%m-%d"), amount, desc, "Investments", "Bank")


def detect(desc, source=None):
    return desc, source


ROWS = [tx("2024-06-07", -1000.0, "Bonds"), tx("2025-03-10", -200.0, "Stocks")]
SNAPS = {"2024-12": {"Bonds": 1020.0},
         "2025-12": {"Bonds": 1040.0},                    # Stocks not valued this month
         "2026-01": {"Bonds": 1045.0, "Stocks": 230.0}}


class FundTimelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        f = Path(self.dir.name) / "fund_values.json"
        f.write_text(json.dumps(SNAPS))
        p = mock.patch.object(valuation, "VALUES_FILE", f)
        p.start()
        self.addCleanup(p.stop)

    def test_single_fund_valuations_count_for_that_fund(self):
        points = [(p["month"], p["contributed"], p["value"])
                  for p in valuation.value_timeline(ROWS, detect, "Bonds") if p["value"]]
        self.assertEqual(points, [("2024-12", 1000.0, 1020.0), ("2025-12", 1000.0, 1040.0),
                                  ("2026-01", 1000.0, 1045.0)])

    def test_whole_portfolio_still_needs_every_holding(self):
        points = [(p["month"], p["value"]) for p in valuation.value_timeline(ROWS, detect) if p["value"]]
        # 2024-12: only Bonds was held, so that month is complete; 2025-12 is not
        self.assertEqual(points, [("2024-12", 1020.0), ("2026-01", 1275.0)])

    def test_other_funds_contributions_are_left_out(self):
        last = valuation.value_timeline(ROWS, detect, "Stocks")[-1]
        self.assertEqual((last["contributed"], last["value"]), (200.0, 230.0))


if __name__ == "__main__":
    unittest.main()
