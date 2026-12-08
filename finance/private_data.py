"""
private_data.py — Your own funds and merchants, kept out of the code.

The names of the funds you hold and the places you shop say a lot about you, so
they live in data/private_data.json, which is gitignored. Copy
private_data.example.json to private_data.json and fill in your own. Without
the file the app still works; it just recognises fewer transactions.
"""

import shutil
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .jsonfile import read_json, write_json
from .paths import DATA_DIR

PRIVATE_FILE = DATA_DIR / "private_data.json"
BACKUP_DIR = "backups"
BACKUP_KEEP = 20

ASSET_CLASSES = ("Equity", "Fixed income", "Commodities", "Unspecified")
# Names the app gives rows itself; a fund called one of these would be
# indistinguishable from them.
RESERVED_NAMES = {"OTHER INVESTMENT", "BBVA INVESTMENT FUNDS"}
# A keyword matches anywhere in a description, so a very short one ("DE")
# would pull in unrelated rows.
MIN_KEYWORD_LEN = 4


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
        _save(data)
    return added


# ── Editing funds from the app ────────────────────────────────────────────────
# Hand-editing private_data.json is easy to get wrong, and a broken file means
# every fund lands in "Other Investment". So every save from the app is checked
# first, and the file as it was is copied to data/backups/ before it's replaced.

def _clean_keywords(keywords) -> list[str]:
    out = []
    for kw in keywords:
        kw = kw.strip().rstrip("@").strip().upper()
        if kw and kw not in out:
            out.append(kw)
    return out


def validate_funds(funds) -> list[str]:
    """Every problem with a "funds" section, in words; empty when it's fine."""
    if not isinstance(funds, dict):
        return ["The funds section isn't a list of funds."]
    errors = []
    for name, f in funds.items():
        if not isinstance(name, str) or not name.strip():
            errors.append("A fund has no name.")
            continue
        if name.strip().upper() in RESERVED_NAMES:
            errors.append(f"“{name}” is a name the app uses itself; pick another.")
        if not isinstance(f, dict):
            errors.append(f"“{name}” has no details.")
            continue
        keywords = f.get("keywords")
        if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
            errors.append(f"“{name}”: keywords must be a list of text.")
            keywords = []
        elif not keywords and not f.get("isins"):
            errors.append(f"“{name}” needs at least one keyword, or nothing will match it.")
        if not isinstance(f.get("account"), str) or not f["account"].strip():
            errors.append(f"“{name}” needs an account.")
        if f.get("asset_class") not in ASSET_CLASSES:
            errors.append(f"“{name}”: asset class must be one of {', '.join(ASSET_CLASSES)}.")
        if not isinstance(f.get("isins", []), list):
            errors.append(f"“{name}”: isins must be a list.")
    return errors


def _backup() -> Path | None:
    """Copy the file as it is now to data/backups/, keeping the newest few."""
    if not PRIVATE_FILE.exists():
        return None
    folder = PRIVATE_FILE.parent / BACKUP_DIR
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = folder / f"{PRIVATE_FILE.stem}_{stamp}.json"
    n = 1
    while dest.exists():                         # two saves in one second
        dest = folder / f"{PRIVATE_FILE.stem}_{stamp}-{n}.json"
        n += 1
    shutil.copy2(PRIVATE_FILE, dest)
    for old in sorted(folder.glob(f"{PRIVATE_FILE.stem}_*.json"), reverse=True)[BACKUP_KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass
    return dest


def _save(data: dict) -> None:
    """Check, back up, write, and read back. Raises ValueError (nothing written)
    when the funds don't pass validate_funds."""
    errors = validate_funds(data.get("funds", {}))
    if errors:
        raise ValueError("\n".join(errors))
    _backup()
    # unsorted: the fund order in the file sets each fund's colour
    write_json(PRIVATE_FILE, data, sort_keys=False)
    if read_json(PRIVATE_FILE, {}) != data:      # should never happen; never silently
        raise OSError(f"{PRIVATE_FILE} didn't read back as written; "
                      f"the previous version is in {PRIVATE_FILE.parent / BACKUP_DIR}.")
    load.cache_clear()


def save_fund(name: str, keywords, account: str, asset_class: str, new: bool) -> None:
    """Create a fund (new=True) or change an existing one's keywords, account
    and asset class. Its ISINs are kept. New funds go last, so the funds you
    already have keep their colours and win when a description matches both.
    Raises ValueError with what's wrong; nothing is written then."""
    name = name.strip()
    data = read_json(PRIVATE_FILE, {})
    funds = data.setdefault("funds", {})
    if new and any(n.strip().upper() == name.upper() for n in funds):
        raise ValueError(f"There is already a fund called “{name}”.")
    if not new and name not in funds:
        raise KeyError(name)
    keywords = _clean_keywords(keywords)
    if not name:
        raise ValueError("The fund needs a name.")
    if not keywords:
        raise ValueError("Add at least one keyword: text that appears in the fund's "
                         "transactions, e.g. APERTURA DEP.")
    problems = []
    for kw in keywords:
        if len(kw) < MIN_KEYWORD_LEN:
            problems.append(f"The keyword “{kw}” is too short (at least {MIN_KEYWORD_LEN} "
                            "characters), it would match unrelated transactions.")
        for other, f in funds.items():
            if other != name and kw in (k.upper() for k in f.get("keywords", [])):
                problems.append(f"The keyword “{kw}” already belongs to “{other}”.")
    if problems:
        raise ValueError("\n".join(problems))
    entry = funds.setdefault(name, {})
    entry.update(keywords=keywords, account=account.strip(),
                 asset_class=asset_class)
    _save(data)


def remove_fund(name: str) -> None:
    """Delete a fund; its rows go back to "Other Investment"."""
    data = read_json(PRIVATE_FILE, {})
    if name not in data.get("funds", {}):
        raise KeyError(name)
    del data["funds"][name]
    _save(data)
