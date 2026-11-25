"""
Reading fund values from a broker statement. The texts below copy the layout
pdftotext gives for MyInvestor's two documents, with made-up names and figures.
"""

import unittest
from datetime import date

from finance import broker_statement as B

CERTIFICATE = """\
                                            CERTIFICA

Que a fecha 3 de marzo de 2027, los siguientes intervinientes figuran en la cuenta indicada

                                           Precio     Fecha      Valor de                Contra-valor
  Producto · Mercado      Div   Títulos                                     Plus Minus
                                          mercado     cotiza.    mercado                    EUR

  LU0000000001 · FEX
  ALPHA WORLD INDEX       EUR 3,1398      618,56    03/03/2027   1.942,15     -42,30      1.942,15
  ACC EUR

  IE0000000002 · FEX
  BETA BONDS              EUR   61,52     12,004    03/03/2027   738,49       88,49        738,49
  DIS EUR

  TOTAL FONDOS INTERNACIONALES PLUSV/MINUS EUR                                            2.680,64
"""

STATEMENT = """\
                                                         FECHA: 4 de Marzo de 2027 - 15:37
Posiciones
                                                         Precio medio   Valor de       Valor de
Código         Nombre                 Divisa   Títulos
                                                         posicion       mercado        mercado EUR
               ALPHA WORLD INDEX
LU0000000001                           EUR     5.79374                  2.066,3400 €   2.066,3400 €
               ACC EUR
               GAMMA UNKNOWN FUND
IE0000000003                           EUR     4.30788                  12,5000 €      12,5000 €
               EUR
Tarjetas
"""

NET_WORTH = """\
EXTRACTO DEL PATRIMONIO NETO
a 05.03.2027

UNIDADES / NOMINAL   NOMBRE DEL VALOR                                PRECIO POR UNIDAD        VALOR EN EUR

0,077039 unidades Delta World USD (Acc)                              122,62                           9,45
                  ISIN: IE0000000004                                 05.03.2027
                  Cuenta de valores en Alemania

16,294868            Gold Thing USD (Acc)                            61,44                        1.001,16
unidades             ISIN: IE0000000005                              05.03.2027

                     NÚMERO DE POSICIONES: 2                                                 1.010,61 EUR
"""

QUARTERLY = """\
                                                     ESTADO DE POSICIÓN TRIMESTRAL
BBVA EXAMPLE AHORRO CP, FI                                              CUENTA PARTÍCIPE: 0000
   FECHA             CONCEPTO              NUMERO DE PARTICIPACIONES   VALOR DE LA PARTICIPACION   IMPORTE EUROS
 30-06-2027 SALDO ANTERIOR                          14,3104417               945,218750          13.526,50
            REVALORIZACION                                                                            25,80
 30-09-2027 TOTAL .....................             14,3104417               947,022110          13.552,30
"""

POSITION = """\
                                                        Estado de posición    30/06/2027
0182-0000-0000 BBVA EXAMPLE AHORRO CP, FI                                 VP a 30/06/2027:       945,218750
Cuenta: 0000 2.025                          14,310441             13.330,09             13.526,50            196,41    BBVA
Posición Total                              14,310441             13.330,09             13.526,50            196,41
"""


def detect(desc, source=None):
    if "ALPHA WORLD" in desc.upper():
        return "Alpha World", source
    if "BETA BONDS" in desc.upper():
        return "Beta Bonds", source
    return "Other Investment", "Unknown"


class CertificateTests(unittest.TestCase):
    def test_reads_every_position_with_value_and_gain(self):
        r = B.parse_text(CERTIFICATE)
        self.assertEqual(r["kind"], "certificate")
        self.assertEqual(r["date"], date(2027, 3, 3))
        self.assertEqual([(p["isin"], p["name"], p["value"], p["gain"]) for p in r["positions"]], [
            ("LU0000000001", "ALPHA WORLD INDEX ACC EUR", 1942.15, -42.30),
            ("IE0000000002", "BETA BONDS DIS EUR", 738.49, 88.49),
        ])


class StatementTests(unittest.TestCase):
    def test_name_wrapped_around_the_isin_line(self):
        r = B.parse_text(STATEMENT)
        self.assertEqual(r["kind"], "statement")
        self.assertEqual(r["date"], date(2027, 3, 4))
        self.assertEqual([(p["name"], p["value"]) for p in r["positions"]],
                         [("ALPHA WORLD INDEX ACC EUR", 2066.34), ("GAMMA UNKNOWN FUND EUR", 12.5)])

    def test_unknown_funds_are_reported_not_guessed(self):
        values, unmatched, _ = B.match_funds(B.parse_text(STATEMENT)["positions"], detect, {},
                                             "MyInvestor")
        self.assertEqual(values, {"Alpha World": 2066.34})
        self.assertEqual([p["isin"] for p in unmatched], ["IE0000000003"])


class NetWorthTests(unittest.TestCase):
    def test_trade_republic_positions(self):
        r = B.parse_text(NET_WORTH)
        self.assertEqual((r["kind"], r["broker"], r["date"]), ("net worth", "Trade Republic", date(2027, 3, 5)))
        self.assertEqual([(p["isin"], p["name"], p["value"]) for p in r["positions"]], [
            ("IE0000000004", "Delta World USD (Acc)", 9.45),
            ("IE0000000005", "Gold Thing USD (Acc)", 1001.16),
        ])


class BbvaTests(unittest.TestCase):
    def test_quarterly_statement_takes_the_closing_total(self):
        r = B.parse_text(QUARTERLY)
        self.assertEqual((r["broker"], r["date"]), ("BBVA", date(2027, 9, 30)))
        self.assertEqual([(p["name"], p["value"]) for p in r["positions"]],
                         [("BBVA EXAMPLE AHORRO CP, FI", 13552.30)])

    def test_position_statement_value_and_gain(self):
        p = B.parse_text(POSITION)["positions"][0]
        self.assertEqual((p["value"], p["gain"], p["paid"]), (13526.50, 196.41, 13330.09))

    def test_no_isin_learns_nothing(self):
        bbva = lambda desc, source=None: ("BBVA Fund", "BBVA")
        values, _, learn = B.match_funds(B.parse_text(QUARTERLY)["positions"], bbva, {}, "BBVA")
        self.assertEqual((values, learn), ({"BBVA Fund": 13552.30}, {}))


class YearEndTests(unittest.TestCase):
    def test_wealth_tax_note_gives_the_31_december_value(self):
        text = """\
                                       INFORMACIÓN ANUAL DE SU FONDO DE INVERSIÓN PARA
                                       LA DECLARACIÓN DEL IMPUESTO SOBRE EL PATRIMONIO
                         BBVA EXAMPLE AHORRO CP, FI                         N.I.F.   V00000000
     AÑO IMPOSITIVO:                  2.027                        CUENTA NÚMERO.:     0000
                 NUMERO DE PARTICIPACIONES.....................................        14,3104417
                 VALOR LIQUIDATIVO AL 31-12 ...................................        938,739462
                 VALORACION PATRIMONIAL     ...................................         13.433,78
"""
        r = B.parse_text(text)
        self.assertEqual((r["kind"], r["date"]), ("year end", date(2027, 12, 31)))
        self.assertEqual([(p["name"], p["value"]) for p in r["positions"]],
                         [("BBVA EXAMPLE AHORRO CP, FI", 13433.78)])


class MatchingTests(unittest.TestCase):
    def test_isin_wins_over_name_and_a_new_name_is_learned(self):
        # the fund was renamed: its old keywords miss, its ISIN still matches
        pos = [dict(isin="LU0000000001", name="ALPHA SCREENED ACC", value=10.0, gain=None)]
        values, unmatched, learn = B.match_funds(pos, detect, {"LU0000000001": "Alpha World"}, "X")
        self.assertEqual((values, unmatched), ({"Alpha World": 10.0}, []))
        self.assertEqual(learn, {"Alpha World": {"isins": [], "keywords": ["ALPHA SCREENED ACC"]}})

    def test_isin_of_a_fund_found_by_name_is_learned(self):
        pos = [dict(isin="LU0000000001", name="ALPHA WORLD INDEX", value=10.0, gain=None)]
        _, _, learn = B.match_funds(pos, detect, {}, "X")
        self.assertEqual(learn, {"Alpha World": {"isins": ["LU0000000001"], "keywords": []}})

    def test_other_documents_are_refused(self):
        with self.assertRaises(ValueError):
            B.parse_text("Some other bank letter")


class AmountTests(unittest.TestCase):
    def test_spanish_number_format(self):
        self.assertEqual(B.euros("12.345,67"), 12345.67)
        self.assertEqual(B.euros("-0,5"), -0.5)


if __name__ == "__main__":
    unittest.main()
