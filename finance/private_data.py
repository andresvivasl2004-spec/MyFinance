"""
private_data.py — Your own funds and merchants, kept out of the code.

The names of the funds you hold and the places you shop say a lot about you, so
they live in data/private_data.json, which is gitignored. Copy
private_data.example.json to private_data.json and fill in your own. Without
the file the app still works; it just recognises fewer transactions.
"""

from functools import lru_cache
from pathlib import Path

from .jsonfile import read_json, write_json
from .paths import DATA_DIR

PRIVATE_FILE = DATA_DIR / "private_data.json"


@lru_cache(maxsize=1)
def load() -> dict:
    """{"funds": {name: {"keywords", "account", "asset_class", "isins"}},
    "merchants": {keyword: category}, "grocery_keywords": {shop: [keyword]}}.
    Read once; restart the app after editing the file."""
    data = read_json(PRIVATE_FILE, {})
    return {k: data.get(k, {}) for k in ("funds", "merchants", "grocery_keywords")}


def add_fund_links(fund: str, keywords=(), isins=()) -> bool:
    """Add export labels and ISINs to one fund in the file, so a renamed fund
    keeps collecting its contributions. Returns whether anything was added.
    Callers should then refresh what was built from load() (see
    processor.link_fund)."""
    data = read_json(PRIVATE_FILE, {})
    entry = data.get("funds", {}).get(fund)
    if entry is None:
        raise KeyError(fund)
    added = False
    for field, new in (("keywords", keywords), ("isins", isins)):
        have = entry.setdefault(field, [])
        for item in new:
            item = item.strip().upper()
            if item and item not in have:
                have.append(item)
                added = True
    if added:
        # unsorted: the fund order in the file sets each fund's colour
        write_json(PRIVATE_FILE, data, sort_keys=False)
        load.cache_clear()
    return added
