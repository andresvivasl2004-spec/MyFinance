"""
demo.py — Try the app with made-up data.
Run with:  streamlit run demo.py

Everything happens in a temporary folder that is deleted when you stop it. Your
own data is never opened, so import, edit and delete as much as you like.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))

# Once per server, and before any of the app is imported: its paths are fixed then.
if os.environ.get("FINANZAS_DEMO") != "1":
    if "finance.paths" in sys.modules:
        raise RuntimeError("Start the demo on its own: streamlit run demo.py")
    home = Path(tempfile.mkdtemp(prefix="finanzas-demo-"))
    atexit.register(shutil.rmtree, home, ignore_errors=True)
    os.environ.update(FINANZAS_HOME=str(home), FINANZAS_DEMO="1")

    from finance import demo

    demo.build(home)

app = PROJECT / "app.py"
exec(compile(app.read_text(encoding="utf-8"), str(app), "exec"),
     {"__name__": "__main__", "__file__": str(app)})
