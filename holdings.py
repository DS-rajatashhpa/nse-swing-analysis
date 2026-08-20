"""Evaluate existing holdings (e.g. from Groww or any other broker) against
the same technical framework used to screen new trades.

There is no public Groww API for individual read-only/algo access (unlike
Zerodha's Kite Connect or Upstox's API), so this can't pull your positions
live from the app. Instead it reads a manually maintained CSV --
`current_holdings.csv` -- that you update yourself when you buy or sell (see
README). Never commit that file: it's your real position data, and
`.gitignore` already excludes it.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import analysis
import config
import data_fetch

BASE_DIR = Path(__file__).resolve().parent
HOLDINGS_CSV = BASE_DIR / "current_holdings.csv"
CACHE_DIR = BASE_DIR / "data_cache"

REQUIRED_COLUMNS = {"symbol", "quantity", "buy_price", "buy_date"}


def load_holdings(path: Path = HOLDINGS_CSV) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=list(REQUIRED_COLUMNS))
    df = pd.read_csv(path)
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"{path.name} is missing required columns: {missing}")
    return df


def _recommend_action(row: dict, buy_price: float) -> tuple[str, str]:
    """Simple, explainable rules for an *existing* position -- deliberately
    not a re-run of the full 0-100 scoring model, which is calibrated for
    picking new entries, not managing open ones."""
    close = row["close"]
    setup = row["setup_type"]

    if setup == "Downtrend":
        return "EXIT", "Trend has broken down (price < 50SMA < 200SMA) -- the technical thesis is gone."
    if close < row["sma50"] and close < buy_price:
        return "EXIT", "Below both your buy price and the 50-day SMA -- whatever justified the trade has failed."
    if setup == "Extended Breakout (Chasing)" or row["rsi"] > 75:
        return "TRIM", f"RSI {row['rsi']:.1f} is overbought -- consider booking partial profits here."
    if setup in ("Breakout", "Pullback in Uptrend"):
        # classify_setup already encodes the relevant trend requirement for
        # each of these (Pullback in Uptrend requires close>50SMA>200SMA;
        # Breakout requires close>50SMA) -- re-checking the full compound
        # condition here was redundant and produced a misleading "faded"
        # message on a Breakout that hadn't actually faded at all.
        return "HOLD", f"Setup still reads '{setup}' with no breakdown signal -- structure supports staying in."
    return "MONITOR", f"Setup has cooled to '{setup}' -- no breakdown, but no fresh conviction either; watch closely."


def evaluate_holdings(holdings_df: pd.DataFrame, nifty_df: pd.DataFrame, universe_rows: dict | None = None) -> list[dict]:
    """universe_rows: optional {symbol: row} from the current run's full
    universe scan, reused so held stocks already in config.UNIVERSE don't
    get re-fetched and re-computed a second time."""
    universe_rows = universe_rows or {}
    results = []

    for _, h in holdings_df.iterrows():
        symbol = str(h["symbol"]).strip()
        qty = float(h["quantity"])
        buy_price = float(h["buy_price"])
        buy_date = h["buy_date"]

        row = universe_rows.get(symbol)
        if row is None:
            try:
                df = data_fetch.fetch_ohlcv(symbol, config.LOOKBACK_MONTHS, CACHE_DIR)
                row = analysis.compute_stock_metrics(symbol, df, nifty_df)
            except Exception as exc:  # noqa: BLE001
                results.append({"symbol": symbol, "error": str(exc)})
                continue

        current_price = row["close"]
        pnl_pct = (current_price - buy_price) / buy_price * 100
        pnl_amount = (current_price - buy_price) * qty
        action, reason = _recommend_action(row, buy_price)

        results.append({
            "symbol": symbol,
            "quantity": qty,
            "buy_price": buy_price,
            "buy_date": buy_date,
            "current_price": current_price,
            "pnl_pct": round(pnl_pct, 2),
            "pnl_amount": round(pnl_amount, 2),
            "setup_type": row["setup_type"],
            "rsi": row["rsi"],
            "action": action,
            "reason": reason,
        })

    return results
