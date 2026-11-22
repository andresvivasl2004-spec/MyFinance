"""
config.py — The editable files that say what banks and merchants look like.

data/bank_formats.json and data/merchants.json come with the app and are meant
to be edited: add your bank, your country's supermarkets, another language.
Things that say something about you (your funds, your corner café) belong in
data/private_data.json instead, which is never committed.

Read once, so restart the app after editing one.
"""

import json
from functools import lru_cache

from .paths import PROJECT_DIR

# Always the project's own: these describe the world, not you.
DATA_DIR = PROJECT_DIR / "data"


class ConfigError(ValueError):
    """An editable file is missing or has a mistake in it."""


def _read(name: str, *sections: str) -> dict:
    path = DATA_DIR / name
    hint = f"Fix it, or go back to the original with: git checkout -- data/{name}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"data/{name} is missing. {hint}") from None
    except json.JSONDecodeError as e:
        raise ConfigError(f"data/{name} has a mistake on line {e.lineno}: {e.msg}. {hint}") from None
    missing = [s for s in sections if not isinstance(data, dict) or s not in data]
    if missing:
        raise ConfigError(f"data/{name} has no {', '.join(missing)} section. {hint}")
    return data


@lru_cache(maxsize=None)
def bank_formats() -> dict:
    """{"banks": {...}, "detection": {...}, "pdf": {...}}"""
    return _read("bank_formats.json", "banks", "detection", "pdf")


@lru_cache(maxsize=None)
def merchants() -> dict:
    """{"categories": {category: [keyword]}, "grocery_shops": {shop: [keyword]}}"""
    return _read("merchants.json", "categories", "grocery_shops")
