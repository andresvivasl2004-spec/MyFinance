"""
overview.py — What the home screen says: how this month is going, and what
deserves a look.

Everything here is a summary of something another tab shows in full, so each
point names the tab to go to. Nothing is judged good or bad; "worth a look"
means the numbers elsewhere may be wrong or out of date until you do.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from . import dates, exclusions, reconcile, storage, subscriptions, valuation

NOT_SPENDING = {"Income", "Interest", "Self-transfer", "Investments"}

USUAL_MONTHS = 6          # how many complete months "usual" averages over
STALE_DAYS = 10           # data older than this is out of date
QUIET_DAYS = 45           # an account this far behind the others may be missing a file
CHECK_DAYS = 60           # how long a bank balance check stays fresh
VALUATION_MONTHS = 3      # same for fund valuations
LOOK_BACK_YEARS = 2       # older incomplete months are not brought up again
RECENT_DAYS = 90          # a price rise this new is worth mentioning


# ── This month ────────────────────────────────────────────────────────────────

def month_so_far(rows, exclude=(), today: date | None = None) -> dict:
    """
    Spending in the month the data ends in, against what earlier months had
    spent by the same day. A refund lowers it.

    "usual" is None when there is no complete month to compare with.
    """
    as_of = dates.data_as_of(rows, today)
    month = dates.month_key(as_of)
    before = [m for m in dates.complete_months(rows, exclude, today) if m < month][-USUAL_MONTHS:]
    whole_month = as_of.day == calendar.monthrange(as_of.year, as_of.month)[1]

    now: dict[str, float] = {}
    usual: dict[str, float] = {}
    for dt, amount, _desc, cat, _src in rows:
        if cat in NOT_SPENDING:
            continue
        m = dates.month_key(dt)
        if m == month:
            now[cat] = now.get(cat, 0.0) - amount
        elif m in before and (whole_month or dt.day <= as_of.day):
            usual[cat] = usual.get(cat, 0.0) - amount / len(before)
    categories = sorted(({"category": c, "now": now.get(c, 0.0), "usual": usual.get(c, 0.0)}
                         for c in set(now) | set(usual)), key=lambda c: -c["now"])
    return {"month": month, "as_of": as_of, "months_compared": len(before),
            "now": sum(now.values()), "usual": sum(usual.values()) if before else None,
            "categories": categories}


# ── Worth a look ──────────────────────────────────────────────────────────────

def _point(level: str, text: str, tab: str) -> dict:
    return {"level": level, "text": text, "tab": tab}


def _names(items, most: int = 3) -> str:
    items = list(items)
    more = f" and {len(items) - most} more" if len(items) > most else ""
    return ", ".join(items[:most]) + more


def _freshness(rows, as_of, today):
    last: dict[str, date] = {}
    for r in rows:
        day = r[0].date() if hasattr(r[0], "date") else r[0]
        last[r[4]] = max(last.get(r[4], day), day)
    age = (today - as_of).days
    if age > STALE_DAYS:
        yield _point("warning", f"Your newest transaction is from {as_of:%d %b %Y}, {age} days "
                     "ago, so every figure here is from then.", "Add New Month")
    quiet = [f"{a} (since {d:%d %b %Y})" for a, d in sorted(last.items())
             if (as_of - d).days > QUIET_DAYS]
    if quiet:
        yield _point("info", f"No transactions lately from {_names(quiet)}. If the account is "
                     "still in use, a file may be missing.", "Add New Month")


def _balances(rows, as_of, balances):
    accounts = {r[4] for r in rows}
    checks = {a: reconcile.latest(c) for a, c in reconcile.check_all(rows, balances).items()
              if a in accounts}
    checks = {a: c for a, c in checks.items() if c}
    off = [f"{a} by €{abs(c['diff']):,.2f}" for a, c in checks.items()
           if c["status"] in ("new", "first")]
    if off:
        yield _point("warning", f"The app and your bank disagree: {_names(off)}.", "Net Worth")
    if not checks:
        yield _point("info", "The cash figures have never been checked against your bank.",
                     "Net Worth")
    else:
        newest = max(c["date"] for c in checks.values())
        if (as_of - newest).days > CHECK_DAYS:
            yield _point("info", f"The last check against your bank was on {newest:%d %b %Y}.",
                         "Net Worth")


def _valuations(rows, as_of, detect_fund):
    if not any(r[3] == "Investments" for r in rows):
        return
    res = valuation.compute_returns(rows, detect_fund)
    if not res["month"]:
        yield _point("info", "Your funds have no recorded value yet.", "Investments")
        return
    year, month = (int(x) for x in res["month"].split("-"))
    if (as_of.year - year) * 12 + as_of.month - month >= VALUATION_MONTHS:
        yield _point("info", f"Your funds were last valued in {res['month']}.", "Investments")
    unvalued = [f["fund"] for f in res["funds"] if not f["valued"]]
    if unvalued:
        yield _point("info", f"Not valued, so left out of your returns: {_names(unvalued)}.",
                     "Investments")


def attention(rows, *, exclude=(), dismissed=(), balances=None, detect_fund=None,
              today: date | None = None) -> list[dict]:
    """
    Things worth a look, warnings first: [{"level", "text", "tab"}, ...].

    balances defaults to the ones recorded; pass detect_fund
    (processor._detect_investment_fund) to include the fund valuations.
    """
    if not rows:
        return []
    today = today or date.today()
    as_of = dates.data_as_of(rows, today)
    points = [*_freshness(rows, as_of, today), *_balances(rows, as_of, balances)]
    if detect_fund:
        points += _valuations(rows, as_of, detect_fund)

    repeats = storage.find_duplicate_groups(rows, set(dismissed))
    if repeats:
        what = ("1 transaction is" if len(repeats) == 1 else f"{len(repeats)} transactions are")
        points.append(_point("warning", f"{what} saved more than once. They may be real repeats.",
                             "Anomalies"))
    oldest = dates.month_key(as_of - timedelta(days=365 * LOOK_BACK_YEARS))
    thin = [s["month"] for s in exclusions.suspect_months(rows)
            if s["month"] >= oldest and s["month"] not in set(exclude)]
    if thin:
        points.append(_point("info", f"These months look incomplete: {_names(thin)}.",
                             "Expense Analysis"))
    # By merchant only: a whole category's total is not a price, least of all for
    # a month still in progress.
    for s in subscriptions.detect(rows, today=as_of):
        step = s["steps"][-1] if s["steps"] and not s["lapsed"] else None
        if step and step["to"] > step["from"] and as_of - step["when"] <= timedelta(RECENT_DAYS):
            points.append(_point("info", f"{s['merchant']} went up from €{step['from']:,.2f} to "
                                 f"€{step['to']:,.2f} on {step['when']:%d %b %Y}.",
                                 "Expense Analysis"))
    return sorted(points, key=lambda p: p["level"] != "warning")
