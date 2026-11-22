"""
paths.py — Where your data is kept.

Normally that is the project folder: transactions in its root, everything else
in data/. Setting FINANZAS_HOME before the app starts moves all of it somewhere
else, which is how the demo runs without ever touching real data.
"""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("FINANZAS_HOME") or PROJECT_DIR).resolve()
DATA_DIR = HOME / "data"
IS_DEMO = os.environ.get("FINANZAS_DEMO") == "1"
