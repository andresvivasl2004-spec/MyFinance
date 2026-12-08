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
                   mock.patch.dict(processor.FUND_ISINS, {"LU0000000001": "Alpha S&P 500"}, clear=True),
                   mock.patch.dict(processor.FUND_ASSET_CLASS, {}, clear=True)]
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


    # ── Creating and editing funds from the app ──────────────────────────────
    def backups(self):
        folder = self.file.parent / "backups"
        return sorted(folder.iterdir()) if folder.exists() else []

    def test_new_fund_takes_its_rows_out_of_other_investment(self):
        desc = "APERTURA DEP. 12345"
        self.assertEqual(processor._detect_investment_fund(desc, "MyInvestor")[0], "Other Investment")
        before = self.file.read_text()
        processor.save_fund("MyInvestor Deposit", ["apertura dep. @", ""], "MyInvestor",
                            "Fixed income", new=True)
        self.assertEqual(processor._detect_investment_fund(desc, "MyInvestor"),
                         ("MyInvestor Deposit", "MyInvestor"))
        self.assertEqual(processor.FUND_ASSET_CLASS["MyInvestor Deposit"], "Fixed income")
        saved = json.loads(self.file.read_text())
        self.assertEqual(list(saved["funds"])[-1], "MyInvestor Deposit")   # new ones go last
        self.assertEqual(saved["funds"]["MyInvestor Deposit"]["keywords"], ["APERTURA DEP."])
        self.assertEqual(saved["merchants"], {"x": "y"})
        [backup] = self.backups()
        self.assertEqual(backup.read_text(), before)

    def test_editing_keeps_isins_and_order(self):
        processor.save_fund("Alpha S&P 500", ["AMUNDI S&P 500 SCREENED"], "Broker 2", "Equity",
                            new=False)
        saved = json.loads(self.file.read_text())
        self.assertEqual(list(saved["funds"]), list(FUNDS))
        self.assertEqual(saved["funds"]["Alpha S&P 500"]["isins"], ["LU0000000001"])
        self.assertEqual(processor.INVESTMENT_FUNDS["Alpha S&P 500"],
                         (["AMUNDI S&P 500 SCREENED"], "Broker 2"))
        self.assertEqual(processor._detect_investment_fund("AMUNDI INDEX S&P 500 ESG")[0],
                         "Other Investment")

    def test_bad_input_is_refused_and_nothing_is_written(self):
        before = self.file.read_text()
        bad = [("Alpha World", ["NEW LABEL"], "Broker", "Equity", True),       # name taken
               ("other investment", ["NEW LABEL"], "Broker", "Equity", True),  # reserved
               ("", ["NEW LABEL"], "Broker", "Equity", True),
               ("Beta", [" "], "Broker", "Equity", True),                      # no keyword
               ("Beta", ["DEP"], "Broker", "Equity", True),                    # too short
               ("Beta", ["AMUNDI INDEX MSCI WORLD"], "Broker", "Equity", True),  # Alpha World's
               ("Beta", ["NEW LABEL"], " ", "Equity", True),                   # no account
               ("Beta", ["NEW LABEL"], "Broker", None, True),                  # no asset class
               ("Beta", ["NEW LABEL"], "Broker", "Shares", True)]
        for args in bad:
            with self.subTest(args), self.assertRaises(ValueError):
                processor.save_fund(*args)
        self.assertEqual(self.file.read_text(), before)
        self.assertEqual(self.backups(), [])
        self.assertNotIn("Beta", processor.INVESTMENT_FUNDS)

    def test_removed_fund_goes_back_to_other_investment(self):
        processor.remove_fund("Alpha World")
        self.assertEqual(processor._detect_investment_fund("AMUNDI INDEX MSCI WORLD")[0],
                         "Other Investment")
        self.assertNotIn("Alpha World", json.loads(self.file.read_text())["funds"])
        self.assertEqual(len(self.backups()), 1)

    def test_only_the_newest_backups_are_kept(self):
        for i in range(private_data.BACKUP_KEEP + 3):
            processor.save_fund("Alpha World", [f"LABEL NUMBER {i}"], "Broker", "Equity", new=False)
        self.assertEqual(len(self.backups()), private_data.BACKUP_KEEP)


if __name__ == "__main__":
    unittest.main()
