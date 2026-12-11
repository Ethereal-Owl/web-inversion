"""Pruebas de las selecciones mensuales (scripts/picks.py) con datos ficticios."""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import picks as P  # noqa: E402


def months(a, b):
    out, m = [], a
    while m <= b:
        out.append(m)
        m = P.add_months(m, 1)
    return out


MS = months("2015-12", "2026-12")


def fake(i, quality, rnd):
    """Empresa ficticia: 'quality' sube márgenes, crecimiento y rentabilidad bursátil."""
    years = [f"{y}-12-31" for y in range(2012, 2026)]
    rev, ann = 1e9 * (1 + rnd.random() * 20), {k: [] for k in ("revenue", "operatingIncome", "cfo", "capex", "totalAssets",
                                                                  "currentLiabilities", "grossProfit", "cash", "ltDebtNoncurrent",
                                                                  "interestExpense", "dna")}
    for _ in years:
        rev *= 1 + 0.02 + 0.08 * quality + rnd.gauss(0, 0.03)
        ebit = rev * (0.05 + 0.25 * quality)
        ann["revenue"].append(rev)
        ann["operatingIncome"].append(ebit)
        ann["cfo"].append(ebit * 1.1)
        ann["capex"].append(rev * 0.04)
        ann["totalAssets"].append(rev * 1.2)
        ann["currentLiabilities"].append(rev * 0.3)
        ann["grossProfit"].append(rev * (0.3 + 0.3 * quality))
        ann["cash"].append(rev * 0.1)
        ann["ltDebtNoncurrent"].append(rev * (0.6 - 0.5 * quality))
        ann["interestExpense"].append(rev * 0.02)
        ann["dna"].append(rev * 0.03)
    p, hist = 50.0, []
    for m in MS:
        p *= 1 + 0.004 + 0.008 * quality + rnd.gauss(0, 0.05)
        hist.append([m, round(p, 4)])
    shares = 1e8 * (1 + rnd.random() * 30)
    return {"t": f"T{i:03d}", "n": f"Empresa {i}", "s": f"Sector {i % 12}", "fx": 1.0, "years": years, "annual": ann,
            "shares": shares, "hist": hist, "price": hist[-1][1]}


def universe(n=700, seed=3):
    rnd = random.Random(seed)
    return [fake(i, rnd.random(), rnd) for i in range(n)]


def bench():
    p, out = 100.0, []
    for m in MS:
        p *= 1.008
        out.append([m, p])
    return {"SPY": out, "IJH": out}


def test_rank_pct():
    r = P.rank_pct([3, None, 1, 2, 2])
    assert r[1] is None and r[2] == 0 and r[0] == 1 and r[3] == r[4] == 0.5, r
    r = P.rank_pct([3, 1, 2], lower_better=True)
    assert r == [0, 1, 0.5], r


def test_build_and_sector_cap():
    cs = universe()
    out, scores = P.build(cs, bench(), None, today="2026-12-11")
    g = out["strategies"]["grandes"]
    assert len(g["picks"]) == 20
    sec = {}
    for x in g["picks"]:
        sec[x["s"]] = sec.get(x["s"], 0) + 1
    assert max(sec.values()) <= 3, sec
    assert g["universe"] == 500
    # las elegidas deben ser de mejor «calidad» oculta que la media
    st = g["backtest"]["stats"]
    assert st["months"] >= 100, st
    assert st["cagr"] > st["univ"], st         # el modelo capta el factor que mueve los precios ficticios
    assert all(0 <= v <= 100 for x in g["picks"] for v in x["p"].values())
    assert scores and all(0 <= s["score"] <= 100 for s in scores.values())
    assert g["live"][-1]["month"] == "2026-12" and len(g["live"]) == 1


def test_no_lookahead():
    """Un informe anual con cierre 2020-12-31 no se puede usar antes de mayo de 2021."""
    c = P.prepare(universe(1)[0])
    assert c["years"][P.year_index(c, P.month_end("2021-03"))] == "2019-12-31"
    assert c["years"][P.year_index(c, P.month_end("2021-05"))] == "2020-12-31"


def test_live_freezes_within_month_and_rolls():
    cs = universe()
    out1, _ = P.build(cs, bench(), None, today="2026-11-05")
    l1 = out1["strategies"]["grandes"]["live"]
    # mismo mes, precios distintos: la lista no cambia
    for c in cs:
        c["price"] *= 1.05
    out2, _ = P.build(cs, bench(), out1, today="2026-11-20")
    assert out2["strategies"]["grandes"]["live"] == l1
    # mes nuevo: se cierra la anterior con los precios de hoy y se abre otra
    out3, _ = P.build(cs, bench(), out2, today="2026-12-02")
    l3 = out3["strategies"]["grandes"]["live"]
    assert len(l3) == 2 and l3[0]["exitDate"] == "2026-12-02" and "exit" in l3[0]
    perf = out3["strategies"]["grandes"]["livePerf"]
    assert abs(perf["months"][0]["r"] - (0.05 - P.COST * 2)) < 1e-3, perf
    assert perf["months"][1]["open"] is True
    # con otra versión del modelo, el historial empieza de nuevo
    out3["model"] = -1
    out4, _ = P.build(cs, bench(), out3, today="2026-12-05")
    assert len(out4["strategies"]["grandes"]["live"]) == 1


def test_excluded_sectors():
    assert P.excluded_sector("National Commercial Banks")
    assert P.excluded_sector("Fire, Marine & Casualty Insurance")
    assert P.excluded_sector("Real Estate Investment Trusts")
    assert not P.excluded_sector("Semiconductors & Related Devices")


def test_bad_price_jump_ignored():
    """Un precio erróneo (×100 un mes) no debe disparar la rentabilidad del universo."""
    cs = universe()
    out0, _ = P.build(cs, bench(), None, today="2026-12-11")
    u0 = out0["strategies"]["grandes"]["backtest"]["stats"]["univ"]
    for c in cs[:30]:
        c["hist"] = [[m, p * (100 if m == "2020-06" else 1)] for m, p in c["hist"]]
    out1, _ = P.build(cs, bench(), None, today="2026-12-11")
    u1 = out1["strategies"]["grandes"]["backtest"]["stats"]["univ"]
    assert abs(u1 - u0) < 0.01, (u0, u1)


def test_stats():
    st = P.stats([0.01] * 24, [0.005] * 24, [0.0] * 24)
    assert abs(st["cagr"] - (1.01 ** 12 - 1)) < 1e-4 and st["beatBench"] == 1 and st["maxdd"] == 0


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
