"""Technical indicator calculations built on pandas/numpy only.

We avoid the third-party `ta` package because it fails to build in some
sandboxed environments (broken setuptools/distutils interaction). Wilder-style
smoothing is approximated with `ewm(alpha=1/period, adjust=False)`, which is
the standard approach used internally by most TA libraries and converges to
the textbook Wilder value within a handful of periods -- immaterial once you
have 18 months of daily history and only read the most recent value.
"""

import numpy as np
import pandas as pd


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    result = 100 - (100 / (1 + rs))
    return result.fillna(100)  # avg_loss == 0 -> maximally overbought


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def true_range(df: pd.DataFrame) -> pd.Series:
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    ranges = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    )
    return ranges.max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tr = true_range(df)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low = df["High"], df["Low"]
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr_smooth = true_range(df).ewm(alpha=1 / period, adjust=False).mean()
    plus_dm_smooth = pd.Series(plus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean()
    minus_dm_smooth = pd.Series(minus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean()

    plus_di = 100 * (plus_dm_smooth / tr_smooth.replace(0, np.nan))
    minus_di = 100 * (minus_dm_smooth / tr_smooth.replace(0, np.nan))

    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_series = dx.ewm(alpha=1 / period, adjust=False).mean()
    return adx_series.fillna(0), plus_di.fillna(0), minus_di.fillna(0)


def bollinger_bands(series: pd.Series, window: int = 20, num_std: float = 2.0):
    """Return (upper, middle, lower, percent_b). percent_b is where price sits
    within the band: 0 = at the lower band, 1 = at the upper band, can exceed
    [0, 1] on a strong move.
    """
    mid = sma(series, window)
    std = series.rolling(window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    band_width = (upper - lower).replace(0, np.nan)
    percent_b = (series - lower) / band_width
    return upper, mid, lower, percent_b


def supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0):
    """Return (line, direction). direction is +1 (uptrend, line acts as
    support below price) or -1 (downtrend, line acts as resistance above
    price). Standard iterative Supertrend -- inherently stateful/recursive
    (each bar's band depends on whether the prior close broke it), so unlike
    the other indicators here it can't be vectorized away.
    """
    atr_val = atr(df, period)
    hl2 = (df["High"] + df["Low"]) / 2
    basic_upper = hl2 + multiplier * atr_val
    basic_lower = hl2 - multiplier * atr_val
    close = df["Close"]

    final_upper = basic_upper.copy()
    final_lower = basic_lower.copy()
    line = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=int)

    for i in range(len(df)):
        if i == 0:
            final_upper.iloc[i] = basic_upper.iloc[i]
            final_lower.iloc[i] = basic_lower.iloc[i]
            direction.iloc[i] = 1
            line.iloc[i] = final_lower.iloc[i]
            continue

        if basic_upper.iloc[i] < final_upper.iloc[i - 1] or close.iloc[i - 1] > final_upper.iloc[i - 1]:
            final_upper.iloc[i] = basic_upper.iloc[i]
        else:
            final_upper.iloc[i] = final_upper.iloc[i - 1]

        if basic_lower.iloc[i] > final_lower.iloc[i - 1] or close.iloc[i - 1] < final_lower.iloc[i - 1]:
            final_lower.iloc[i] = basic_lower.iloc[i]
        else:
            final_lower.iloc[i] = final_lower.iloc[i - 1]

        if direction.iloc[i - 1] == 1 and close.iloc[i] < final_lower.iloc[i]:
            direction.iloc[i] = -1
        elif direction.iloc[i - 1] == -1 and close.iloc[i] > final_upper.iloc[i]:
            direction.iloc[i] = 1
        else:
            direction.iloc[i] = direction.iloc[i - 1]

        line.iloc[i] = final_lower.iloc[i] if direction.iloc[i] == 1 else final_upper.iloc[i]

    return line, direction


def resample_weekly(df: pd.DataFrame) -> pd.DataFrame:
    """Resample daily OHLCV to weekly bars, week ending Friday (NSE trading week)."""
    weekly = df.resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    )
    return weekly.dropna(subset=["Open", "High", "Low", "Close"])


def slope_pct(series: pd.Series, lookback: int = 5) -> float:
    """% change in a moving-average series over the last `lookback` sessions
    -- a simple, interpretable stand-in for "how steep is this trend line
    right now". Positive and large = accelerating up; near zero = flattening;
    negative = rolling over."""
    if len(series) <= lookback:
        return float("nan")
    prev = series.iloc[-1 - lookback]
    if prev == 0 or pd.isna(prev):
        return float("nan")
    return float((series.iloc[-1] - prev) / abs(prev) * 100)


def classify_candle(df: pd.DataFrame, atr_series: pd.Series) -> dict:
    """Classify the most recent daily candle using standard, widely-used
    heuristic definitions (not backtested against this specific universe --
    treat as a confirming/disqualifying signal, not a precision instrument).

    Returns booleans for the specific patterns plus a coarse label and a
    single `weak` flag (Doji / Shooting Star / upper-wick-dominant) that's
    the one meant to gate breakout quality.
    """
    o, h, l, c = df["Open"].iloc[-1], df["High"].iloc[-1], df["Low"].iloc[-1], df["Close"].iloc[-1]
    prev_o, prev_c = df["Open"].iloc[-2], df["Close"].iloc[-2]

    body = abs(c - o)
    rng = h - l
    body_pct = body / rng if rng > 0 else 0.0
    upper_wick = h - max(c, o)
    lower_wick = min(c, o) - l
    is_bullish = c > o

    doji = body_pct < 0.1
    shooting_star = body_pct < 0.35 and upper_wick >= 2 * max(body, 1e-9) and lower_wick <= 0.3 * rng
    upper_wick_dominant = upper_wick > body

    marubozu = body_pct >= 0.9 and is_bullish
    bullish_engulfing = is_bullish and prev_c < prev_o and o <= prev_c and c >= prev_o

    avg_atr = float(atr_series.iloc[-1]) if len(atr_series) else 0.0
    large_bullish_candle = is_bullish and body_pct >= 0.6 and avg_atr > 0 and body >= avg_atr

    avg_range_20 = float((df["High"] - df["Low"]).tail(20).mean())
    wide_range_breakout = is_bullish and avg_range_20 > 0 and rng >= 1.5 * avg_range_20

    strong_bullish = marubozu or bullish_engulfing or large_bullish_candle or wide_range_breakout
    weak = doji or shooting_star or upper_wick_dominant

    if marubozu:
        label = "Marubozu"
    elif bullish_engulfing:
        label = "Bullish Engulfing"
    elif wide_range_breakout:
        label = "Wide Range Breakout"
    elif large_bullish_candle:
        label = "Large Bullish Candle"
    elif doji:
        label = "Doji"
    elif shooting_star:
        label = "Shooting Star"
    elif upper_wick_dominant:
        label = "Upper Wick Dominant"
    else:
        label = "Neutral"

    return {
        "candle_pattern": label,
        "candle_strong_bullish": bool(strong_bullish),
        "candle_weak": bool(weak),
    }
