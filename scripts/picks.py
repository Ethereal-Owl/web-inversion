"""Selecciones mensuales de acciones al estilo de ProPicks (InvestingPro), con un modelo transparente.

Idea: cada mes se puntúan todas las empresas de un universo (grandes o medianas) con cinco pilares
(valor, calidad, salud financiera, crecimiento e impulso). Cada métrica se convierte en un percentil
(0 = la peor del universo, 1 = la mejor); el pilar es la media de sus métricas y la nota final la media
de los cinco pilares (0-100). Se eligen las 20 mejores, a partes iguales, con un máximo de 3 por sector,
y se revisa la lista una vez al mes.

Se calculan tres cosas:
  1. La selección de este mes (y la puntuación de todas las empresas del universo).
  2. Una simulación hacia atrás (backtest) con los datos que se conocían en cada fecha.
  3. El historial REAL: la lista de cada mes se congela el primer día que se calcula y se guarda
     de una ejecución a otra, para medir sin trampas lo que habría ganado.

Limitaciones conocidas (se explican en la web):
  - Sesgo de supervivencia: solo están las empresas que cotizan hoy. Las que quebraron o fueron
    compradas no aparecen en la simulación. Por eso se compara también con «todo el universo a partes
    iguales», que sufre el mismo sesgo y es la comparación justa.
  - Capitalización pasada = precio de entonces × acciones actuales (ajustado por splits por Yahoo).
  - Rentabilidades sin dividendos (también las del índice) y con un coste de 0,1 % por compraventa.
  - Fundamentales anuales, usados 4 meses después del cierre del ejercicio (plazo para publicar el 10-K).
"""
import datetime as dt
import math

N_PICKS = 20
MAX_PER_SECTOR = 3
LAG_DAYS = 120          # días tras el cierre del ejercicio hasta que se usa el informe anual
COST = 0.001            # coste por compra o venta (comisiones y horquilla)
BACKTEST_YEARS = 9
MODEL_VERSION = 2       # si cambia la regla, el historial real vuelve a empezar (no se mezclan listas de reglas distintas)
MIN_PRICE = 1.0         # no se eligen acciones de menos de 1 $ (datos poco fiables)
MIN_MOVE, MAX_MOVE = 0.2, 3.0   # un mes con precio ×3 o ÷5 se trata como error de datos y no cuenta

STRATEGIES = {
    "grandes": {"name": "Grandes empresas", "desc": "Las 500 empresas de mayor capitalización (parecido al S&P 500).",
                "top": 500, "bench": "SPY", "benchName": "S&P 500 (SPY)"},
    "medianas": {"name": "Empresas medianas", "desc": "Empresas de 2.000 a 10.000 millones de dólares de capitalización.",
                 "min": 2e9, "max": 10e9, "bench": "IJH", "benchName": "S&P MidCap 400 (IJH)"},
}

PILLARS = {
    "valor": ["ey", "fcfy"],
    "calidad": ["roce", "gpa"],
    "salud": ["ndebitda", "cover"],
    "crecimiento": ["g3", "ebitg3"],
    "impulso": ["mom"],
}
LOWER_IS_BETTER = {"ndebitda"}

# Sectores en los que el beneficio operativo, el ROCE o la deuda no significan lo mismo
EXCLUDE_WORDS = ("bank", "savings institution", "insurance", "real estate investment trust", "finance services",
                 "security brokers", "investors, nec", "blank check", "credit institution", "national commercial",
                 "state commercial", "asset-backed", "trusts", "mortgage")


def excluded_sector(s):
    s = (s or "").lower()
    return any(w in s for w in EXCLUDE_WORDS)


def _d(s):
    return dt.date.fromisoformat(s[:10])


def month_end(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def add_months(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def _num(x):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None


def _at(arr, i):
    return _num(arr[i]) if arr and 0 <= i < len(arr) else None


def _cagr(a, b, n):
    if a is None or b is None or n <= 0:
        return None
    if a > 0 and b > 0:
        return (b / a) ** (1 / n) - 1
    if a > 0 >= b:
        return -1.0          # de ganar a perder dinero: lo peor
    if a <= 0 < b:
        return 0.5           # de pérdidas a beneficios: muy buena mejora, con tope
    return None


def prepare(c):
    """Deja cada empresa lista para puntuar rápido en cualquier fecha."""
    hist = {ym: p for ym, p in (c.get("hist") or []) if _num(p) and p > 0}
    years = c.get("years") or []
    return {**c, "px": hist, "avail": [_d(y) + dt.timedelta(days=LAG_DAYS) for y in years]}


def year_index(c, date):
    """Último ejercicio cuyo informe anual ya se conocía en esa fecha."""
    k = -1
    for i, a in enumerate(c["avail"]):
        if a <= date:
            k = i
    return k


def metrics(c, k, price):
    """Métricas del ejercicio k con el precio dado (en dólares). Devuelve None si faltan datos básicos."""
    a = c["annual"]
    g = lambda key, i=k: _at(a.get(key), i)
    shares, fx = c.get("shares"), c.get("fx") or 1.0
    if not shares or not price:
        return None
    mc = price * shares / fx                 # en la divisa de las cuentas
    rev, ebit = g("revenue"), g("operatingIncome")
    if not rev or rev <= 0 or ebit is None:
        return None
    cfo, capex = g("cfo"), g("capex")
    fcf = cfo - (capex or 0) if cfo is not None else None
    debt = (g("ltDebtNoncurrent") or 0) + (g("ltDebtCurrent") or 0) + (g("stDebt") or 0)
    if not g("ltDebtNoncurrent") and g("ltDebtTotal"):
        debt = g("ltDebtTotal") + (g("stDebt") or 0)
    cash = (g("cash") or 0) + (g("shortInvestments") or 0)
    ev = mc + debt - cash
    ta, cl = g("totalAssets"), g("currentLiabilities")
    gp = g("grossProfit")
    if gp is None and g("costOfRevenue") is not None:
        gp = rev - g("costOfRevenue")
    ebitda = ebit + (g("dna") or 0)
    intexp = g("interestExpense")
    nd = debt - cash
    m = {
        "ey": ebit / ev if ev > 0 else None,
        "fcfy": fcf / mc if fcf is not None and mc > 0 else None,
        "roce": ebit / (ta - cl) if ta and cl is not None and ta > cl else None,
        "gpa": gp / ta if gp is not None and ta else None,
        # deuda neta / EBITDA: con caja neta vale 0 (lo mejor); con deuda y EBITDA negativo, lo peor
        "ndebitda": 0.0 if nd <= 0 else (nd / ebitda if ebitda > 0 else 99.0),
        "cover": (min(ebit / intexp, 100.0) if intexp and intexp > 0 else (100.0 if ebit > 0 else -10.0)),
        "g3": _cagr(g("revenue", k - 3), rev, 3),
        "ebitg3": _cagr(g("operatingIncome", k - 3), ebit, 3),
    }
    return m, mc * fx


def momentum(c, ym):
    """Rentabilidad de 12 meses saltándose el último (el «12-1» clásico)."""
    p1, p12 = c["px"].get(add_months(ym, -1)), c["px"].get(add_months(ym, -12))
    return p1 / p12 - 1 if p1 and p12 else None


def rank_pct(vals, lower_better=False):
    """Percentil 0-1 de cada valor (None se queda en None)."""
    idx = [i for i, v in enumerate(vals) if v is not None]
    idx.sort(key=lambda i: vals[i], reverse=lower_better)
    out = [None] * len(vals)
    n = len(idx)
    if n == 1:
        out[idx[0]] = 0.5
        return out
    i = 0
    while i < n:                                   # empates: mismo percentil
        j = i
        while j + 1 < n and vals[idx[j + 1]] == vals[idx[i]]:
            j += 1
        r = (i + j) / 2 / (n - 1)
        for q in range(i, j + 1):
            out[idx[q]] = r
        i = j + 1
    return out


def score_universe(rows):
    """rows: lista de dicts con las métricas. Añade 'p' (pilares 0-100) y 'score' (0-100)."""
    keys = [k for ks in PILLARS.values() for k in ks]
    pct = {k: rank_pct([r["m"].get(k) for r in rows], k in LOWER_IS_BETTER) for k in keys}
    for i, r in enumerate(rows):
        pil = {}
        for p, ks in PILLARS.items():
            vs = [pct[k][i] for k in ks if pct[k][i] is not None]
            pil[p] = sum(vs) / len(vs) if vs else 0.25        # sin datos: penaliza, pero no descarta
        r["p"] = {p: round(v * 100) for p, v in pil.items()}
        r["score"] = round(sum(pil.values()) / len(pil) * 100, 1)
    rows.sort(key=lambda r: -r["score"])
    return rows


def universe_at(cs, strat, ym, current=False):
    """Empresas del universo de la estrategia en el mes ym (precio de cierre de ese mes)."""
    S = STRATEGIES[strat]
    date = dt.date.today() if current else month_end(ym)
    rows = []
    for c in cs:
        price = c.get("price") if current else c["px"].get(ym)
        if not price or price < MIN_PRICE:
            continue
        k = year_index(c, date) if not current else len(c.get("years") or []) - 1
        if k < 0:
            continue
        r = metrics(c, k, price)
        if not r:
            continue
        m, mc_usd = r
        m["mom"] = momentum(c, ym)
        rows.append({"t": c["t"], "s": c.get("s") or "", "mc": mc_usd, "m": m, "price": price})
    if "top" in S:
        rows.sort(key=lambda r: -r["mc"])
        rows = rows[:S["top"]]
    else:
        rows = [r for r in rows if S["min"] <= r["mc"] <= S["max"]]
    return rows


def select(rows, n=N_PICKS, max_sector=MAX_PER_SECTOR):
    out, per = [], {}
    for r in rows:
        sec = r["s"] or r["t"]
        if per.get(sec, 0) >= max_sector:
            continue
        per[sec] = per.get(sec, 0) + 1
        out.append(r)
        if len(out) >= n:
            break
    return out


def stats(rets, bench, univ):
    """Resumen de una serie de rentabilidades mensuales frente al índice y al universo."""
    n = len(rets)
    if not n:
        return None
    grow = lambda rs: math.prod(1 + x for x in rs)
    yrs = n / 12
    cg = lambda rs: grow(rs) ** (1 / yrs) - 1 if grow(rs) > 0 else -1.0
    mean = sum(rets) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / (n - 1)) if n > 1 else 0
    peak, dd, v = 1.0, 0.0, 1.0
    for x in rets:
        v *= 1 + x
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    ex = [a - b for a, b in zip(rets, univ)]
    exm = sum(ex) / n
    exsd = math.sqrt(sum((x - exm) ** 2 for x in ex) / (n - 1)) if n > 1 else 0
    t = exm / (exsd / math.sqrt(n)) if exsd > 0 else None
    return {
        "months": n, "cagr": round(cg(rets), 4), "bench": round(cg(bench), 4), "univ": round(cg(univ), 4),
        "total": round(grow(rets) - 1, 4), "benchTotal": round(grow(bench) - 1, 4), "univTotal": round(grow(univ) - 1, 4),
        "vol": round(sd * math.sqrt(12), 4), "maxdd": round(dd, 4),
        "beatBench": round(sum(a > b for a, b in zip(rets, bench)) / n, 3),
        "beatUniv": round(sum(a > b for a, b in zip(rets, univ)) / n, 3),
        "excessYear": round(exm * 12, 4), "excessSdYear": round(exsd * math.sqrt(12), 4),
        "t": round(t, 2) if t is not None else None,
    }


def backtest(cs, strat, bench_px, months):
    """Simula la estrategia mes a mes. months: lista de 'YYYY-MM' (rebalanceo al cierre de cada uno)."""
    out_m, rets, brets, urets, prev, turn = [], [], [], [], set(), []
    by_t = {c["t"]: c for c in cs}
    for i in range(len(months) - 1):
        ym, nx = months[i], months[i + 1]
        rows = universe_at(cs, strat, ym)
        if len(rows) < 3 * N_PICKS:
            continue
        score_universe(rows)
        picks = select(rows)
        cur = {r["t"] for r in picks}
        changed = len(cur - prev) / len(cur) if prev else 1.0

        def ret(t):
            a, b = by_t[t]["px"].get(ym), by_t[t]["px"].get(nx)
            if not (a and b):
                return 0.0
            x = b / a
            return x - 1 if MIN_MOVE <= x <= MAX_MOVE else None     # saltos imposibles = error de datos

        def mean(rs):
            rs = [x for x in rs if x is not None]
            return sum(rs) / len(rs) if rs else 0.0
        r = mean(ret(t) for t in cur) - COST * 2 * changed
        u = mean(ret(x["t"]) for x in rows)
        ba, bb = bench_px.get(ym), bench_px.get(nx)
        if not (ba and bb):
            continue
        rets.append(r)
        urets.append(u)
        brets.append(bb / ba - 1)
        turn.append(changed)
        out_m.append({"m": nx, "r": round(r, 5), "b": round(bb / ba - 1, 5), "u": round(u, 5),
                      "picks": [x["t"] for x in picks], "n": len(rows)})
        prev = cur
    st = stats(rets, brets, urets)
    if st:
        st["turnover"] = round(sum(turn[1:]) / max(1, len(turn) - 1), 3)
    years = {}
    for x in out_m:
        y = x["m"][:4]
        e = years.setdefault(y, [1.0, 1.0, 1.0, 0])
        e[0] *= 1 + x["r"]; e[1] *= 1 + x["b"]; e[2] *= 1 + x["u"]; e[3] += 1
    return {"stats": st, "months": out_m,
            "years": [{"y": y, "r": round(v[0] - 1, 4), "b": round(v[1] - 1, 4), "u": round(v[2] - 1, 4), "n": v[3]}
                      for y, v in sorted(years.items())]}


def update_live(prev_live, strat, picks_now, prices_now, bench_now, today):
    """Historial real. Congela la lista del mes la primera vez que se calcula ese mes.

    prev_live: lista de entradas anteriores [{month, date, picks:[{t,p}], bench, exit?:{t:p}, benchExit?}]
    """
    live = [dict(e) for e in (prev_live or [])]
    month = today[:7]
    if live and live[-1]["month"] == month:
        return live
    if live:
        last = live[-1]
        last["exit"] = {x["t"]: prices_now.get(x["t"]) for x in last["picks"]}
        last["benchExit"] = bench_now
        last["exitDate"] = today
    live.append({"month": month, "date": today, "bench": bench_now,
                 "picks": [{"t": r["t"], "p": r["price"], "score": r["score"]} for r in picks_now]})
    return live


def live_perf(live, prices_now, bench_now):
    """Rentabilidad encadenada del historial real (cada mes a partes iguales) frente al índice."""
    v, b, rows, prev = 1.0, 1.0, [], set()
    for e in live:
        ex = e.get("exit") or {x["t"]: prices_now.get(x["t"]) for x in e["picks"]}
        bx = e.get("benchExit") if e.get("exit") else bench_now
        rs = []
        for x in e["picks"]:
            p1 = ex.get(x["t"])
            rs.append(p1 / x["p"] - 1 if p1 and x.get("p") else 0.0)
        cur = {x["t"] for x in e["picks"]}
        changed = len(cur - prev) / len(cur) if prev and cur else 1.0
        prev = cur
        r = (sum(rs) / len(rs) if rs else 0.0) - COST * 2 * changed
        br = bx / e["bench"] - 1 if bx and e.get("bench") else 0.0
        v *= 1 + r
        b *= 1 + br
        rows.append({"month": e["month"], "r": round(r, 4), "b": round(br, 4), "open": not e.get("exit")})
    return {"total": round(v - 1, 4), "bench": round(b - 1, 4), "months": rows}


def _detail(r):
    if not r:
        return {"score": None}
    return {"s": r["s"], "mc": round(r["mc"]), "score": r["score"], "p": r["p"],
            "m": {k: (round(v, 4) if v is not None else None) for k, v in r["m"].items()}}


def build(companies, bench_hist, prev=None, today=None):
    """companies: [{t, n, s, ccy, fx, years, annual, shares, hist, price}]
    bench_hist: {'SPY': [[ym, p], ...], 'IJH': [...]}; prev: picks.json de la ejecución anterior (o None)."""
    today = today or dt.date.today().isoformat()
    cs = [prepare(c) for c in companies if not excluded_sector(c.get("s"))]
    cur_m = today[:7]
    bpx = {k: {ym: p for ym, p in (v or []) if p} for k, v in bench_hist.items()}
    # meses completos para la simulación (el mes en curso no está cerrado)
    all_m = sorted({ym for c in cs for ym in c["px"]})
    all_m = [m for m in all_m if m < cur_m]
    first = add_months(cur_m, -12 * BACKTEST_YEARS - 1)
    months = [m for m in all_m if m >= first]
    if prev and prev.get("model") != MODEL_VERSION:
        prev = None
    out = {"updated": today, "model": MODEL_VERSION, "nPicks": N_PICKS, "maxSector": MAX_PER_SECTOR, "cost": COST, "lag": LAG_DAYS,
           "pillars": PILLARS, "strategies": {}}
    scores = {}
    for key, S in STRATEGIES.items():
        bh = bpx.get(S["bench"]) or {}
        rows = universe_at(cs, key, cur_m, current=True)
        score_universe(rows)
        for i, r in enumerate(rows):
            if r["t"] not in scores or scores[r["t"]]["score"] < r["score"]:
                scores[r["t"]] = {"score": r["score"], "rank": i + 1, "of": len(rows), "strat": key, "p": r["p"]}
        picks = select(rows)
        bench_now = bh.get(cur_m) or (bh[max(bh)] if bh else None)
        prev_live = ((prev or {}).get("strategies", {}).get(key) or {}).get("live")
        live = update_live(prev_live, key, picks, {c["t"]: c.get("price") for c in cs}, bench_now, today)
        frozen = {x["t"] for x in live[-1]["picks"]}
        by_row = {r["t"]: r for r in rows}
        names = {c["t"]: c.get("n", "") for c in cs}
        cur_px = {c["t"]: c.get("price") for c in cs}
        bt = backtest(cs, key, bh, months) if bh else {"stats": None, "months": [], "years": []}
        out["strategies"][key] = {
            **S, "universe": len(rows),
            # la lista oficial del mes es la congelada; se muestra con sus datos de hoy
            "month": live[-1]["month"], "since": live[-1]["date"],
            "picks": [{"t": x["t"], "n": names.get(x["t"], ""), "entry": x["p"], "price": cur_px.get(x["t"]),
                       "entryScore": x.get("score"), **_detail(by_row.get(x["t"]))} for x in live[-1]["picks"]],
            "ranking": [{"t": r["t"], "score": r["score"], "p": r["p"], "in": r["t"] in frozen} for r in rows[:60]],
            "live": live, "livePerf": live_perf(live, cur_px, bench_now),
            "backtest": bt,
        }
    return out, scores
