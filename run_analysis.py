#!/usr/bin/env python3
"""Main entry point: fetch data, compute indicators/scores, build portfolios,
render charts, and write the CSV + swing_report.md into swing_analysis_output/.

Usage:
    python run_analysis.py [--force-refresh] [--top-n 10] [--chart-n 5]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

import charts
import config
import data_fetch
import holdings
import report
from analysis import compute_stock_metrics
from scoring import score_stock

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "swing_analysis_output"
CACHE_DIR = BASE_DIR / "data_cache"


def _load_previous_run(current_date: str) -> dict:
    """{symbol: row} from the most recent dated run strictly before
    current_date, or {} if none exists (e.g. the very first run). Used only
    for the report's run-over-run score delta -- purely informational, never
    affects any computed score."""
    if not OUTPUT_DIR.exists():
        return {}
    candidates = [
        p for p in OUTPUT_DIR.iterdir()
        if p.is_dir() and p.name < current_date and (p / "all_stocks_indicators.csv").exists()
    ]
    if not candidates:
        return {}
    prev_dir = max(candidates, key=lambda p: p.name)
    prev_df = pd.read_csv(prev_dir / "all_stocks_indicators.csv")
    return {row["symbol"]: row.to_dict() for _, row in prev_df.iterrows()}


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--force-refresh", action="store_true", help="ignore local cache, re-download everything")
    p.add_argument("--top-n", type=int, default=10, help="how many stocks to detail in the report")
    p.add_argument("--chart-n", type=int, default=5, help="how many top stocks to chart")
    return p.parse_args()


def main():
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    symbols = list(config.UNIVERSE.keys())
    print(f"Fetching {len(symbols)} symbols + benchmark ({config.BENCHMARK}), "
          f"{config.LOOKBACK_MONTHS} months of daily OHLCV...")

    stock_data, errors = data_fetch.fetch_universe(symbols, config.LOOKBACK_MONTHS, CACHE_DIR, args.force_refresh)
    nifty_data, nifty_errors = data_fetch.fetch_universe(
        [config.BENCHMARK], config.LOOKBACK_MONTHS, CACHE_DIR, args.force_refresh
    )

    if config.BENCHMARK not in nifty_data:
        print(f"FATAL: could not fetch benchmark {config.BENCHMARK}: "
              f"{nifty_errors.get(config.BENCHMARK, 'unknown error')}", file=sys.stderr)
        sys.exit(1)

    nifty_df = nifty_data[config.BENCHMARK]

    if not stock_data:
        print("FATAL: no stock data could be fetched for any symbol in the universe.", file=sys.stderr)
        print("Per-symbol errors:", file=sys.stderr)
        for sym, msg in errors.items():
            print(f"  {sym}: {msg}", file=sys.stderr)
        sys.exit(1)

    rows = []
    for symbol, df in stock_data.items():
        try:
            row = compute_stock_metrics(symbol, df, nifty_df)
            row.update(score_stock(row))
            rows.append(row)
        except Exception as exc:  # noqa: BLE001
            errors[symbol] = f"metric computation failed: {exc}"

    if not rows:
        print("FATAL: metric computation failed for every fetched symbol.", file=sys.stderr)
        sys.exit(1)

    # Data-date consistency check.
    date_counts = Counter(pd.Timestamp(r["date"]).date() for r in rows)
    modal_date = date_counts.most_common(1)[0][0]
    stale_symbols = [r["symbol"] for r in rows if pd.Timestamp(r["date"]).date() != modal_date]

    rows.sort(key=lambda r: r["score_total"], reverse=True)
    top_rows = rows[: args.top_n]

    # --- Existing holdings (current_holdings.csv, if present) -------------
    universe_rows_by_symbol = {r["symbol"]: r for r in rows}
    holdings_df = holdings.load_holdings()
    held_symbols = set(holdings_df["symbol"].astype(str).str.strip()) if not holdings_df.empty else set()
    holdings_results = holdings.evaluate_holdings(holdings_df, nifty_df, universe_rows_by_symbol) if not holdings_df.empty else []

    from portfolio import build_portfolios
    portfolio_a, portfolio_b, _eligible = build_portfolios(rows, held_symbols=held_symbols)

    # --- Each run gets its own dated folder -- never overwrites a prior
    # day's report, so you can look back at what a report said versus what
    # actually happened. Re-running on the same data date updates that
    # date's folder rather than piling up duplicates from the same day.
    run_dir = OUTPUT_DIR / str(modal_date)
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"Writing this run's outputs to {run_dir}")

    previous_rows = _load_previous_run(str(modal_date))

    # --- CSV export -------------------------------------------------------
    csv_df = pd.DataFrame(rows)
    csv_path = run_dir / "all_stocks_indicators.csv"
    csv_df.to_csv(csv_path, index=False)
    print(f"Wrote {csv_path}")

    # --- Charts for the top N ---------------------------------------------
    chart_dir = run_dir / "charts"
    for row in top_rows[: args.chart_n]:
        try:
            company = config.UNIVERSE.get(row["symbol"], (row["symbol"], ""))[0]
            path = charts.render_stock_chart(row["symbol"], company, stock_data[row["symbol"]], row, chart_dir)
            print(f"Wrote chart {path}")
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: chart failed for {row['symbol']}: {exc}", file=sys.stderr)
        try:
            company = config.UNIVERSE.get(row["symbol"], (row["symbol"], ""))[0]
            weekly_path = charts.render_weekly_chart(row["symbol"], company, stock_data[row["symbol"]], chart_dir)
            if weekly_path:
                print(f"Wrote weekly chart {weekly_path}")
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: weekly chart failed for {row['symbol']}: {exc}", file=sys.stderr)

    # --- Markdown report ----------------------------------------------------
    report_path = run_dir / "swing_report.md"
    report.render_report(
        report_path,
        data_date=str(modal_date),
        ranked_rows=rows,
        top10=top_rows,
        portfolio_a=portfolio_a,
        portfolio_b=portfolio_b,
        errors=errors,
        stale_symbols=stale_symbols,
        holdings_results=holdings_results,
        previous_rows=previous_rows,
    )
    print(f"Wrote {report_path}")

    report.print_summary(str(modal_date), top_rows, portfolio_a, portfolio_b, rows)
    report.print_holdings_summary(holdings_results)


if __name__ == "__main__":
    main()
