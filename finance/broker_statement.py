"""
broker_statement.py — Fund values read from a broker's positions statement.

The valuation snapshot (valuation.py) is the one figure Finanzas has to ask
for. A broker already prints it: MyInvestor's "Certificado de posiciones" and
its account statement ("Extracto") both list every fund with its ISIN and
market value on a given date. Reading that PDF saves typing the numbers in;
nothing here saves anything, the Investments tab shows the values for review
first.

These layouts are understood:

    certificate  "CERTIFICA ... a fecha 24 de noviembre de 2026", one block
                 per fund: "ISIN · market", name, then currency + units,
                 price, price date, value, gain, value in EUR
    statement    "FECHA: 25 de Noviembre de 2026", a Posiciones table with
                 the name wrapped above and below the ISIN line
    net worth    Trade Republic's "Extracto del patrimonio neto a 25.11.2026":
                 units, name, price and value on one line, "ISIN: ..." below
    quarterly    BBVA Asset Management's "Estado de posición trimestral": the
                 fund name on top, "30-09-2026 TOTAL ... <value>" at the end
    position     BBVA's "Estado de posición 30/06/2026": "Posición Total
                 <units> <paid in> <value> <gain>"
    year end     BBVA's yearly wealth-tax note for a fund ("Impuesto sobre el
                 Patrimonio"): "VALORACION PATRIMONIAL ... <value>" at 31-12
BBVA's documents carry no ISIN, so their fund is matched by name, and the BBVA
source falls back to the BBVA fund as its contributions do.

The text comes from pdftotext (poppler), which is already on most Linux
systems; the uploaded file is only written to a temporary file while it runs.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from datetime import date

ISIN = re.compile(r"(?<![A-Z0-9])([A-Z]{2}[A-Z0-9]{9}\d)(?![A-Z0-9])")
AMOUNT = re.compile(r"-?\d{1,3}(?:\.\d{3})*,\d+")
MONTHS = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
SPANISH_DATE = re.compile(r"(\d{1,2}) de ([a-záéíóú]+) de (\d{4})", re.IGNORECASE)


def euros(text: str) -> float:
    """"1.942,15" -> 1942.15"""
    return float(text.replace(".", "").replace(",", "."))


def _spanish_date(text: str) -> date | None:
    m = SPANISH_DATE.search(text)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))


def _pdftotext(data: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        try:
            out = subprocess.run(["pdftotext", "-layout", f.name, "-"],
                                 capture_output=True, check=True, timeout=30)
        except FileNotFoundError:
            raise ValueError("Reading statements needs pdftotext. Run in a terminal:  "
                             "sudo apt install poppler-utils")
        except subprocess.CalledProcessError:
            raise ValueError("This file could not be read as a PDF.")
    return out.stdout.decode("utf-8", errors="replace")


def _certificate(layout: str) -> list[dict]:
    """Positions from the certificate, read with -layout: the ISIN line, then
    the name with the figures on its first line ("... EUR <units> <price>
    <date> <value> <gain> <value in EUR>") and any rest of the name below."""
    lines = layout.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = ISIN.match(line.strip())
        if not m or "·" not in line:
            continue
        name, figures = [], None
        for l in lines[i + 1:]:
            l = l.strip()
            if not l or ISIN.match(l) or l.upper().startswith("TOTAL"):
                if figures or not l and name:
                    break
                continue
            d = re.search(r"\d{2}/\d{2}/\d{4}", l)
            if d and figures is None:
                figures = [euros(x) for x in AMOUNT.findall(l[d.end():])]
                l = re.split(r"\s{2,}[A-Z]{3}\s", l)[0] if re.search(r"\s{2,}[A-Z]{3}\s", l) else ""
            if l:
                name.append(l)
        # value, gain, value in EUR follow the price date
        if figures and len(figures) >= 3:
            out.append(dict(isin=m.group(1), name=" ".join(name), value=figures[-1], gain=figures[-2]))
    return out


def _statement(layout: str) -> list[dict]:
    """Positions from the account statement's table, read with -layout."""
    lines = layout.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == "Posiciones"), None)
    if start is None:
        return []
    is_text = lambda l: l.strip() and not ISIN.search(l) and not AMOUNT.search(l)
    out = []
    for i in range(start, len(lines)):
        m = ISIN.match(lines[i].strip())
        if not m:
            continue
        amounts = re.findall(r"(\d{1,3}(?:\.\d{3})*,\d+) €", lines[i])
        if not amounts:
            continue
        above = lines[i - 1].strip() if is_text(lines[i - 1]) and not lines[i - 1].lstrip().startswith("Código") else ""
        below = lines[i + 1].strip() if i + 1 < len(lines) and is_text(lines[i + 1]) else ""
        out.append(dict(isin=m.group(1), name=" ".join(p for p in (above, below) if p),
                        value=euros(amounts[-1]), gain=None))
    return out


def _net_worth(layout: str) -> list[dict]:
    """Positions from Trade Republic's net worth statement."""
    lines = layout.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = re.search(r"ISIN:\s*" + ISIN.pattern, line)
        if not m:
            continue
        # the figures line is the last one above with an amount in it
        above = next((l for l in reversed(lines[max(0, i - 2):i]) if AMOUNT.search(l)), None)
        if above is None:
            continue
        text = re.sub(r"^\s*[\d.,]+\s*(unidades)?\s*", "", above)
        out.append(dict(isin=m.group(1), name=re.split(r"\s{2,}", text.strip())[0],
                        value=euros(AMOUNT.findall(above)[-1]), gain=None))
    return out


def _bbva_name(lines: list[str]) -> str:
    return next((m.group(1) for l in lines
                 if (m := re.search(r"(BBVA [A-Z0-9 ,.]+?,\s*FI)\b", l))), "BBVA fund")


def parse_text(layout: str) -> dict:
    """{"kind", "broker", "date", "positions": [{isin, name, value, gain}]} from a
    statement's pdftotext -layout text. Raises ValueError when it is neither
    layout."""
    if "EXTRACTO DEL PATRIMONIO NETO" in layout:
        positions = _net_worth(layout)
        m = re.search(r"PATRIMONIO NETO\s+a (\d{2})\.(\d{2})\.(\d{4})", layout)
        when = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
        kind, broker = "net worth", "Trade Republic"
    elif "IMPUESTO SOBRE EL PATRIMONIO" in layout and "VALORACION PATRIMONIAL" in layout:
        year = re.search(r"AÑO IMPOSITIVO:\s*(\d)\.?(\d{3})", layout)
        when = date(int(year.group(1) + year.group(2)), 12, 31) if year else None
        value = AMOUNT.findall(re.search(r"VALORACION PATRIMONIAL.*", layout).group(0))
        positions = [dict(isin="", name=_bbva_name(layout.splitlines()), value=euros(value[-1]),
                          gain=None)] if value else []
        kind, broker = "year end", "BBVA"
    elif "ESTADO DE POSICIÓN TRIMESTRAL" in layout:
        m = re.search(r"(\d{2})-(\d{2})-(\d{4}) TOTAL\b.*", layout)
        when = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
        amounts = AMOUNT.findall(m.group(0)) if m else []
        positions = [dict(isin="", name=_bbva_name(layout.splitlines()), value=euros(amounts[-1]),
                          gain=None)] if amounts else []
        kind, broker = "quarterly", "BBVA"
    elif "Estado de posición" in layout and "Posición Total" in layout:
        m = re.search(r"Estado de posición\s+(\d{2})/(\d{2})/(\d{4})", layout)
        when = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
        total = re.search(r"Posición Total.*", layout).group(0)
        amounts = [euros(a) for a in AMOUNT.findall(total)]
        # units, paid in, value, gain
        positions = [dict(isin="", name=_bbva_name(layout.splitlines()), value=amounts[2],
                          gain=amounts[3], paid=amounts[1])] if len(amounts) >= 4 else []
        kind, broker = "position", "BBVA"
    elif "CERTIFICA" in layout and "a fecha" in layout:
        positions = _certificate(layout)
        when = _spanish_date(layout[layout.index("a fecha"):])
        kind, broker = "certificate", "MyInvestor"
    elif "Posiciones" in layout:
        positions = _statement(layout)
        m = re.search(r"FECHA:\s*(.+)", layout)
        when = _spanish_date(m.group(1)) if m else None
        kind, broker = "statement", "MyInvestor"
    else:
        raise ValueError("This doesn't look like a MyInvestor, Trade Republic or BBVA positions statement.")
    if not positions:
        raise ValueError("No fund positions were found in this statement.")
    if when is None:
        raise ValueError("The statement's date could not be read.")
    return dict(kind=kind, broker=broker, date=when, positions=positions)


def parse_statement(data: bytes) -> dict:
    return parse_text(_pdftotext(data))


def match_funds(positions: list[dict], detect, isins: dict, source: str) -> tuple[dict, list, dict]:
    """({fund name: value}, [positions that match no fund], {fund: {"isins",
    "keywords"}} worth remembering).

    A position is matched by its ISIN first (`isins` is {ISIN: fund}), then by
    its name with `detect` (processor._detect_investment_fund), the keywords
    that name a fund's contributions. What one route found and the other
    didn't is returned to be learned: the ISIN of a fund matched by name, the
    new name of a fund matched by ISIN (a rename). Two lines for one fund are
    added together."""
    values, unmatched, learn = {}, [], {}
    for p in positions:
        by_isin = isins.get(p["isin"]) if p["isin"] else None
        by_name, _ = detect(p["name"], source)
        by_name = None if by_name == "Other Investment" else by_name
        fund = by_isin or by_name
        if fund is None:
            unmatched.append(p)
            continue
        values[fund] = round(values.get(fund, 0.0) + p["value"], 2)
        if by_isin is None and p["isin"]:
            learn.setdefault(fund, {"isins": [], "keywords": []})["isins"].append(p["isin"])
        elif by_isin and by_name != by_isin and p["name"]:
            learn.setdefault(fund, {"isins": [], "keywords": []})["keywords"].append(p["name"].upper())
    return values, unmatched, learn
