#!/usr/bin/env python3
"""Quick live-price sanity check, run manually right before you execute a trade.

This is deliberately NOT part of the main analysis pipeline. run_analysis.py
works off yesterday's/today's completed daily candle by design -- that's the
correct basis for a 20-40 session swing-trading decision. This script exists
only to answer one narrow question right before you place an order: "has the
price already moved past the point where this trade still makes sense?"

It reads the entry/stop/target levels computed by the most recent
run_analysis.py run (auto-detected from swing_analysis_output/<date>/), fetches
a near-real-time quote for each symbol you ask about (via yfinance's
fast_info, ~15 min delayed for NSE), and flags anything that:
  - has already dropped through its stop-loss (stale entry, don't take it)
  - has gapped up too far above the entry zone (poor reward:risk now)
  - has already reached Target 1 (you'd be entering after the move, not before it)

Usage:
    python live_check.py                      # check every stock in the latest run's CSV
    python live_check.py DIVISLAB.NS GAIL.NS   # check just these
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import pandas as pd

import config

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "swing_analysis_output"


def _latest_run_csv() -> Path | None:
    """Each run_analysis.py run writes to swing_analysis_output/<data-date>/.
    Date-named folders (YYYY-MM-DD) sort correctly as plain strings, so the
    lexicographically-largest one is the most recent run."""
    if not OUTPUT_DIR.exists():
        return None
    dated_dirs = [p for p in OUTPUT_DIR.iterdir() if p.is_dir() and (p / "all_stocks_indicators.csv").exists()]
    if not dated_dirs:
        return None
    return max(dated_dirs, key=lambda p: p.name) / "all_stocks_indicators.csv"

GAP_THRESHOLD_PCT = 2.0  # matches the no-trade rule already documented in report.py


def fetch_live_price(symbol: str):
    """Best-effort near-real-time quote. Returns None if unavailable -- callers
    must handle that rather than assume a price always comes back."""
    try:
        import yfinance as yf
    except ImportError:
        return None

    try:
        price = yf.Ticker(symbol).fast_info.get("last_price")
        if price:
            return float(price)
    except Exception:
        pass

    try:
        hist = yf.Ticker(symbol).history(period="1d", interval="1m")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass

    return None


def check_symbol(symbol: str, row: pd.Series) -> dict:
    entry = row["entry"]
    stop = row["stop_loss"]
    target1 = row["target1"]
    live_price = fetch_live_price(symbol)

    if live_price is None:
        return {"symbol": symbol, "status": "NO LIVE PRICE", "live_price": None}

    gap_pct = (live_price - entry) / entry * 100

    # Buying at the live price, not the report's entry, changes both legs of
    # the trade: risk is now (live_price - stop), reward is now
    # (target1 - live_price). A stock can pass the stop/gap/target checks
    # below and still be a bad entry today if it's drifted close enough to
    # target1 (or far enough from entry) that the reward left on the table
    # no longer clears the same minimum bar a fresh screen would require.
    live_risk = live_price - stop
    live_rr = (target1 - live_price) / live_risk if live_risk > 0 else float("nan")

    if live_price <= stop:
        status = "STOP ALREADY HIT -- DO NOT ENTER"
    elif live_price >= target1:
        status = "ALREADY AT/PAST TARGET 1 -- SKIP (missed the move)"
    elif gap_pct > GAP_THRESHOLD_PCT:
        status = f"GAPPED UP {gap_pct:.1f}% -- SKIP (poor R:R now)"
    elif live_risk > 0 and live_rr < config.MIN_REWARD_RISK_RATIO:
        status = f"R:R DEGRADED TO {live_rr:.2f} -- SKIP (below {config.MIN_REWARD_RISK_RATIO} min)"
    else:
        status = "STILL VALID"

    time_stop_str = row.get("time_stop_date")
    time_stop_note = "n/a"
    if isinstance(time_stop_str, str) and time_stop_str not in ("nan", ""):
        try:
            days_left = (dt.date.fromisoformat(time_stop_str) - dt.date.today()).days
            time_stop_note = f"{time_stop_str} ({days_left}d left)" if days_left >= 0 else f"{time_stop_str} (PASSED)"
        except ValueError:
            pass

    return {
        "symbol": symbol,
        "status": status,
        "live_price": live_price,
        "entry": entry,
        "stop": stop,
        "target1": target1,
        "gap_pct": gap_pct,
        "time_stop": time_stop_note,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("symbols", nargs="*", help="Symbols to check (default: every row in the latest run's CSV)")
    args = parser.parse_args()

    csv_path = _latest_run_csv()
    if csv_path is None:
        print(f"FATAL: no run found under {OUTPUT_DIR} -- run run_analysis.py first.", file=sys.stderr)
        sys.exit(1)
    print(f"Using {csv_path}\n")

    df = pd.read_csv(csv_path).set_index("symbol")
    symbols = args.symbols or list(df.index)

    print(f"{'Symbol':<15} {'Status':<38} {'Live':>10} {'Entry':>10} {'Stop':>10} {'Target1':>10} {'Gap%':>7}  {'Time-Stop'}")
    print("-" * 125)
    for symbol in symbols:
        if symbol not in df.index:
            print(f"{symbol:<15} not found in {csv_path.name} -- rerun run_analysis.py first")
            continue
        result = check_symbol(symbol, df.loc[symbol])
        if result["live_price"] is None:
            print(f"{result['symbol']:<15} {result['status']:<38} (could not fetch a live quote)")
        else:
            print(
                f"{result['symbol']:<15} {result['status']:<38} {result['live_price']:>10.2f} "
                f"{result['entry']:>10.2f} {result['stop']:>10.2f} {result['target1']:>10.2f} {result['gap_pct']:>6.1f}%  "
                f"{result['time_stop']}"
            )

    print("\nNote: quotes are near-real-time via yfinance, typically ~15 min delayed for NSE -- "
          "treat this as a sanity check, not an execution-grade feed. Time-stop dates approximate "
          "trading days as Mon-Fri and don't account for NSE holidays.")


if __name__ == "__main__":
    main()
