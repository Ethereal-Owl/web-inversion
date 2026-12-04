"""
Indicadores técnicos y panel de mercado.

  - RSI (14) y ADX (14) de cada acción con el método original de J. Welles Wilder (1978),
    el mismo que usan TradingView, Investing o Yahoo, a partir de precios diarios de 1 año.
  - Panel de mercado: VIX, S&P 500 y un índice de «miedo y codicia» propio, inspirado en el de CNN
    (CNN no ofrece API oficial). Si la web de CNN responde, se guarda también su valor para comparar.
"""
import datetime as dt
import time

import requests

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# ---------------------------------------------------------------------------
# Descarga de precios diarios (Yahoo Finance)
# ---------------------------------------------------------------------------


def yahoo_daily(symbol, rng="1y"):
    """Velas diarias {d, o, h, l, c, v} (listas paralelas) o None. Yahoo las da ajustadas por splits."""
    sym = symbol if symbol.startswith("^") or symbol.endswith("=X") else symbol.replace(".", "-")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d"
    for i in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=20)
            if r.status_code == 429:
                time.sleep(5 * (i + 1))
                continue
            if r.status_code != 200:
                return None
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            out = {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []}
            col = lambda name: q.get(name) or []
            O, H, L, C, V = col("open"), col("high"), col("low"), col("close"), col("volume")
            at = lambda arr, k: arr[k] if k < len(arr) else None
            for k, t in enumerate(res.get("timestamp") or []):
                o, h, l, c = at(O, k), at(H, k), at(L, k), at(C, k)
                if c is None or h is None or l is None:
                    continue
                out["d"].append(dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d"))
                out["o"].append(o if o is not None else c)
                out["h"].append(h)
                out["l"].append(l)
                out["c"].append(c)
                out["v"].append(at(V, k) or 0)
            return out if out["c"] else None
        except Exception:
            time.sleep(2)
    return None


# ---------------------------------------------------------------------------
# Indicadores (Wilder)
# ---------------------------------------------------------------------------


def rsi(closes, n=14):
    """RSI de Wilder. Lista del mismo tamaño que closes (None mientras no hay datos suficientes)."""
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(gains) + 1):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 50.0 if ag == 0 and al == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def adx(highs, lows, closes, n=14):
    """ADX, +DI y −DI de Wilder. Tres listas del tamaño de closes (None al principio)."""
    m = len(closes)
    adx_o, pdi_o, mdi_o = [None] * m, [None] * m, [None] * m
    if m <= 2 * n:
        return adx_o, pdi_o, mdi_o
    tr, pdm, mdm = [], [], []
    for i in range(1, m):
        up, dn = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    s_tr, s_p, s_m = sum(tr[:n]), sum(pdm[:n]), sum(mdm[:n])
    dxs = []
    a = None
    for j in range(n - 1, len(tr)):
        if j > n - 1:
            s_tr = s_tr - s_tr / n + tr[j]
            s_p = s_p - s_p / n + pdm[j]
            s_m = s_m - s_m / n + mdm[j]
        p = 100 * s_p / s_tr if s_tr else 0.0
        q = 100 * s_m / s_tr if s_tr else 0.0
        i = j + 1  # índice en closes
        pdi_o[i], mdi_o[i] = p, q
        dx = 100 * abs(p - q) / (p + q) if (p + q) else 0.0
        dxs.append(dx)
        if len(dxs) == n:
            a = sum(dxs) / n
        elif len(dxs) > n:
            a = (a * (n - 1) + dx) / n
        if a is not None:
            adx_o[i] = a
    return adx_o, pdi_o, mdi_o


def sma(values, n):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def rsi_state(v):
    if v is None:
        return None
    return "sobrecompra" if v > 70 else "sobreventa" if v < 30 else "neutral"


def tech_summary(daily, keep=130):
    """Resumen técnico de una acción para su ficha y el buscador."""
    if not daily or len(daily["c"]) < 60:
        return None
    c, h, l = daily["c"], daily["h"], daily["l"]
    r = rsi(c)
    a, p, m = adx(h, l, c)
    s50, s200 = sma(c, 50), sma(c, 200)
    r1 = lambda x, k=1: round(x, k) if x is not None else None
    last = len(c) - 1
    year = c[-252:]
    k0 = max(0, len(c) - keep)
    return {
        "date": daily["d"][last], "close": r1(c[last], 4),
        "rsi": r1(r[last]), "adx": r1(a[last]), "pdi": r1(p[last]), "mdi": r1(m[last]),
        "state": rsi_state(r[last]),
        "sma50": r1(s50[last], 4), "sma200": r1(s200[last], 4),
        "hi52": r1(max(year), 4), "lo52": r1(min(year), 4),
        "chg1m": r1((c[last] / c[-22] - 1) * 100) if len(c) > 22 and c[-22] else None,
        "s": {"d": daily["d"][k0:], "c": [r1(x, 4) for x in c[k0:]], "rsi": [r1(x) for x in r[k0:]],
              "adx": [r1(x) for x in a[k0:]], "pdi": [r1(x) for x in p[k0:]], "mdi": [r1(x) for x in m[k0:]]},
    }


# ---------------------------------------------------------------------------
# Panel de mercado
# ---------------------------------------------------------------------------


def percentile_rank(series, value):
    """Posición (0-100) de value dentro de series."""
    vals = [x for x in series if x is not None]
    if not vals or value is None:
        return None
    below = sum(1 for x in vals if x < value)
    equal = sum(1 for x in vals if x == value)
    return 100 * (below + 0.5 * equal) / len(vals)


def _align(*series):
    """Une varias series {d, c} por fecha común. Devuelve (fechas, [cierres de cada una])."""
    common = set(series[0]["d"])
    for s in series[1:]:
        common &= set(s["d"])
    dates = sorted(common)
    maps = [dict(zip(s["d"], s["c"])) for s in series]
    return dates, [[mp[d] for d in dates] for mp in maps]


def label_fg(score):
    if score is None:
        return None
    return ("Miedo extremo" if score < 25 else "Miedo" if score < 45 else "Neutral" if score <= 55
            else "Codicia" if score <= 75 else "Codicia extrema")


def own_fear_greed(spx, vix, spy, tlt, hyg, ief, breadth=None, strength=None, window=252):
    """
    Índice propio de 0 (miedo extremo) a 100 (codicia extrema): media de hasta seis componentes, cada uno
    pasado a 0-100. Los cuatro primeros se comparan con su propio último año (percentil), como hace CNN.
    """
    comps = []

    def add(key, name, value, score, detail):
        if score is not None:
            comps.append({"k": key, "n": name, "v": round(value, 4) if value is not None else None,
                          "score": round(score, 1), "detail": detail})

    def pct_last(vals):
        hist = vals[-window:]
        return percentile_rank(hist, vals[-1]) if len(hist) >= 60 else None

    if spx and len(spx["c"]) >= 125 + 60:
        c = spx["c"]
        ma = sma(c, 125)
        mom = [(c[i] / ma[i] - 1) if ma[i] else None for i in range(len(c))]
        mom = [x for x in mom if x is not None]
        add("momentum", "Impulso del S&P 500", mom[-1], pct_last(mom),
            "Distancia del S&P 500 a su media de 125 sesiones, comparada con el último año.")
    if vix and len(vix["c"]) >= 50 + 60:
        c = vix["c"]
        ma = sma(c, 50)
        rel = [(c[i] / ma[i] - 1) for i in range(len(c)) if ma[i]]
        sc = pct_last(rel)
        add("volatility", "Volatilidad (VIX)", rel[-1], 100 - sc if sc is not None else None,
            "VIX frente a su media de 50 sesiones. VIX por encima de su media = más miedo.")
    for key, name, a, b, detail in (
        ("safehaven", "Demanda de refugio", spy, tlt,
         "Rentabilidad de 20 sesiones de las acciones (SPY) menos la de los bonos del Tesoro largos (TLT). Si ganan los bonos = miedo."),
        ("junk", "Demanda de bonos basura", hyg, ief,
         "Rentabilidad de 20 sesiones de los bonos basura (HYG) menos la de los bonos del Tesoro (IEF). Si ganan los basura = apetito de riesgo."),
    ):
        if a and b:
            dates, (ca, cb) = _align(a, b)
            if len(dates) >= 20 + 60:
                diff = [(ca[i] / ca[i - 20]) - (cb[i] / cb[i - 20]) for i in range(20, len(dates))]
                add(key, name, diff[-1], pct_last(diff), detail)
    if breadth is not None:
        add("breadth", "Amplitud del mercado", breadth / 100, breadth,
            "Porcentaje de acciones de la web (capitalización ≥ 1.000 M $) que cotizan por encima de su media de 50 sesiones.")
    if strength is not None:
        hi, lo = strength
        sc = 50 * (1 + (hi - lo) / (hi + lo)) if hi + lo >= 10 else 50.0
        add("strength", "Máximos frente a mínimos", (hi - lo) / (hi + lo) if hi + lo else 0, sc,
            f"Acciones en máximos de 52 semanas ({hi}) frente a las que están en mínimos ({lo}), entre las de capitalización ≥ 1.000 M $.")
    if len(comps) < 3:
        return None
    score = sum(x["score"] for x in comps) / len(comps)
    return {"score": round(score, 1), "label": label_fg(score), "components": comps}


def cnn_fear_greed():
    """Valor del índice de CNN leyendo los datos de su propia página (no es una API oficial; puede fallar)."""
    url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata/" + (dt.date.today() - dt.timedelta(days=370)).isoformat()
    hdr = {"User-Agent": BROWSER_UA, "Referer": "https://edition.cnn.com/", "Origin": "https://edition.cnn.com",
           "Accept": "application/json, text/plain, */*"}
    try:
        r = requests.get(url, headers=hdr, timeout=20)
        if r.status_code != 200:
            print(f"  CNN miedo y codicia: HTTP {r.status_code}")
            return None
        j = r.json()
        fg = j["fear_and_greed"]
        hist = []
        for p in (j.get("fear_and_greed_historical") or {}).get("data", []):
            try:
                hist.append([dt.datetime.utcfromtimestamp(p["x"] / 1000).strftime("%Y-%m-%d"), round(p["y"], 1)])
            except Exception:
                pass
        rnd = lambda v: round(v, 1) if isinstance(v, (int, float)) else None
        return {"score": rnd(fg.get("score")), "rating": fg.get("rating"),
                "date": str(fg.get("timestamp") or "")[:10],
                "prev": rnd(fg.get("previous_close")), "w1": rnd(fg.get("previous_1_week")),
                "m1": rnd(fg.get("previous_1_month")), "y1": rnd(fg.get("previous_1_year")),
                "history": hist[-260:]}
    except Exception as e:
        print(f"  CNN miedo y codicia: {e}")
        return None


def build_market(stock_techs=None, mcap=None):
    """Datos del panel de mercado. stock_techs: {ticker: tech_summary}; mcap: {ticker: capitalización en $}."""
    S = {k: yahoo_daily(sym, "2y") for k, sym in
         (("spx", "^GSPC"), ("vix", "^VIX"), ("spy", "SPY"), ("tlt", "TLT"), ("hyg", "HYG"), ("ief", "IEF"))}
    print("  series:", {k: len(v["c"]) if v else None for k, v in S.items()})
    breadth = strength = None
    universe = 0
    if stock_techs:
        above = hi = lo = 0
        for t, x in stock_techs.items():
            if not x or not x.get("sma50") or (mcap and (mcap.get(t) or 0) < 1e9):
                continue
            universe += 1
            above += x["close"] > x["sma50"]
            hi += x["close"] >= x["hi52"] * 0.999
            lo += x["close"] <= x["lo52"] * 1.001
        if universe >= 200:
            breadth, strength = 100 * above / universe, (hi, lo)
    out = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "universe": universe}
    v = S["vix"]
    if v:
        ma = sma(v["c"], 50)
        k0 = max(0, len(v["c"]) - 260)
        out["vix"] = {"date": v["d"][-1], "value": round(v["c"][-1], 2),
                      "prev": round(v["c"][-2], 2) if len(v["c"]) > 1 else None,
                      "ma50": round(ma[-1], 2) if ma[-1] else None,
                      "hi1y": round(max(v["c"][-252:]), 2), "lo1y": round(min(v["c"][-252:]), 2),
                      "history": [[d, round(c, 2)] for d, c in zip(v["d"][k0:], v["c"][k0:])]}
    s = S["spx"]
    if s:
        ma200 = sma(s["c"], 200)
        k0 = max(0, len(s["c"]) - 260)
        r = rsi(s["c"])
        out["spx"] = {"date": s["d"][-1], "value": round(s["c"][-1], 2),
                      "prev": round(s["c"][-2], 2) if len(s["c"]) > 1 else None,
                      "ma200": round(ma200[-1], 2) if ma200[-1] else None, "rsi": round(r[-1], 1) if r[-1] else None,
                      "history": [[d, round(c, 2)] for d, c in zip(s["d"][k0:], s["c"][k0:])]}
    out["fg"] = own_fear_greed(S["spx"], S["vix"], S["spy"], S["tlt"], S["hyg"], S["ief"], breadth, strength)
    out["cnn"] = cnn_fear_greed()
    return out
