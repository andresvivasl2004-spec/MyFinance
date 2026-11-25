"""
Funds that change name: matching by ISIN, suggesting the fund for a new label
and remembering it. Uses a temporary private_data.json; yours is never touched.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from finance import private_data, processor

FUNDS = {
    "Alpha S&P 500": {"keywords": ["AMUNDI INDEX S&P 500 ESG"], "account": "Broker", "asset_class": "Equity",
                      "isins": ["LU0000000001"]},
    "Alpha World": {"keywords": ["AMUNDI INDEX MSCI WORLD"], "account": "Broker", "asset_class": "Equity"},
}


class FundLinkTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = Path(self.dir.name) / "private_data.json"
        self.file.write_text(json.dumps({"funds": FUNDS, "merchants": {"x": "y"}}))
        patches = [mock.patch.object(private_data, "PRIVATE_FILE", self.file),
                   mock.patch.dict(processor.INVESTMENT_FUNDS,
                                   {n: (list(f["keywords"]), f["account"]) for n, f in FUNDS.items()},
                                   clear=True),
                   mock.patch.dict(processor.FUND_ISINS, {"LU0000000001": "Alpha S&P 500"}, clear=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        private_data.load.cache_clear()
        self.addCleanup(private_data.load.cache_clear)
        self.addCleanup(self.dir.cleanup)

    def test_isin_matches_whatever_the_name(self):
        desc = "Operar: Savings plan execution LU0000000001 Brand New Name, quantity: 1"
        self.assertEqual(processor._detect_investment_fund(desc, "Broker")[0], "Alpha S&P 500")

    def test_renamed_label_is_suggested_for_the_right_fund(self):
        self.assertEqual(processor.suggest_fund("AMUNDI S&P 500 SCREENED - AE E", "Broker"), "Alpha S&P 500")
        self.assertIsNone(processor.suggest_fund("Aportacion automatica cartera", "Broker"))
        self.assertIsNone(processor.suggest_fund("AMUNDI S&P 500 SCREENED", "Other bank"))

    def test_linking_a_label_makes_later_rows_match_and_keeps_the_file(self):
        label = "AMUNDI S&P 500 SCREENED - AE E"
        self.assertEqual(processor._detect_investment_fund(label)[0], "Other Investment")
        self.assertTrue(processor.link_fund("Alpha S&P 500", keywords=[label]))
        self.assertEqual(processor._detect_investment_fund(label + " @")[0], "Alpha S&P 500")
        saved = json.loads(self.file.read_text())
        self.assertEqual(list(saved["funds"]), list(FUNDS))       # order kept: it sets the colours
        self.assertEqual(saved["merchants"], {"x": "y"})
        self.assertIn(label, saved["funds"]["Alpha S&P 500"]["keywords"])
        self.assertFalse(processor.link_fund("Alpha S&P 500", keywords=[label.lower()]))   # no duplicates


if __name__ == "__main__":
    unittest.main()
