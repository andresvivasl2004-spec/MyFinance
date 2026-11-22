"""The made-up household, and the whole app drawn with it."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from finance import demo

PROJECT = Path(__file__).resolve().parent.parent

# In its own process, because the demo has to be set up before the app is imported.
DRAW = """
import json, os, sys
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(sys.argv[1], default_timeout=120).run()
from finance import paths, storage
def state():
    return {"errors": [e.message for e in at.exception], "tabs": [t.label for t in at.tabs],
            "empty": [t.label for t in at.tabs if not len(t.children)]}
out = {"first": state(), "home": str(paths.HOME), "demo": paths.IS_DEMO, "file": storage.GLOBAL_FILE}
at.multiselect[0].set_value(["Main Bank"]).run()
out["one account"] = state()
os.rename(storage.GLOBAL_FILE, storage.GLOBAL_FILE + ".away")
at.run()
out["no data"] = state()
print("RESULT" + json.dumps(out))
"""


class Household(unittest.TestCase):
    def test_same_story_every_time_and_never_in_the_future(self):
        for today in (date(2026, 11, 22), date(2027, 3, 1), date(2028, 2, 29)):
            df = demo.transactions(today)
            self.assertTrue(df.equals(demo.transactions(today)))
            self.assertLess(df["Date"].max(), today.isoformat())
            self.assertGreater(len(df), 400)

    def test_transfers_cancel_out(self):
        df = demo.transactions(date(2026, 11, 22))
        self.assertEqual(df[df["Category"] == "Self-transfer"]["Amount"].sum(), 0)

    def test_refuses_a_folder_with_anything_in_it(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "mine.txt").write_text("keep")
            with self.assertRaises(FileExistsError):
                demo.build(Path(folder))
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["mine.txt"])


class WholeApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {k: v for k, v in os.environ.items() if not k.startswith("FINANZAS_")}
        done = subprocess.run([sys.executable, "-B", "-c", DRAW, str(PROJECT / "demo.py")],
                              capture_output=True, text=True, env=env, cwd=PROJECT, timeout=300)
        line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT")), None)
        if line is None:
            raise AssertionError(done.stderr[-3000:])
        cls.out = json.loads(line[len("RESULT"):])

    def test_every_tab_draws_without_errors(self):
        for name in ("first", "one account", "no data"):
            with self.subTest(name):
                self.assertEqual(self.out[name]["errors"], [])
                self.assertEqual(len(self.out[name]["tabs"]), 9)
                self.assertEqual(self.out[name]["empty"], [])

    def test_runs_away_from_the_project_and_cleans_up(self):
        self.assertTrue(self.out["demo"])
        self.assertNotIn(str(PROJECT), self.out["file"])
        self.assertFalse(Path(self.out["home"]).exists())


if __name__ == "__main__":
    unittest.main()
