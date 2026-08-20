"""Download (and locally cache) daily OHLCV data via yfinance.

Caching means a re-run on the same day reuses `data_cache/<SYMBOL>.csv`
instead of hitting the network again, and lets someone hand-drop a
pre-downloaded CSV into `data_cache/` for environments without live
internet access (the file just needs Date/Open/High/Low/Close/Volume
columns, one row per trading day).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def _cache_path(cache_dir: Path, symbol: str) -> Path:
    safe_name = symbol.replace("^", "IDX_").replace("&", "AND")
    return cache_dir / f"{safe_name}.csv"


def _is_cache_fresh(path: Path, max_age_hours: int = 20) -> bool:
    if not path.exists():
        return False
    mtime = dt.datetime.fromtimestamp(path.stat().st_mtime)
    return (dt.datetime.now() - mtime) < dt.timedelta(hours=max_age_hours)


def fetch_ohlcv(
    symbol: str,
    months: int,
    cache_dir: Path,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Return a DataFrame indexed by Date with Open/High/Low/Close/Volume.

    Tries the local cache first (unless force_refresh or stale), then falls
    back to yfinance. Raises RuntimeError with a clear message if neither
    source produces usable data -- callers should catch this per-symbol so
    one bad ticker doesn't abort the whole run.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cache_dir, symbol)

    if not force_refresh and _is_cache_fresh(path):
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        if set(REQUIRED_COLUMNS).issubset(df.columns) and len(df) > 0:
            return df[REQUIRED_COLUMNS]

    try:
        import yfinance as yf
    except ImportError as exc:
        raise RuntimeError(
            f"yfinance is not installed and no fresh cache exists for {symbol}"
        ) from exc

    end = dt.date.today()
    start = end - dt.timedelta(days=int(months * 30.5) + 10)

    raw = yf.download(
        symbol,
        start=start.isoformat(),
        end=end.isoformat(),
        interval="1d",
        auto_adjust=True,   # split/dividend-adjusted OHLC -- see README caveats
        progress=False,
    )

    if raw is None or raw.empty:
        # Fall back to a stale cache rather than failing outright, if one exists.
        if path.exists():
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            if set(REQUIRED_COLUMNS).issubset(df.columns) and len(df) > 0:
                return df[REQUIRED_COLUMNS]
        raise RuntimeError(f"No data returned by yfinance for {symbol}")

    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    # A row missing any of Open/High/Low/Close/Volume is an incomplete/not-yet-
    # finalized session (Yahoo sometimes publishes a partial trailing row for
    # a given symbol before its feed catches up) -- drop it rather than let a
    # NaN Close silently zero out every downstream indicator and mis-rank the
    # stock as "Avoid". This effectively rolls back to the latest genuinely
    # complete candle, consistent with the "use the latest completed candle"
    # rule applied elsewhere in this pipeline.
    raw = raw[REQUIRED_COLUMNS].dropna(subset=REQUIRED_COLUMNS)
    raw.index.name = "Date"
    raw.to_csv(path)
    return raw


def fetch_universe(symbols: list[str], months: int, cache_dir: Path, force_refresh: bool = False):
    """Fetch every symbol, returning (data: dict[symbol, df], errors: dict[symbol, str])."""
    data, errors = {}, {}
    for symbol in symbols:
        try:
            df = fetch_ohlcv(symbol, months, cache_dir, force_refresh)
            if len(df) < 220:
                errors[symbol] = f"Only {len(df)} trading days available (<220 needed for 200-SMA)"
                continue
            data[symbol] = df
        except Exception as exc:  # noqa: BLE001 - deliberately broad, per-symbol isolation
            errors[symbol] = str(exc)
    return data, errors
