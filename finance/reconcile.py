"""
reconcile.py — Does the app's cash agree with what the bank says?

Every cash figure in this app is rebuilt by adding up transactions, so one row
that was never imported, or imported twice, shifts it without anything looking
wrong. The only way to find out is to compare against the real balance, which
only you can see. This module records those real balances and does the rest.

A single check says whether the total is right. Two checks say much more: when
the difference changes between them, whatever went wrong happened in between,
so each new check narrows the search to the days since the last one. A
difference that stays the same is old news, usually money that was already in
the account before the first imported transaction.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from . import dates
from .jsonfile import read_json, write_json

BALANCES_FILE = Path(__file__).resolve().parent.parent / "data" / "bank_balances.json"

# How far apart the two sides of one movement may be dated: card payments and
# transfers often post a few days later in one place than in the other.
WINDOW_DAYS = 5


# ── Recorded balances ─────────────────────────────────────────────────────────

def load_balances() -> dict[str, dict[str, float]]:
    """{account: {"2026-09-19": 123.45}}, skipping anything unreadable."""
    clean: dict[str, dict[str, float]] = {}
    for account, checks in read_json(BALANCES_FILE, {}).items():
        for day, value in (checks.items() if isinstance(checks, dict) else ()):
            try:
                clean.setdefault(account, {})[date.fromisoformat(day).isoformat()] = float(value)
            except (TypeError, ValueError):
                continue
    return clean


def save_balances(day: date, values: dict[str, float]) -> None:
    """Record what each account held at the end of `day`. Zero is a real balance;
    leave an account out to say nothing about it."""
    balances = load_balances()
    for account, value in values.items():
        balances.setdefault(account, {})[day.isoformat()] = round(float(value), 2)
    write_json(BALANCES_FILE, balances)


def delete_balance(account: str, day: str) -> None:
    balances = load_balances()
    balances.get(account, {}).pop(day, None)
    write_json(BALANCES_FILE, {a: checks for a, checks in balances.items() if checks})


# ── Comparing ─────────────────────────────────────────────────────────────────

def _day(dt) -> date:
    return dt.date() if hasattr(dt, "date") else dt


def _cents(x: float) -> int:
    """Whole cents, so that comparing sums is exact."""
    return round(float(x) * 100)


def balance_on(rows, account: str, day: date) -> float:
    """What the transactions say the account held at the end of `day`."""
    return sum(_cents(r[1]) for r in rows if r[4] == account and _day(r[0]) <= day) / 100


def check_account(rows, account: str, balances: dict[str, float],
                  as_of: date | None = None) -> list[dict]:
    """
    Every recorded balance of one account against the app's, oldest first.

    diff is bank minus app, so a positive one means the app is missing money.
    step is how much diff changed since the previous usable check, and status:

      match        the two agree
      new          a difference that appeared since the previous check
      same         a difference, but no different from the previous check's
      first        a difference on the first check, so nothing to compare with
      not_covered  dated after the data ends, so it can't be compared yet
    """
    as_of = as_of or dates.data_as_of(rows)
    out, previous = [], None
    for iso in sorted(balances):
        day, bank = date.fromisoformat(iso), balances[iso]
        check = {"account": account, "date": day, "bank": bank, "app": None, "diff": None,
                 "step": None, "since": None, "status": "not_covered"}
        if day <= as_of:
            app = balance_on(rows, account, day)
            diff = (_cents(bank) - _cents(app)) / 100
            check.update(app=app, diff=diff, since=previous and previous["date"],
                         step=(_cents(diff) - _cents(previous["diff"] if previous else 0)) / 100)
            check["status"] = ("match" if not diff else
                               "first" if previous is None else
                               "new" if check["step"] else "same")
            previous = check
        out.append(check)
    return out


def check_all(rows, balances: dict[str, dict[str, float]] | None = None) -> dict[str, list[dict]]:
    balances = load_balances() if balances is None else balances
    as_of = dates.data_as_of(rows)
    return {account: check_account(rows, account, balances[account], as_of)
            for account in sorted(balances)}


def latest(checks: list[dict]) -> dict | None:
    """The most recent check that could be compared."""
    return next((c for c in reversed(checks) if c["status"] != "not_covered"), None)


# ── Explaining a difference ───────────────────────────────────────────────────

def explain(rows, check: dict) -> list[dict]:
    """
    Single transactions that would account for a difference, likeliest first.

    Suggestions to look at, never changes: the same amount turning up can be a
    coincidence, and a difference made of several mistakes matches nothing.
    Returns [{"why", "date", "amount", "description", "account"}, ...].
    """
    if not check["step"]:
        return []
    account, end = check["account"], check["date"]
    start, missing = check["since"] or date.min, _cents(check["step"])
    mine = [r for r in rows if r[4] == account]
    inside = [r for r in mine if start < _day(r[0]) <= end]
    copies = Counter((_day(r[0]), _cents(r[1]), str(r[2]).strip().lower()) for r in inside)

    found = []

    def add(why, row):
        found.append({"why": why, "date": _day(row[0]), "amount": row[1],
                      "description": row[2], "account": row[4]})

    seen = set()
    for r in inside:
        key = (_day(r[0]), _cents(r[1]), str(r[2]).strip().lower())
        if _cents(r[1]) == -missing and copies[key] > 1 and key not in seen:
            seen.add(key)
            add("Saved more than once", r)

    # The other half of a transfer whose half in this account was never imported.
    # One already paired with a row in any other account went there instead.
    near = timedelta(days=WINDOW_DAYS)
    for r in rows:
        day = _day(r[0])
        if (r[4] != account and r[3] in ("Self-transfer", "Other")
                and _cents(r[1]) == -missing and start < day <= end
                and not any(m[4] != r[4] and _cents(m[1]) == missing
                            and abs(_day(m[0]) - day) <= near for m in rows)):
            add("Other half of a transfer missing here", r)

    for r in mine:
        if _cents(r[1]) == missing and end < _day(r[0]) <= end + near:
            add("Dated just after the check", r)

    for r in inside:
        if 2 * _cents(r[1]) == -missing:
            add("Saved with the wrong sign", r)

    for r in inside:
        key = (_day(r[0]), _cents(r[1]), str(r[2]).strip().lower())
        if _cents(r[1]) == -missing and key not in seen:
            add("Same amount: may not belong here", r)
    return found
