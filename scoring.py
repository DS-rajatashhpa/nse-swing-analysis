"""Weighted 0-100 technical score, per the component weights in the brief:

Trend structure 25 | Momentum 20 | Relative strength vs NIFTY 15 |
Volume confirmation 10 | Breakout/pullback quality 15 |
Support/resistance & reward-to-risk 10 | Volatility/liquidity suitability 5
"""

from __future__ import annotations

import numpy as np

import config


def _clip_scale(value: float, low: float, high: float, max_points: float) -> float:
    """Linearly scale value in [low, high] to [0, max_points], clipped at both ends."""
    if value is None or np.isnan(value):
        return 0.0
    if high == low:
        return max_points if value >= high else 0.0
    frac = (value - low) / (high - low)
    return float(np.clip(frac, 0, 1) * max_points)


def score_trend_structure(row: dict) -> float:
    """25 points total, rebalanced (v3.1) to make room for trend
    acceleration without adding a new bucket:
      Positional (still the majority): close>EMA20 5, close>SMA50 5,
      close>SMA200 5, EMA20>SMA50 2, SMA50>SMA200 2  = 19
      Acceleration (new): EMA20 5-day slope 0-3, SMA50 5-day slope 0-3 = 6
    EMA100 slope is deliberately excluded from scoring for now (still
    computed and shown in the CSV/checklist) -- only EMA20/SMA50 slope feed
    the score. 0%-to-+3% over 5 sessions is the calibration for "flat" to
    "steep" acceleration; there's no universal standard for this, so treat
    it as a tunable choice, not a fixed law -- adjust the _clip_scale bounds
    below if it proves mis-calibrated against live results.
    """
    pts = 0.0
    pts += 5 if row["close"] > row["ema20"] else 0
    pts += 5 if row["close"] > row["sma50"] else 0
    pts += 5 if row["close"] > row["sma200"] else 0
    pts += 2 if row["ema20"] > row["sma50"] else 0
    pts += 2 if row["sma50"] > row["sma200"] else 0
    pts += _clip_scale(row.get("ema20_slope_pct", float("nan")), 0, 3, 3)
    pts += _clip_scale(row.get("sma50_slope_pct", float("nan")), 0, 3, 3)
    return pts


def score_momentum(row: dict) -> float:
    rsi_val = row["rsi"]
    if 50 <= rsi_val <= 68:
        rsi_pts = 10.0
    elif 40 <= rsi_val < 50:
        rsi_pts = _clip_scale(rsi_val, 40, 50, 10)
    elif 68 < rsi_val <= 75:
        rsi_pts = 10 - _clip_scale(rsi_val, 68, 75, 10)
    else:
        rsi_pts = 0.0  # <40 unconfirmed weakness, or >75 extended/overbought

    if row["macd_hist"] > 0 and row["macd_hist"] >= row["macd_hist_prev"]:
        macd_pts = 6.0
    elif row["macd_hist"] > 0:
        macd_pts = 4.0
    elif row["macd_hist"] > row["macd_hist_prev"]:
        macd_pts = 2.0  # negative but improving (possible early turn)
    else:
        macd_pts = 0.0

    adx_pts = _clip_scale(row["adx"], 15, 30, 4)

    return rsi_pts + macd_pts + adx_pts


def score_relative_strength(row: dict) -> float:
    rs20_pts = _clip_scale(row["rs20_vs_nifty"], -3, 8, 8)
    rs60_pts = _clip_scale(row["rs60_vs_nifty"], -5, 15, 7)
    return rs20_pts + rs60_pts


def score_volume(row: dict) -> float:
    ratio = row["vol_ratio"]
    if np.isnan(ratio):
        return 0.0
    if 1.2 <= ratio <= 2.5:
        return 10.0
    if 1.0 <= ratio < 1.2:
        return _clip_scale(ratio, 1.0, 1.2, 7) + 3
    if 2.5 < ratio <= 4.0:
        return 10 - _clip_scale(ratio, 2.5, 4.0, 6)
    if 0.8 <= ratio < 1.0:
        return _clip_scale(ratio, 0.8, 1.0, 4)
    return 0.0  # dead volume or blow-off climax volume


SETUP_QUALITY_POINTS = {
    "Breakout": 15.0,
    "Extended Breakout (Chasing)": 6.0,  # real structure, but chasing an overbought move is poor risk:reward
    "Pullback in Uptrend": 12.0,
    "Consolidation": 6.0,
    "Possible Reversal": 5.0,
    "Mixed / No Clear Setup": 3.0,
    "Downtrend": 0.0,
}


def score_setup_quality(row: dict) -> float:
    # No separate weak-volume debit needed here anymore: classify_setup's v2
    # Breakout gate already requires vol_ratio >= 1.5 to be classified
    # Breakout/Extended Breakout at all, so a weak-volume "Breakout" can no
    # longer exist by the time it reaches this function.
    return SETUP_QUALITY_POINTS.get(row["setup_type"], 0.0)


# (min inclusive, max inclusive, penalty) -- how far above EMA20 is "too far
# above to chase". Only applies when price is above EMA20; a stock sitting
# below EMA20 isn't an extended-breakout risk, that's a different problem
# already reflected elsewhere in the score.
EXTENDED_MOVE_BANDS = [
    (0, 4, 0.0),
    (4, 7, -2.0),
    (7, 10, -5.0),
    (10, float("inf"), -10.0),
]


def score_extended_move(row: dict) -> float:
    dist = row["dist_ema20_pct"]
    if dist is None or np.isnan(dist) or dist <= 0:
        return 0.0
    for low, high, penalty in EXTENDED_MOVE_BANDS:
        if low <= dist < high:
            return penalty
    return EXTENDED_MOVE_BANDS[-1][2]


def score_rr(row: dict) -> float:
    rr = row["reward_risk_ratio"]
    if rr is None or np.isnan(rr):
        return 0.0
    if rr >= 2.5:
        return 10.0
    if rr >= config.MIN_REWARD_RISK_RATIO:
        return 8.0
    return _clip_scale(rr, 0.5, config.MIN_REWARD_RISK_RATIO, 4)


def score_volatility_liquidity(row: dict) -> float:
    atr_pct = row["atr_pct"]
    if np.isnan(atr_pct):
        vol_pts = 0.0
    elif atr_pct <= 4.0:
        vol_pts = _clip_scale(atr_pct, 0.8, 4.0, 3)
    else:
        vol_pts = max(0.0, 3 - _clip_scale(atr_pct, 4.0, 8.0, 3))

    liq_pts = 2.0 if row["avg_turnover_inr"] >= config.MIN_AVG_TURNOVER_INR else 0.0
    return vol_pts + liq_pts


def score_stock(row: dict) -> dict:
    components = {
        "score_trend": round(score_trend_structure(row), 1),
        "score_momentum": round(score_momentum(row), 1),
        "score_relative_strength": round(score_relative_strength(row), 1),
        "score_volume": round(score_volume(row), 1),
        "score_setup_quality": round(score_setup_quality(row), 1),
        "score_rr": round(score_rr(row), 1),
        "score_volatility_liquidity": round(score_volatility_liquidity(row), 1),
        "score_extended_move": round(score_extended_move(row), 1),
    }
    total = round(sum(components.values()), 1)
    components["score_total"] = total
    components["grade"] = config.grade_for_score(total)
    return components
