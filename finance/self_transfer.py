"""
self_transfer.py — Spot transfers between your own accounts by pairing the two
halves, instead of relying on what the bank wrote in the description.

A self-transfer has a signature that's independent of wording: the same amount
leaves one of your accounts and arrives in another within a few days. That is a
far more reliable signal than a keyword ever appearing in the text, but it is
not proof: you could pay 20 € for lunch the day a friend sends you 20 € to
another account. So matches are suggestions, shown for review before anything
is saved, and only rows that could plausibly be a transfer are considered.
"""

from __future__ import annotations

from datetime import datetime

# How many days apart the two halves of a transfer can settle and still count
# as a match (bank processing lag between accounts).
DATE_WINDOW_DAYS = 5

# What a half of a transfer may have been called so far. A row that a keyword
# recognised as, say, groceries is never turned into a transfer.
POSSIBLE_CATEGORIES = (None, "Self-transfer", "Income", "Other")


def _cents(x) -> int:
    return round(float(x) * 100)


def _pair(left: list[tuple], right: list[tuple]) -> list[tuple[int, int]]:
    """
    Pair (date, cents, account) items of `left` with opposite ones of `right`,
    nearest dates first and each used once. Returns index pairs.
    """
    by_amount: dict[int, list[int]] = {}
    for j, (_, cents, _) in enumerate(right):
        by_amount.setdefault(cents, []).append(j)
    options = []
    for i, (day, cents, account) in enumerate(left):
        for j in by_amount.get(-cents, ()) if cents else ():
            apart = abs((right[j][0] - day).days)
            if right[j][2] != account and apart <= DATE_WINDOW_DAYS:
                options.append((apart, i, j))
    pairs, used_left, used_right = [], set(), set()
    for _, i, j in sorted(options):
        if i not in used_left and j not in used_right:
            used_left.add(i)
            used_right.add(j)
            pairs.append((i, j))
    return pairs


def _unpaired(saved: list[tuple]) -> list[tuple]:
    """Saved rows that could be half of a transfer and whose other half isn't there yet."""
    rows = [r for r in saved if r[3] in POSSIBLE_CATEGORIES]
    items = [(r[0], _cents(r[1]), r[4]) for r in rows]
    outs = [i for i, x in enumerate(items) if x[1] < 0]
    ins = [i for i, x in enumerate(items) if x[1] > 0]
    taken = set()
    for a, b in _pair([items[i] for i in outs], [items[i] for i in ins]):
        taken |= {outs[a], ins[b]}
    return [r for i, r in enumerate(rows) if i not in taken]


def find_transfers(rows: list[dict], source: str, saved: list[tuple]) -> dict[int, tuple]:
    """
    Which of the rows being imported are the other half of a saved transaction.

    Parameters
    ----------
    rows   : the rows being imported, as {"date": "YYYY-MM-DD", "amount", ...,
             "category": what keywords say, or None}.
    source : the account they belong to.
    saved  : stored transactions, (date, amount, description, category, account),
             as returned by storage.load_from_global().

    Returns
    -------
    {index into rows: the saved transaction it matches}. A saved row is used at
    most once, and one that already has its other half is not used at all.
    """
    # Rows of this import that are already saved would pair with their own
    # counterpart's partner and hide it, so this account is left out.
    candidates = [r for r in _unpaired(saved) if r[4] != source]
    index = [i for i, r in enumerate(rows) if r.get("category") in POSSIBLE_CATEGORIES]
    left = [(datetime.strptime(rows[i]["date"], "%Y-%m-%d"), _cents(rows[i]["amount"]), source)
            for i in index]
    right = [(r[0], _cents(r[1]), r[4]) for r in candidates]
    return {index[i]: candidates[j] for i, j in _pair(left, right)}
