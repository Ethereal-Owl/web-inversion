"""Genera datos FICTICIOS con el mismo formato que la web, para probar la interfaz sin conexión.
Uso: python tests/make_demo.py <carpeta_salida>
"""
import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_data as bd  # noqa: E402
import technical as tech  # noqa: E402
from test_extract import dur, inst  # noqa: E402

out = Path(sys.argv[1])
(out / "c").mkdir(parents=True, exist_ok=True)
(out / "investors").mkdir(parents=True, exist_ok=True)
random.seed(1)


def fake_company(seed, rev0, g, margin, ccy="USD"):
    random.seed(seed)
    tags = {}
    def add(tag, entries, unit=ccy, tax="us-gaap"):
        tags.setdefault(tax, {}).setdefault(tag, {"units": {}})["units"][unit] = entries
    rev, years = rev0, range(2012, 2025)
    R, OP, NI, CFO, CAP, EPS, SH, DNA, TAX, PRE, DIV, A, EQ, CL, CA, CASH, LTD, INT, GP, SBC = ([] for _ in range(20))
    shares = 1000e6
    for y in years:
        rev *= 1 + g + random.uniform(-0.04, 0.04)
        op = rev * (margin + random.uniform(-0.02, 0.02))
        ni = op * 0.78
        shares *= 0.985
        s, e = f"{y}-01-01", f"{y}-12-31"
        R.append(dur(rev, s, e)); OP.append(dur(op, s, e)); NI.append(dur(ni, s, e)); GP.append(dur(rev * 0.55, s, e))
        CFO.append(dur(ni * 1.2, s, e)); CAP.append(dur(rev * 0.04, s, e)); DNA.append(dur(rev * 0.03, s, e))
        PRE.append(dur(op * 0.98, s, e)); TAX.append(dur(op * 0.2, s, e)); DIV.append(dur(ni * 0.35, s, e))
        INT.append(dur(rev * 0.005, s, e)); SBC.append(dur(rev * 0.01, s, e))
        EPS.append(dur(round(ni / shares, 2), s, e)); SH.append(dur(shares, s, e))
        A.append(inst(rev * 1.3, e)); EQ.append(inst(rev * 0.6, e)); CL.append(inst(rev * 0.25, e)); CA.append(inst(rev * 0.5, e))
        CASH.append(inst(rev * 0.15, e)); LTD.append(inst(rev * 0.3, e))
    # 3 trimestres de 2025
    R += [dur(rev * 0.8, "2025-01-01", "2025-09-30", "10-Q", "2025-11-01"), dur(rev * 0.74, "2024-01-01", "2024-09-30", "10-Q", "2025-11-01")]
    for tag, en in [("Revenues", R), ("OperatingIncomeLoss", OP), ("NetIncomeLoss", NI), ("GrossProfit", GP),
                    ("NetCashProvidedByUsedInOperatingActivities", CFO), ("PaymentsToAcquirePropertyPlantAndEquipment", CAP),
                    ("DepreciationDepletionAndAmortization", DNA), ("IncomeTaxExpenseBenefit", TAX), ("PaymentsOfDividends", DIV),
                    ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", PRE),
                    ("InterestExpense", INT), ("ShareBasedCompensation", SBC),
                    ("Assets", A), ("StockholdersEquity", EQ), ("LiabilitiesCurrent", CL), ("AssetsCurrent", CA),
                    ("CashAndCashEquivalentsAtCarryingValue", CASH), ("LongTermDebtNoncurrent", LTD)]:
        add(tag, en)
    add("EarningsPerShareDiluted", EPS, f"{ccy}/shares")
    add("WeightedAverageNumberOfDilutedSharesOutstanding", SH, "shares")
    add("EntityCommonStockSharesOutstanding", [{"end": "2025-10-15", "val": shares, "filed": "2025-11-01"}], "shares", "dei")
    f = bd.extract_company({"facts": tags})
    eps = f["annual"]["epsDiluted"][-1]
    hist, p = [], eps * 22
    for i in range(120):
        y, m = 2015 + i // 12, i % 12 + 1
        hist.append([f"{y}-{m:02d}", round(p * (0.4 + 0.6 * i / 119) * (1 + 0.05 * math.sin(i / 4)), 2)])
    price = {"price": hist[-1][1], "currency": "USD", "date": "2025-11-21", "history": hist, "source": "demo"}
    return f, price


companies = [("DEMO", "Empresa Ejemplo de Calidad (FICTICIA)", 1, 20e9, 0.08, 0.25),
             ("LENTA", "Industrial Lenta (FICTICIA)", 2, 50e9, 0.02, 0.08),
             ("EURO", "Europea en Euros (FICTICIA)", 3, 10e9, 0.05, 0.15)]


def fake_daily(seed, n, drift, vol, start=100.0):
    rnd = random.Random(seed)
    c = [start]
    for _ in range(n - 1):
        c.append(c[-1] * (1 + drift + rnd.gauss(0, vol)))
    d0 = dt.date.today() - dt.timedelta(days=int(n * 1.45))
    days = [d for d in (d0 + dt.timedelta(days=i) for i in range(int(n * 1.6))) if d.weekday() < 5][:n]
    return {"d": [x.isoformat() for x in days], "o": c, "h": [x * (1 + abs(rnd.gauss(0, vol / 2))) for x in c],
            "l": [x * (1 - abs(rnd.gauss(0, vol / 2))) for x in c], "c": c, "v": [1] * n}


DRIFT = {"DEMO": (0.004, 0.012), "LENTA": (-0.003, 0.012), "EURO": (0.0, 0.015)}
index, screener = [], []
for t, n, seed, r0, g, m in companies:
    ccy = "EUR" if t == "EURO" else "USD"
    f, px = fake_company(seed, r0, g, m, ccy)
    holders = [{"cik": 1, "manager": "Inversor Ficticio A", "weight": 0.12, "value": 5e9, "shares": 2e7, "chg": "new", "period": "2025-09-30"}] if t == "DEMO" else []
    insiders = None
    ago = lambda n: (dt.date.today() - dt.timedelta(days=n)).isoformat()
    if t == "DEMO":
        insiders = {"owners": [{"n": "PEREZ ANA (FICTICIA)", "r": "Chief Executive Officer, Consejero", "s": 3.2e6, "sd": 2.9e6, "d": ago(10), "cl": 1},
                               {"n": "GOMEZ LUIS (FICTICIO)", "r": "Chief Financial Officer", "s": 410000, "sd": 410000, "d": ago(50), "cl": 1},
                               {"n": "RUIZ MARTA (FICTICIA)", "r": "Consejero", "s": 52000, "sd": 52000, "d": ago(100), "cl": 1}],
                    "tx": [{"d": ago(12), "n": "PEREZ ANA (FICTICIA)", "r": "Chief Executive Officer, Consejero", "c": "S", "s": 50000, "p": px["price"], "a": "D", "o": 2.9e6, "i": 0, "pl": 1},
                           {"d": ago(51), "n": "GOMEZ LUIS (FICTICIO)", "r": "Chief Financial Officer", "c": "F", "s": 3000, "p": px["price"] * 0.95, "a": "D", "o": 410000, "i": 0, "pl": 0},
                           {"d": ago(101), "n": "RUIZ MARTA (FICTICIA)", "r": "Consejero", "c": "P", "s": 4000, "p": px["price"] * 0.9, "a": "A", "o": 52000, "i": 0, "pl": 0},
                           {"d": ago(270), "n": "GOMEZ LUIS (FICTICIO)", "r": "Chief Financial Officer", "c": "A", "s": 20000, "p": None, "a": "A", "o": 413000, "i": 0, "pl": 0}],
                    "lastFiled": ago(10), "nTx": 4, "nPS": 2}
    fx = 1.08 if ccy == "EUR" else 1
    tc = tech.tech_summary(fake_daily(seed, 252, *DRIFT[t], start=px["price"] * 0.8))
    doc = {"ticker": t, "name": n, "cik": seed, "exchange": "NYSE", "sector": "Sector ficticio", "country": "", "web": "",
           **f, "price": px, "tech": tc, "fxUSD": fx, "holders": holders, "insiders": insiders}
    (out / "c" / f"{t}.json").write_text(json.dumps(doc))
    index.append([t, n, "NYSE"])
    screener.append({"t": t, "n": n, "s": "Sector ficticio", "c": ccy, "p": px["price"], **bd.summary_metrics(f, px, fx), "h": len(holders),
                     "rsi": tc["rsi"], "adx": tc["adx"]})
(out / "index.json").write_text(json.dumps(index))
(out / "screener.json").write_text(json.dumps(screener))
(out / "meta.json").write_text(json.dumps({"updated": "DEMO (datos ficticios)", "companies": 3, "withPrice": 3}))
S = {k: fake_daily(10 + i, 504, dr, vo, st) for i, (k, dr, vo, st) in enumerate(
    [("spx", 0.0006, 0.009, 6000), ("vix", 0, 0.05, 17), ("spy", 0.0006, 0.009, 600), ("tlt", 0, 0.008, 90), ("hyg", 0.0002, 0.004, 78), ("ief", 0, 0.004, 95)])}
S["vix"]["c"] = [min(45, max(10, x)) for x in S["vix"]["c"]]
fg = tech.own_fear_greed(S["spx"], S["vix"], S["spy"], S["tlt"], S["hyg"], S["ief"], breadth=58.3, strength=(120, 45))
v, sp = S["vix"], S["spx"]
market = {"updated": "DEMO (datos ficticios)", "universe": 2400,
          "vix": {"date": v["d"][-1], "value": round(v["c"][-1], 2), "prev": round(v["c"][-2], 2), "ma50": round(tech.sma(v["c"], 50)[-1], 2),
                  "hi1y": round(max(v["c"][-252:]), 2), "lo1y": round(min(v["c"][-252:]), 2), "history": [[d, round(c, 2)] for d, c in zip(v["d"][-260:], v["c"][-260:])]},
          "spx": {"date": sp["d"][-1], "value": round(sp["c"][-1], 2), "prev": round(sp["c"][-2], 2), "ma200": round(tech.sma(sp["c"], 200)[-1], 2),
                  "rsi": round(tech.rsi(sp["c"])[-1], 1), "history": [[d, round(c, 2)] for d, c in zip(sp["d"][-260:], sp["c"][-260:])]},
          "fg": fg,
          "cnn": {"score": 62.0, "rating": "greed", "date": v["d"][-1], "prev": 60.1, "w1": 55.4, "m1": 41.2, "y1": 70.3,
                  "history": [[d, round(50 + 30 * math.sin(i / 25), 1)] for i, d in enumerate(v["d"][-260:])]}}
(out / "market.json").write_text(json.dumps(market))

q = lambda period, hs, sold=None: {"period": period, "filed": period[:8] + "14", "total": sum(h["value"] for h in hs), "holdings": hs, **({"soldOut": sold} if sold is not None else {})}
h1 = [{"cusip": "X1", "name": "EMPRESA EJEMPLO", "cls": "COM", "value": 5e9, "shares": 2e7, "ticker": "DEMO", "weight": 0.5, "chg": "new"},
      {"cusip": "X2", "name": "INDUSTRIAL LENTA", "cls": "COM", "value": 3e9, "shares": 1e7, "ticker": "LENTA", "weight": 0.3, "chg": 0.25},
      {"cusip": "X3", "name": "SIN TICKER CORP", "cls": "COM", "value": 2e9, "shares": 5e6, "ticker": None, "weight": 0.2, "chg": -0.4}]
h0 = [{"cusip": "X2", "name": "INDUSTRIAL LENTA", "cls": "COM", "value": 2e9, "shares": 8e6, "ticker": "LENTA", "weight": 0.4, "chg": None},
      {"cusip": "X3", "name": "SIN TICKER CORP", "cls": "COM", "value": 3e9, "shares": 8.3e6, "ticker": None, "weight": 0.6, "chg": None}]
inv = {"cik": 1, "manager": "Inversor Ficticio A", "style": "Demo", "fund": "FICTICIO CAPITAL LLC",
       "quarters": [q("2025-09-30", h1, [{"cusip": "X9", "name": "VENDIDA INC", "ticker": None, "prevShares": 1, "prevValue": 1}]), q("2025-06-30", h0)]}
(out / "investors" / "1.json").write_text(json.dumps(inv))
(out / "investors" / "index.json").write_text(json.dumps([{"cik": 1, "manager": "Inversor Ficticio A", "fund": "FICTICIO CAPITAL LLC", "style": "Demo",
                                                          "period": "2025-09-30", "total": 1e10, "positions": 3, "top": ["DEMO", "LENTA"]}]))
print("demo ok", out)

# Selecciones mensuales con un universo ficticio (las mismas empresas que en tests/test_picks.py)
import picks as pk  # noqa: E402
import test_picks as tp  # noqa: E402
pout, _ = pk.build(tp.universe(), tp.bench(), None, today=dt.date.today().isoformat())
(out / "picks.json").write_text(json.dumps(pout))
