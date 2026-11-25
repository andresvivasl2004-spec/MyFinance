"""
jsonfile.py — Read and write settings files safely: a damaged one never stops the
app, and a save never leaves half a file.

A file that can't be read is copied to <name>.corrupt first, so falling back to
the defaults (and saving over it later) never destroys what was in it.
"""

import json
import os
import shutil
from pathlib import Path


def read_json(path: Path, default):
    """The parsed file, or `default` if it is missing, damaged or of another type."""
    path = Path(path)
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        data = None
    if isinstance(data, type(default)):
        return data
    try:
        shutil.copy2(path, path.with_name(path.name + ".corrupt"))
    except OSError:
        pass
    return default


def write_json(path: Path, data, sort_keys: bool = True) -> None:
    """Write beside the file and swap it in, so a crash can't leave half a file."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=sort_keys) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)
