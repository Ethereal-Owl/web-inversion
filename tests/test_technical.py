"""Pruebas de RSI, ADX y del índice propio de miedo y codicia."""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import technical as T  # noqa: E402


def series(n, drift, vol, seed=1):
    random.seed(seed)
    c = [100.0]
    for _ in range(n - 1):
        c.append(c[-1] * (1 + drift + random.gauss(0, vol)))
    h = [x * (1 + abs(random.gauss(0, vol / 2))) for x in c]
    l = [x * (1 - abs(random.gauss(0, vol / 2))) for x in c]
    return {"d": [f"2025-{1 + i // 28 % 12:02d}-{1 + i % 28:02d}" for i in range(n)], "o": c, "h": h, "l": l, "c": c, "v": [1] * n}


def ewm_ref(vals, n=14):
    """Media de Wilder como EWM (alpha=1/n) desde el primer dato: converge a la de Wilder con series largas."""
    out, m = [], None
    for v in vals:
        m = v if m is None else m + (v - m) / n
        out.append(m)
    return out


def test_rsi_matches_reference():
    s = series(600, 0, 0.015)
    c = s["c"]
    up = ewm_ref([0] + [max(c[i] - c[i - 1], 0) for i in range(1, len(c))])
    dn = ewm_ref([0] + [max(c[i - 1] - c[i], 0) for i in range(1, len(c))])
    ref = 100 - 100 / (1 + up[-1] / dn[-1])
    assert math.isclose(T.rsi(c)[-1], ref, abs_tol=1e-6)


def test_rsi_extremes():
    assert T.rsi([float(i) for i in range(1, 40)])[-1] == 100.0
    assert T.rsi([float(40 - i) for i in range(39)])[-1] == 0.0
    assert T.rsi([5.0] * 30)[-1] == 50.0
    assert T.rsi([1.0] * 10)[-1] is None
    assert T.rsi_state(75) == "sobrecompra" and T.rsi_state(25) == "sobreventa" and T.rsi_state(50) == "neutral"


def test_adx_trend_vs_range():
    up = series(250, 0.01, 0.005)
    flat = series(250, 0, 0.01, seed=3)
    a_up, p_up, m_up = T.adx(up["h"], up["l"], up["c"])
    a_fl, _, _ = T.adx(flat["h"], flat["l"], flat["c"])
    assert a_up[-1] > 40 and p_up[-1] > m_up[-1]
    assert a_fl[-1] < a_up[-1]
    assert a_up[26] is None and a_up[27] is not None  # primer ADX en la sesión 2·14−1


def test_tech_summary():
    t = T.tech_summary(series(260, 0.002, 0.01))
    assert t and t["state"] in ("sobrecompra", "sobreventa", "neutral")
    assert len(t["s"]["c"]) == 130 and t["sma200"] and t["hi52"] >= t["close"] >= t["lo52"]
    assert T.tech_summary(series(30, 0, 0.01)) is None


def test_own_fear_greed():
    bull = series(500, 0.001, 0.005)
    calm = series(500, -0.0005, 0.01, seed=4)
    fg = T.own_fear_greed(bull, calm, bull, calm, bull, calm, breadth=80, strength=(90, 10))
    assert fg and 0 <= fg["score"] <= 100 and len(fg["components"]) == 6
    assert T.label_fg(10) == "Miedo extremo" and T.label_fg(50) == "Neutral" and T.label_fg(90) == "Codicia extrema"
    assert T.percentile_rank([1, 2, 3, 4], 4) == 87.5
    assert T.own_fear_greed(None, None, None, None, None, None) is None


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
