"""Per-stock metric computation, setup classification, support/resistance,
and reward-to-risk derivation.

Everything here is an objective calculation from price/volume history except
`classify_setup`, which encodes an explicit, documented heuristic (not a
statistical model) for labeling the current chart pattern. Treat the setup
label as an interpretation layer on top of the raw numbers in the CSV.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import config
import indicators as ind

SWING_WINDOW = 3       # bars on each side to confirm a local high/low
SWING_LOOKBACK = 90    # only look for swing points in the last N sessions

# (min, max) expected holding period in trading sessions, by setup type.
# Single source of truth for both the descriptive text in report.py and the
# time-stop deadline computed below -- keeping these in one place avoids the
# kind of drift that caused the earlier reward:risk fallback bug.
SETUP_HOLDING_SESSIONS = {
    "Breakout": (20, 30),
    "Extended Breakout (Chasing)": (0, 15),  # short leash -- not a fresh-entry setup
    "Pullback in Uptrend": (25, 40),
    "Consolidation": (0, 40),
    "Possible Reversal": (20, 30),
    "Downtrend": (0, 0),
    "Mixed / No Clear Setup": (0, 30),
}


def estimate_time_stop_date(setup_type: str, from_date):
    """Calendar deadline for a time-stop: if Target 1 hasn't been reached by
    this date, exit regardless of whether the price-based stop was hit --
    the setup hasn't played out in its expected window, so holding longer
    just ties up capital against a thesis that isn't confirming.

    This is NOT a prediction of when the target will be hit -- there's no
    way to know that. It's a discipline deadline derived from the same
    session-count ranges already used for "expected holding period", turned
    into an actual date. Trading days are approximated as Mon-Fri business
    days; NSE holidays aren't accounted for, so treat it as a guide to
    within a few sessions, not an exact count.
    """
    _, max_sessions = SETUP_HOLDING_SESSIONS.get(setup_type, (0, 30))
    if max_sessions <= 0:
        return None
    return (pd.Timestamp(from_date) + pd.tseries.offsets.BDay(max_sessions)).date()


def find_swing_levels(df: pd.DataFrame, lookback: int = SWING_LOOKBACK, window: int = SWING_WINDOW):
    """Return (swing_highs, swing_lows) as sorted lists of price levels found
    in the last `lookback` sessions, using a simple local-extremum pivot rule.
    """
    recent = df.tail(lookback)
    highs, lows = recent["High"].values, recent["Low"].values
    swing_highs, swing_lows = [], []
    for i in range(window, len(recent) - window):
        window_slice_h = highs[i - window : i + window + 1]
        window_slice_l = lows[i - window : i + window + 1]
        if highs[i] == window_slice_h.max():
            swing_highs.append(float(highs[i]))
        if lows[i] == window_slice_l.min():
            swing_lows.append(float(lows[i]))
    return sorted(set(swing_highs)), sorted(set(swing_lows))


def nearest_support_resistance(close: float, swing_highs, swing_lows, high60: float, low60: float):
    resistances_above = [h for h in swing_highs if h > close * 1.001]
    supports_below = [l for l in swing_lows if l < close * 0.999]

    resistance = min(resistances_above) if resistances_above else (high60 if high60 > close else None)
    support = max(supports_below) if supports_below else (low60 if low60 < close else None)

    # Second-nearest resistance, for Target 2.
    further = [h for h in resistances_above if resistance is None or h > resistance * 1.001]
    resistance2 = min(further) if further else None
    return support, resistance, resistance2


def classify_setup(row: dict) -> str:
    close = row["close"]
    ema20, sma50, sma200 = row["ema20"], row["sma50"], row["sma200"]
    rsi_now, rsi_prev = row["rsi"], row["rsi_prev"]
    macd_hist, macd_hist_prev = row["macd_hist"], row["macd_hist_prev"]
    adx_val = row["adx"]
    high20, low20 = row["high20"], row["low20"]
    vol_ratio = row["vol_ratio"]
    resistance = row["resistance"]

    uptrend = close > sma50 > sma200
    downtrend = close < sma50 and sma50 < sma200

    near_20d_high = close >= high20 * 0.99
    range_20d_pct = (high20 - low20) / close * 100 if close else 0

    if downtrend:
        return "Downtrend"

    # Breakout quality gate (v2): a real resistance break needs more than
    # "near a 20-day high" -- it needs the break to hold above the actual
    # computed resistance level, real volume behind it (raised from 1.2x to
    # 1.5x), the bigger (weekly) trend agreeing, and a trend-strength
    # confirmation. On ADX: don't require it strictly rising every time -- a
    # mature trend can stay valid with ADX easing off a high level, so
    # either "rising over the last 3 sessions" or "already strongly trending
    # (>=30)" satisfies it.
    # v3 addition: a breakout on a Doji/Shooting-Star/upper-wick-dominant
    # candle is indecisive by definition -- price pushed to a new high but
    # buyers didn't hold it, which is exactly the "don't buy this breakout"
    # signal a strong volume/ADX/weekly reading alone can't see.
    resistance_broken = resistance is None or close > resistance
    adx_confirmed = adx_val >= 20 and (adx_val > row.get("adx_prev3", adx_val) or adx_val >= 30)
    breakout_quality = (
        near_20d_high
        and resistance_broken
        and vol_ratio >= 1.5
        and row.get("weekly_trend") == "Up"
        and adx_confirmed
        and close > sma50
        and not row.get("candle_weak", False)
    )

    if breakout_quality:
        if rsi_now > 75:
            # A real breakout structure, but already overbought -- the brief
            # explicitly calls out "RSI above 75 after an extended rise" to
            # avoid/penalize. Chasing this is a worse risk:reward than a
            # fresh breakout, even though the pattern looks identical.
            return "Extended Breakout (Chasing)"
        return "Breakout"

    if uptrend and (ema20 * 0.97 <= close <= ema20 * 1.02 or sma50 * 0.98 <= close <= sma50 * 1.02) and 38 <= rsi_now <= 58:
        return "Pullback in Uptrend"

    if range_20d_pct < 6 and adx_val < 20:
        return "Consolidation"

    if close < sma200 and rsi_prev < 35 and rsi_now >= rsi_prev and macd_hist > macd_hist_prev:
        return "Possible Reversal"

    return "Mixed / No Clear Setup"


def compute_stock_metrics(symbol: str, df: pd.DataFrame, nifty: pd.DataFrame) -> dict:
    close = df["Close"]
    ema20_s = ind.ema(close, 20)
    ema100_s = ind.ema(close, 100)
    sma50_s = ind.sma(close, 50)
    sma200_s = ind.sma(close, 200)
    rsi_s = ind.rsi(close, 14)
    macd_line, macd_signal, macd_hist = ind.macd(close)
    adx_s, plus_di, minus_di = ind.adx(df, 14)
    atr_s = ind.atr(df, 14)
    bb_upper_s, bb_mid_s, bb_lower_s, bb_pct_b_s = ind.bollinger_bands(close)
    st_line_s, st_direction_s = ind.supertrend(df)
    candle = ind.classify_candle(df, atr_s)

    last = -1
    prev = -2

    latest_close = float(close.iloc[last])
    latest_date = df.index[last]

    vol20_avg = df["Volume"].tail(20).mean()
    vol_ratio = float(df["Volume"].iloc[last] / vol20_avg) if vol20_avg else float("nan")
    vol5_avg = df["Volume"].tail(5).mean()
    vol_ratio_5d = float(vol5_avg / vol20_avg) if vol20_avg else float("nan")

    ret20 = float(close.iloc[last] / close.iloc[last - 20] - 1) * 100 if len(close) > 20 else np.nan
    ret60 = float(close.iloc[last] / close.iloc[last - 60] - 1) * 100 if len(close) > 60 else np.nan

    nifty_close = nifty["Close"]
    n_ret20 = float(nifty_close.iloc[last] / nifty_close.iloc[last - 20] - 1) * 100 if len(nifty_close) > 20 else np.nan
    n_ret60 = float(nifty_close.iloc[last] / nifty_close.iloc[last - 60] - 1) * 100 if len(nifty_close) > 60 else np.nan

    rs20 = ret20 - n_ret20
    rs60 = ret60 - n_ret60

    high20 = float(df["High"].tail(20).max())
    low20 = float(df["Low"].tail(20).min())
    high60 = float(df["High"].tail(60).max())
    low60 = float(df["Low"].tail(60).min())

    swing_highs, swing_lows = find_swing_levels(df)
    support, resistance, resistance2 = nearest_support_resistance(latest_close, swing_highs, swing_lows, high60, low60)

    atr_val = float(atr_s.iloc[last])
    atr_pct = atr_val / latest_close * 100 if latest_close else np.nan
    avg_turnover = float((df["Close"] * df["Volume"]).tail(20).mean())

    weekly = ind.resample_weekly(df)
    if len(weekly) >= 20:
        weekly_ema20 = ind.ema(weekly["Close"], 20)
        weekly_close = float(weekly["Close"].iloc[-1])
        weekly_ema20_last = float(weekly_ema20.iloc[-1])
        weekly_trend = "Up" if weekly_close > weekly_ema20_last else "Down"
    else:
        weekly_close, weekly_ema20_last, weekly_trend = np.nan, np.nan, "n/a"

    row = {
        "symbol": symbol,
        "scoring_version": config.SCORING_VERSION,
        "date": latest_date,
        "close": latest_close,
        "ema20": float(ema20_s.iloc[last]),
        "ema100": float(ema100_s.iloc[last]),
        "sma50": float(sma50_s.iloc[last]),
        "sma200": float(sma200_s.iloc[last]),
        "rsi": float(rsi_s.iloc[last]),
        "rsi_prev": float(rsi_s.iloc[prev]),
        "macd_line": float(macd_line.iloc[last]),
        "macd_signal": float(macd_signal.iloc[last]),
        "macd_hist": float(macd_hist.iloc[last]),
        "macd_hist_prev": float(macd_hist.iloc[prev]),
        "adx": float(adx_s.iloc[last]),
        "adx_prev3": float(adx_s.iloc[last - 3]),
        "plus_di": float(plus_di.iloc[last]),
        "minus_di": float(minus_di.iloc[last]),
        "atr": atr_val,
        "atr_pct": atr_pct,
        "bb_upper": float(bb_upper_s.iloc[last]),
        "bb_mid": float(bb_mid_s.iloc[last]),
        "bb_lower": float(bb_lower_s.iloc[last]),
        "bb_percent_b": float(bb_pct_b_s.iloc[last]),
        "supertrend": float(st_line_s.iloc[last]),
        "supertrend_direction": "Up" if int(st_direction_s.iloc[last]) == 1 else "Down",
        "weekly_close": weekly_close,
        "weekly_ema20": weekly_ema20_last,
        "weekly_trend": weekly_trend,
        "vol20_avg": float(vol20_avg),
        "vol_ratio": vol_ratio,
        "vol_ratio_5d": vol_ratio_5d,
        "ema20_slope_pct": ind.slope_pct(ema20_s),
        "sma50_slope_pct": ind.slope_pct(sma50_s),
        "ema100_slope_pct": ind.slope_pct(ema100_s),
        "ret20": ret20,
        "ret60": ret60,
        "dist_ema20_pct": (latest_close - float(ema20_s.iloc[last])) / float(ema20_s.iloc[last]) * 100,
        "dist_sma50_pct": (latest_close - float(sma50_s.iloc[last])) / float(sma50_s.iloc[last]) * 100,
        "dist_sma200_pct": (latest_close - float(sma200_s.iloc[last])) / float(sma200_s.iloc[last]) * 100,
        "rs20_vs_nifty": rs20,
        "rs60_vs_nifty": rs60,
        "high20": high20,
        "low20": low20,
        "high60": high60,
        "low60": low60,
        "support": support,
        "resistance": resistance,
        "resistance2": resistance2,
        "avg_turnover_inr": avg_turnover,
    }
    row.update(candle)
    row["setup_type"] = classify_setup(row)
    row.update(derive_trade_plan(row))
    row["time_stop_date"] = estimate_time_stop_date(row["setup_type"], row["date"])
    return row


def derive_trade_plan(row: dict) -> dict:
    """Objective entry/stop/target derivation from the levels already computed.

    Rules (per spec):
    - Stop: nearest support/swing low, or 1-1.5x ATR below entry, whichever
      is the tighter of the two *provided* the support is not implausibly
      far away (>2.5x ATR, in which case the ATR-based stop is used instead
      so risk stays bounded).
    - Target 1: nearest resistance above entry, else a measured move of at
      least MIN_REWARD_RISK_RATIO (+ margin) -- must clear the portfolio's
      own eligibility bar, otherwise a fallback-priced stock could never
      qualify for a trade recommendation no matter how strong it is.
    - Target 2: next resistance beyond Target 1, else a 2.5R measured move.
    """
    close = row["close"]
    atr_val = row["atr"]
    setup = row["setup_type"]

    if setup == "Breakout":
        entry = max(close, row["high20"])
    elif setup == "Pullback in Uptrend":
        entry = min(close, row["ema20"] * 1.01)
    else:
        entry = close

    atr_stop = entry - 1.5 * atr_val
    support = row["support"]
    if support is not None and support < entry and (entry - support) <= 2.5 * atr_val:
        stop = max(support, atr_stop)
    else:
        stop = atr_stop
    stop = min(stop, entry * 0.999)  # guarantee stop < entry

    risk_per_share = entry - stop
    resistance = row["resistance"]
    resistance2 = row["resistance2"]

    fallback_r_multiple = max(2.0, config.MIN_REWARD_RISK_RATIO + 0.2)
    if resistance is not None and resistance > entry * 1.01:
        target1 = resistance
    else:
        target1 = entry + fallback_r_multiple * risk_per_share

    if resistance2 is not None and resistance2 > target1 * 1.005:
        target2 = resistance2
    else:
        target2 = entry + 2.5 * risk_per_share

    reward_per_share = target1 - entry
    rr_ratio = reward_per_share / risk_per_share if risk_per_share > 0 else np.nan

    return {
        "entry": float(entry),
        "stop_loss": float(stop),
        "target1": float(target1),
        "target2": float(target2),
        "risk_per_share": float(risk_per_share),
        "reward_risk_ratio": float(rr_ratio),
    }
