"""
demo.py — A made-up household, for trying the app without your own data.

Nothing here describes a real person. The same seed gives the same story every
time, ending yesterday, and it is arranged so that every screen has something
to show: a subscription that got dearer, an expensive holiday, a refund, a
possible duplicate, a fund that fell, and a bank balance that doesn't match.
"""

from __future__ import annotations

import calendar
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

MONTHS = 26
MAIN, SAVINGS, BROKER = "Main Bank", "Savings Bank", "Broker One"
FUNDS = {
    "Global Equity ETF (Acc)": {"keywords": ["GLOBAL EQUITY ETF ACC"], "account": BROKER,
                                "asset_class": "Equity"},
    "Euro Bond Fund": {"keywords": ["EURO BOND FUND"], "account": BROKER,
                       "asset_class": "Fixed income"},
    "Physical Gold ETC": {"keywords": ["PHYSICAL GOLD ETC"], "account": BROKER,
                          "asset_class": "Commodities"},
}
SAMPLE_NAME = "sample_bank_export.csv"


def _months(today: date) -> list[tuple[int, int]]:
    index = today.year * 12 + today.month - 1
    return [divmod(i, 12) for i in range(index - MONTHS + 1, index + 1)]


def transactions(today: date | None = None) -> pd.DataFrame:
    """Date, Amount, Description, Category and Source of every made-up transaction."""
    today = today or date.today()
    rng, rows = random.Random(7), []

    def add(day, amount, text, category, source=MAIN):
        if day < today:
            rows.append([day.isoformat(), round(amount, 2), text, category, source])

    for n, (year, month0) in enumerate(_months(today)):
        month = month0 + 1
        last = calendar.monthrange(year, month)[1]

        def on(d):
            return date(year, month, min(d, last))

        if n == 0:
            add(on(1), 4200, "Opening savings", "Income", SAVINGS)
        add(on(1), 1950 + (80 if n >= 14 else 0), "Salary Example Ltd", "Income")
        add(on(3), -720, "Rent flat", "Rent")
        add(on(5), -(19.9 if n < 10 else 23.0 if n < 20 else 24.5), "Example Mobile", "Phone")
        add(on(6), -(28.9 if n < 16 else 31.9), "Example Gym", "Gym")
        add(on(8), -rng.uniform(38, 60) * (1.4 if month in (1, 2, 12) else 1), "Power Company",
            "Electricity")
        if month % 2:
            add(on(10), -rng.uniform(25, 45) * (1.9 if month in (1, 3, 11) else 1), "Gas Company",
                "Natural Gas")
        if month % 3 == 0:
            add(on(11), -rng.uniform(40, 52), "Water Company", "Water")
        add(on(12), -11.99, "Streaming Service", "Entertainment")
        for d in (4, 11, 18, 25):
            add(on(d), -rng.uniform(38, 72), rng.choice(["Lidl", "Mercadona", "Alcampo"]),
                "Groceries")
        for d in rng.sample(range(2, 28), rng.randint(3, 6)):
            add(on(d), -rng.uniform(9, 34), rng.choice(
                ["Corner Pizza", "Noodle House", "Tapas Bar", "Morning Coffee"]), "Dining & Food")
        for d in rng.sample(range(2, 28), 3):
            add(on(d), -rng.uniform(8, 30), rng.choice(["City Metro", "Renfe", "Fuel Station"]),
                "Transport and Gasoline")
        for d in rng.sample(range(2, 28), rng.randint(1, 2)):
            add(on(d), -rng.uniform(15, 90), rng.choice(["Clothes Shop", "Bookshop", "Hardware"]),
                "Shopping")
        if n % 4 == 1:
            add(on(21), -rng.uniform(20, 45), "Birthday present", "Social & Gifts")
        if n in (10, 22):
            add(on(14), -640, "Flights", "Travel")
            add(on(19), -880, "Seaside hotel", "Travel")
        if n % 12 == 5:
            add(on(22), 950, "Tax refund", "Income")

        # Transfers: both halves, a day or two apart.
        add(on(2), -250, "Transfer to savings", "Self-transfer")
        add(on(2) + timedelta(days=1), 250, "Transfer received", "Self-transfer", SAVINGS)
        add(on(2), -300, "Transfer to broker", "Self-transfer")
        add(on(2) + timedelta(days=2), 300, "Deposit", "Self-transfer", BROKER)
        add(on(7), -180, "Buy Global Equity ETF Acc", "Investments", BROKER)
        if n % 2:
            add(on(7), -120, "Buy Euro Bond Fund", "Investments", BROKER)
        if n % 3 == 0:
            add(on(9), -90, "Buy Physical Gold ETC", "Investments", BROKER)
        add(on(last), 4.5 + n * 0.45, "Interest", "Interest", SAVINGS)

    end = today - timedelta(days=1)
    add(end - timedelta(days=40), -79.9, "Clothes Shop", "Shopping")
    add(end - timedelta(days=33), 79.9, "Clothes Shop refund", "Shopping")
    for _ in range(2):
        add(end - timedelta(days=12), -2.5, "City Metro", "Transport and Gasoline")
    # The other half of this one is in the sample export, for the import to find.
    add(end - timedelta(days=2), 400, "Deposit", "Income", SAVINGS)
    return pd.DataFrame(rows, columns=["Date", "Amount", "Description", "Category", "Source"])


def sample_export(today: date | None = None) -> str:
    """A bank file to try the import with, as CSV text."""
    end = (today or date.today()) - timedelta(days=1)
    rows = [(end - timedelta(days=3), "-400.00", "Order 8841"),
            (end - timedelta(days=2), "-54.20", "Mercadona"),
            (end - timedelta(days=1), "-18.50", "Cinema Paradise"),
            (end - timedelta(days=1), "-13.75", "Corner Pizza"),
            (end, "35.00", "Friend paid me back")]
    return "Date,Amount,Description\n" + "".join(f"{d},{a},{t}\n" for d, a, t in rows)


def _growth(fund: str, months: int) -> float:
    return {"Global Equity ETF (Acc)": 1 + 0.0045 * months, "Euro Bond Fund": 1 - 0.0012 * months,
            "Physical Gold ETC": 1 + 0.007 * months}[fund]


def fund_values(df: pd.DataFrame) -> dict:
    """A valuation every six months: what was paid in, grown a little."""
    buys = df[df["Category"] == "Investments"].assign(Month=df["Date"].str[:7])
    months = sorted(df["Date"].str[:7].unique())
    out = {}
    for i in sorted({*range(len(months) - 1, 5, -6)}):
        values = {}
        for fund, f in FUNDS.items():
            mine = buys[buys["Description"].str.upper().str.contains(f["keywords"][0], regex=False)
                        & (buys["Month"] <= months[i])]
            paid = -mine["Amount"].sum()
            if paid > 0:
                values[fund] = round(paid * _growth(fund, i / 2), 2)
        out[months[i]] = values
    return out


def build(folder: Path, today: date | None = None) -> Path:
    """Fill `folder` with the made-up household. Refuses a folder with anything in it."""
    from . import storage

    folder = Path(folder)
    data = folder / "data"
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"{folder} is not empty")
    data.mkdir(parents=True)

    df = transactions(today)
    end = date.fromisoformat(df["Date"].max())
    storage._write_excel(df.sort_values("Date", ascending=False).reset_index(drop=True),
                         folder / "gastos_global.xlsx")

    def balance(source, day):
        mine = df[(df["Source"] == source) & (df["Date"] <= day.isoformat())]
        return round(float(mine["Amount"].sum()), 2)

    earlier = end - timedelta(days=60)
    files = {
        "private_data.json": {"funds": FUNDS, "merchants": {"corner pizza": "Dining & Food"},
                              "grocery_keywords": {}},
        "fund_values.json": fund_values(df),
        "bank_balances.json": {
            # One of the two identical metro fares is a mistake, and the bank knows.
            MAIN: {earlier.isoformat(): balance(MAIN, earlier),
                   end.isoformat(): round(balance(MAIN, end) + 2.5, 2)},
            SAVINGS: {end.isoformat(): balance(SAVINGS, end)}},
    }
    for name, content in files.items():
        (data / name).write_text(json.dumps(content, indent=2), encoding="utf-8")
    (folder / SAMPLE_NAME).write_text(sample_export(today), encoding="utf-8")
    return folder
