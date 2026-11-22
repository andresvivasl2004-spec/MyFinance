"""The editable files in data/."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import pandas as pd

from finance import auto_parser, categorizer, config


class ShippedFiles(unittest.TestCase):
    def test_keywords_are_lowercase_and_listed_once(self):
        words = [w for group in config.merchants()["categories"].values() for w in group]
        self.assertEqual(sorted(words), sorted(set(words)))
        self.assertEqual([w for w in words if w != w.lower()], [])

    def test_date_formats_are_usable(self):
        for fmt in config.bank_formats()["detection"]["date_formats"]:
            day = datetime(2026, 4, 28)
            self.assertEqual(datetime.strptime(day.strftime(fmt), fmt), day)

    def test_pdf_columns(self):
        self.assertEqual([auto_parser._pdf_col(x) for x in (50, 100, 404, 405, 427, 465)],
                         ["date", "type", "desc", "in", "out", "balance"])


class Descriptions(unittest.TestCase):
    def describe(self, bank, **cells):
        return categorizer._describe(categorizer.BANK_PARSERS[bank]["description"],
                                     pd.Series(cells))

    def test_bbva(self):
        for (concept, movement, notes), text in {
            ("Pago", "Pago con tarjeta", "4188123412341234 SHOP"): "SHOP",
            ("Pago", "Pago con tarjeta", "nan"): "Pago",
            ("Bizum", "Recibido: vet", ""): "Bizum: Recibido: vet",
            ("nan", "Solo", ""): "Solo",
            ("Algo", float("nan"), "nan"): "Algo",
        }.items():
            self.assertEqual(self.describe("bbva", Concepto=concept, Movimiento=movement,
                                           Observaciones=notes), text)

    def test_myinvestor(self):
        self.assertEqual(self.describe("myinvestor", Movimiento=" PERIODO 1 "), "PERIODO 1")


class Mistakes(unittest.TestCase):
    def message(self, text):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(config, "DATA_DIR", Path(folder)):
            if text is not None:
                (Path(folder) / "merchants.json").write_text(text)
            with self.assertRaises(config.ConfigError) as caught:
                config.merchants.__wrapped__()
            return str(caught.exception)

    def test_are_explained(self):
        self.assertIn("is missing", self.message(None))
        self.assertIn("mistake on line 2", self.message('{\n"a" 1}'))
        self.assertIn("no grocery_shops section", self.message(json.dumps({"categories": {}})))
        self.assertIn("no categories", self.message("[]"))


if __name__ == "__main__":
    unittest.main()
