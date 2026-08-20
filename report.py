"""Markdown report generation (swing_report.md) and the compact stdout summary."""

from __future__ import annotations

from pathlib import Path

import numpy as np

import analysis
import config


def _fmt(x, decimals=2):
    if x is None:
        return "n/a"
    try:
        if isinstance(x, float) and x != x:  # NaN
            return "n/a"
        return f"{x:,.{decimals}f}"
    except (TypeError, ValueError):
        return str(x)


def _holding_period(setup_type: str) -> str:
    min_s, max_s = analysis.SETUP_HOLDING_SESSIONS.get(setup_type, (0, 30))
    weeks = f"{min_s // 5}-{max_s // 5}" if min_s else f"up to {max_s // 5}"

    if setup_type == "Downtrend":
        return "No trade"
    if setup_type == "Consolidation":
        return f"Wait for trigger; {weeks} weeks if it resolves ({max_s} sessions)"
    if setup_type == "Mixed / No Clear Setup":
        return f"No trade / observe only (would be {weeks} weeks if it resolves)"
    if setup_type == "Possible Reversal":
        return f"{weeks} weeks, reassess quickly if thesis fails ({min_s}-{max_s} sessions)"
    return f"{weeks} weeks ({min_s}-{max_s} sessions)"


def _bullish_reason(row: dict) -> str:
    bits = []
    if row["close"] > row["sma50"] > row["sma200"]:
        bits.append("intact multi-timeframe uptrend (price > 50SMA > 200SMA)")
    if row["rs20_vs_nifty"] > 0:
        bits.append(f"outperforming NIFTY by {row['rs20_vs_nifty']:.1f}pp over 20 sessions")
    if row["setup_type"] in ("Breakout", "Extended Breakout (Chasing)"):
        bits.append("breaking out of its 20-day range on above-average volume")
    if row["setup_type"] == "Pullback in Uptrend":
        bits.append("healthy pullback toward EMA20/SMA50 support within an uptrend")
    if row["macd_hist"] > 0:
        bits.append("MACD histogram positive")
    return "; ".join(bits) if bits else "Meets minimum trend/momentum thresholds"


def _main_risk(row: dict) -> str:
    bits = []
    if row["setup_type"] == "Extended Breakout (Chasing)":
        bits.append(f"RSI {row['rsi']:.1f} is already above 75 near a high -- this is chasing an "
                     "extended move, not a fresh entry; poor risk:reward to buy here even though the "
                     "breakout structure looks real")
    elif row["rsi"] > 68:
        bits.append("RSI already elevated, limited room before overbought")
    if row["atr_pct"] > 4:
        bits.append(f"high volatility (ATR {row['atr_pct']:.1f}% of price)")
    if row["vol_ratio"] < 1.0:
        bits.append("recent volume below its 20-day average")
    if row["reward_risk_ratio"] < 2.2:
        bits.append("reward-to-risk is adequate but not generous")
    if not bits:
        bits.append("Broad market drawdown or sector-specific news risk")
    return "; ".join(bits)


SCORE_COMPONENTS = [
    ("Trend", "score_trend", 25),
    ("Momentum", "score_momentum", 20),
    ("Relative Strength", "score_relative_strength", 15),
    ("Volume", "score_volume", 10),
    ("Setup Quality", "score_setup_quality", 15),
    ("Reward-to-Risk", "score_rr", 10),
    ("Volatility & Liquidity", "score_volatility_liquidity", 5),
]

# Penalties have no positive max -- they only ever subtract. Kept separate
# from SCORE_COMPONENTS so the breakdown table's "/max" column stays
# meaningful (a penalty has no ceiling to show).
PENALTY_COMPONENTS = [
    ("Extended Move (> EMA20)", "score_extended_move"),
]


def build_score_breakdown(row: dict) -> str:
    lines = ["```", f"Score Breakdown (model v{row.get('scoring_version', '1.0')})", ""]
    for label, key, max_val in SCORE_COMPONENTS:
        lines.append(f"{label:<24} {row[key]:>5.1f} / {max_val}")
    for label, key in PENALTY_COMPONENTS:
        lines.append(f"{label:<24} {row.get(key, 0.0):>5.1f}   (penalty)")
    lines.append("-" * 40)
    lines.append(f"{'Total':<24} {row['score_total']:>5.1f} / 100")
    lines.append("```")
    return "\n".join(lines)


def build_score_delta(row: dict, prev_row: dict | None) -> str:
    """Component-by-component change versus the most recent prior dated run,
    if one exists. Pure reporting -- doesn't affect the score itself.

    Uses .get() defensively: prev_row may come from a CSV written by an
    older scoring version that lacks a column the current version has (e.g.
    score_extended_move didn't exist before v2.0) -- treat missing as 0
    rather than crashing on a version boundary.
    """
    if prev_row is None:
        return ""
    total_delta = row["score_total"] - prev_row.get("score_total", 0.0)
    prev_date = prev_row.get("date", "previous run")
    prev_version = prev_row.get("scoring_version", "1.0")
    version_note = ""
    if prev_version != row.get("scoring_version", "1.0"):
        version_note = f" -- NOTE: scoring model changed (v{prev_version} -> v{row.get('scoring_version')}), some of this delta is rule changes, not market movement"
    lines = ["```", f"Change since {prev_date}: {total_delta:+.1f} points{version_note}", ""]
    for label, key, _max_val in SCORE_COMPONENTS:
        delta = row.get(key, 0.0) - prev_row.get(key, 0.0)
        lines.append(f"{label:<24} {delta:+.1f}")
    for label, key in PENALTY_COMPONENTS:
        delta = row.get(key, 0.0) - prev_row.get(key, 0.0)
        lines.append(f"{label:<24} {delta:+.1f}")
    lines.append("```")
    return "\n".join(lines)


def build_rules_checklist(row: dict) -> str:
    """Plain pass/fail view of the same underlying data already in the
    score -- exists so 'why did this score/grade change' doesn't require
    manually diffing CSV rows."""
    adx_confirmed = row["adx"] >= 20 and (row["adx"] > row.get("adx_prev3", row["adx"]) or row["adx"] >= 30)
    resistance = row.get("resistance")
    resistance_broken = resistance is None or row["close"] > resistance
    near_20d_high = row["close"] >= row["high20"] * 0.99
    checks = [
        ("Near 20-day high (within 1% of it)", near_20d_high),
        ("Resistance level broken", resistance_broken),
        ("Weekly uptrend (close > 20W EMA)", row["weekly_trend"] == "Up"),
        ("Price above 50 SMA", row["close"] > row["sma50"]),
        ("Price above 200 SMA", row["close"] > row["sma200"]),
        ("20 EMA above 50 SMA", row["ema20"] > row["sma50"]),
        ("Volume at least 1.5x 20-day average", row["vol_ratio"] >= 1.5),
        ("MACD histogram positive", row["macd_hist"] > 0),
        ("ADX confirmed (rising, or already >= 30)", adx_confirmed),
        ("Supertrend bullish", row["supertrend_direction"] == "Up"),
        ("Candle not weak (no Doji/Shooting Star/dominant upper wick)", not row.get("candle_weak", False)),
    ]
    passed = [name for name, ok in checks if ok]
    failed = [name for name, ok in checks if not ok]

    warnings = []
    if row["rsi"] > 75:
        warnings.append(f"RSI {row['rsi']:.1f} is extended/overbought (>75)")
    elif row["rsi"] > 68:
        warnings.append(f"RSI {row['rsi']:.1f} is elevated -- limited room before overbought")
    if row["dist_ema20_pct"] > 8:
        warnings.append(f"Price is {row['dist_ema20_pct']:.1f}% above EMA20 -- may already be extended")
    if row["setup_type"] == "Extended Breakout (Chasing)":
        warnings.append("Classified as chasing an overbought move, not a fresh breakout")
    if row.get("candle_weak"):
        warnings.append(f"Latest candle is a {row.get('candle_pattern', 'weak pattern')} -- indecisive, not a confirming candle")
    if not np.isnan(row.get("vol_ratio_5d", np.nan)) and row.get("vol_ratio", 0) >= 1.5 and row.get("vol_ratio_5d", 0) < 1.1:
        warnings.append(
            f"Today's volume ({row['vol_ratio']:.2f}x) looks strong but the 5-day average is only "
            f"{row['vol_ratio_5d']:.2f}x 20-day -- may be a one-day spike, not sustained accumulation"
        )

    lines = ["**Passed:**"]
    lines += [f"- ✓ {name}" for name in passed] if passed else ["- (none)"]
    lines.append("\n**Not met:**")
    lines += [f"- ✗ {name}" for name in failed] if failed else ["- (none)"]
    if warnings:
        lines.append("\n**Warnings:**")
        lines += [f"- ! {w}" for w in warnings]

    lines.append(
        f"\n*Candle: {row.get('candle_pattern', 'n/a')} | "
        f"5-day/20-day volume: {row.get('vol_ratio_5d', float('nan')):.2f}x | "
        f"EMA20/SMA50/EMA100 slope (5-session): "
        f"{row.get('ema20_slope_pct', float('nan')):+.1f}% / "
        f"{row.get('sma50_slope_pct', float('nan')):+.1f}% / "
        f"{row.get('ema100_slope_pct', float('nan')):+.1f}%*"
    )
    return "\n".join(lines)


def build_top10_table(rows: list[dict]) -> str:
    header = (
        "| Rank | Symbol | Score | Grade | Setup | RSI | MACD | ADX | Supertrend | Weekly | RS vs Nifty | Vol Ratio | "
        "Entry | Stop | Target 1 | Target 2 | R:R |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    lines = []
    for i, r in enumerate(rows, 1):
        macd_status = "Bullish" if r["macd_hist"] > 0 else "Bearish"
        lines.append(
            f"| {i} | {r['symbol']} | {r['score_total']:.1f} | {r['grade']} | {r['setup_type']} | "
            f"{r['rsi']:.1f} | {macd_status} | {r['adx']:.1f} | {r['supertrend_direction']} | {r['weekly_trend']} | "
            f"{r['rs20_vs_nifty']:.1f}pp | {r['vol_ratio']:.2f}x | {_fmt(r['entry'])} | {_fmt(r['stop_loss'])} | "
            f"{_fmt(r['target1'])} | {_fmt(r['target2'])} | {r['reward_risk_ratio']:.2f} |"
        )
    return header + "\n".join(lines)


def build_full_ranked_table(rows: list[dict]) -> str:
    header = "| Rank | Symbol | Company | Close | Score | Grade | Setup |\n|---|---|---|---|---|---|---|\n"
    lines = []
    for i, r in enumerate(rows, 1):
        company = config.UNIVERSE.get(r["symbol"], (r["symbol"], ""))[0]
        lines.append(f"| {i} | {r['symbol']} | {company} | {_fmt(r['close'])} | {r['score_total']:.1f} | {r['grade']} | {r['setup_type']} |")
    return header + "\n".join(lines)


def build_top10_detail(rows: list[dict], previous_rows: dict | None = None) -> str:
    previous_rows = previous_rows or {}
    sections = []
    for i, r in enumerate(rows, 1):
        company = config.UNIVERSE.get(r["symbol"], (r["symbol"], ""))[0]
        macd_status = f"{'Bullish' if r['macd_hist'] > 0 else 'Bearish'} (hist {r['macd_hist']:.2f})"
        delta_section = build_score_delta(r, previous_rows.get(r["symbol"]))
        sections.append(f"""
### {i}. {r['symbol']} — {company}

| Field | Value |
|---|---|
| Current price | {_fmt(r['close'])} |
| Technical score | {r['score_total']:.1f} / 100 ({r['grade']}) |
| Setup type | {r['setup_type']} |
| Trend status | {"Uptrend" if r['close'] > r['sma50'] > r['sma200'] else ("Downtrend" if r['close'] < r['sma50'] < r['sma200'] else "Mixed")} |
| RSI(14) | {r['rsi']:.1f} |
| MACD status | {macd_status} |
| ADX(14) / +DI / -DI | {r['adx']:.1f} / {r['plus_di']:.1f} / {r['minus_di']:.1f} |
| Bollinger %B (20,2) | {r['bb_percent_b']:.2f} |
| Supertrend | {r['supertrend_direction']} ({_fmt(r['supertrend'])}) |
| Weekly trend (vs 20W EMA) | {r['weekly_trend']} |
| RS vs NIFTY (20d / 60d) | {r['rs20_vs_nifty']:.1f}pp / {r['rs60_vs_nifty']:.1f}pp |
| Volume ratio (latest / 20d avg) | {r['vol_ratio']:.2f}x |
| Suggested entry zone | {_fmt(r['entry'])} |
| Stop-loss | {_fmt(r['stop_loss'])} |
| Target 1 | {_fmt(r['target1'])} |
| Target 2 | {_fmt(r['target2'])} |
| Expected holding period | {_holding_period(r['setup_type'])} |
| Time-stop (exit by, if Target 1 not yet hit) | {r['time_stop_date'] if r['time_stop_date'] else 'n/a -- no trade'} |
| Reward-to-risk | {r['reward_risk_ratio']:.2f} : 1 |
| Main bullish reason | {_bullish_reason(r)} |
| Main risk | {_main_risk(r)} |

{build_score_breakdown(r)}
{delta_section}

{build_rules_checklist(r)}
""")
    return "\n".join(sections)


def build_portfolio_section(portfolio: dict) -> str:
    lines = [f"### {portfolio['name']}\n"]
    if not portfolio["picks"]:
        lines.append("No stocks currently meet the eligibility bar (grade A/B, R:R >= "
                      f"{config.MIN_REWARD_RISK_RATIO}, not in a downtrend). **No capital deployed.**\n")
        return "\n".join(lines)

    lines.append("| Symbol | Sector | Grade | Entry | Stop | Qty | Cost (Rs) | Risk (Rs) | R:R | Time-Stop |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for p in portfolio["picks"]:
        lines.append(
            f"| {p['symbol']} | {p['sector']} | {p['grade']} | {_fmt(p['entry'])} | {_fmt(p['stop_loss'])} | "
            f"{p['qty']} | {_fmt(p['cost'])} | {_fmt(p['risk_amount'])} | {p['reward_risk_ratio']:.2f} | "
            f"{p['time_stop_date'] if p['time_stop_date'] else 'n/a'} |"
        )
    pct_allocated = portfolio["capital_allocated"] / portfolio["total_capital"] * 100
    lines.append(
        f"\nCapital allocated: Rs {portfolio['capital_allocated']:,.0f} ({pct_allocated:.1f}%). "
        f"Cash remaining: Rs {portfolio['capital_remaining']:,.0f}."
    )
    return "\n".join(lines)


def build_holdings_section(holdings_results: list[dict]) -> str:
    if not holdings_results:
        return ""

    lines = [
        "## Your Existing Holdings\n",
        "Evaluated against today's technicals -- not a re-run of the new-entry scoring model, "
        "just a hold/trim/exit read on positions you already have open. See "
        "`current_holdings.csv` to add/update positions.\n",
        "| Symbol | Qty | Buy Price | Current | P&L% | P&L (Rs) | Setup Today | RSI | Action | Reason |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for h in holdings_results:
        if "error" in h:
            lines.append(f"| {h['symbol']} | - | - | - | - | - | - | - | **DATA ERROR** | {h['error']} |")
            continue
        lines.append(
            f"| {h['symbol']} | {h['quantity']:.0f} | {_fmt(h['buy_price'])} | {_fmt(h['current_price'])} | "
            f"{h['pnl_pct']:+.1f}% | {_fmt(h['pnl_amount'])} | {h['setup_type']} | {h['rsi']:.1f} | "
            f"**{h['action']}** | {h['reason']} |"
        )
    return "\n".join(lines) + "\n\n---\n"


def print_holdings_summary(holdings_results: list[dict]):
    if not holdings_results:
        return
    print("\nEXISTING HOLDINGS:")
    for h in holdings_results:
        if "error" in h:
            print(f"  {h['symbol']}: DATA ERROR -- {h['error']}")
            continue
        print(f"  {h['symbol']}: {h['action']} (P&L {h['pnl_pct']:+.1f}%, setup: {h['setup_type']}) -- {h['reason']}")


def render_report(
    out_path: Path,
    data_date: str,
    ranked_rows: list[dict],
    top10: list[dict],
    portfolio_a: dict,
    portfolio_b: dict,
    errors: dict,
    stale_symbols: list[str],
    holdings_results: list[dict] | None = None,
    previous_rows: dict | None = None,
):
    avoid_list = [r["symbol"] for r in ranked_rows if r["grade"] == "Avoid"]
    holdings_section = build_holdings_section(holdings_results or [])

    content = f"""# NSE Swing Trading Analysis

**Data date (latest completed daily candle):** {data_date}
**Capital:** Rs {config.CAPITAL:,.0f} | **Risk profile:** Moderate | **Horizon:** ~20-40 trading sessions

This report separates **objective calculations** (indicators, returns, ratios -- all
in `all_stocks_indicators.csv`) from **interpretation**
(setup classification, scores, trade plans). Nothing here is a guarantee of
future performance; treat scores as a ranked screen, not a certainty.

---

{holdings_section}
## Ranked Universe

{build_full_ranked_table(ranked_rows)}

---

## Top 10 — Detailed Analysis

{build_top10_detail(top10, previous_rows)}

---

## Top 10 — Summary Table

{build_top10_table(top10)}

---

## Model Portfolios (Rs {config.CAPITAL:,.0f} capital)

Rules applied: max 40% in any one stock, max 1% of capital risked per trade,
sector diversification within each portfolio, cash held back rather than
force-deployed when setups don't qualify.

{build_portfolio_section(portfolio_a)}

{build_portfolio_section(portfolio_b)}

---

## No-Trade Conditions

Skip a name (regardless of score) if any of the following hold at execution time:
- Price has gapped up more than ~2% above the suggested entry zone (poor reward-to-risk on a chase).
- The stock's setup has degraded to "Downtrend", "Mixed / No Clear Setup", or "Extended Breakout (Chasing)"
  between this report and execution -- the last one especially: a stock can flip into this state simply by
  running up further after the report was generated, even if nothing else changed.
- Reward-to-risk on the current chart falls below {config.MIN_REWARD_RISK_RATIO}:1.
- Broader market (NIFTY 50) is below its own 50-day SMA on the day of entry -- swing longs have a structural
  headwind in a falling index regardless of individual stock setup.
- Any stock flagged as **Avoid** below 50: {", ".join(avoid_list) if avoid_list else "(none in this run)"}.

## Time-Based Exit Rule

Every trade plan above includes a **time-stop** date -- the deadline for the position to have
reached Target 1. This is not a prediction of when the move will happen; there is no way to know
that. It is a discipline rule: if the time-stop date arrives and Target 1 hasn't been hit (and the
price-based stop-loss hasn't been hit either), **exit at market regardless of price**. A trade that
hasn't confirmed its thesis within its expected window is tying up capital and risk for a setup that
isn't working, even if it hasn't technically lost money yet.

The date is derived from the same expected-holding-period ranges shown per stock, approximated as
Mon-Fri trading days from the report's data date. It does **not** account for NSE market holidays,
so treat it as accurate to within a few sessions, not to the exact day -- re-check the calendar if
you're executing near the deadline.

## What Would Invalidate This Analysis

- A change in market regime (e.g., a sharp NIFTY 50 correction, VIX spike, or macro shock) invalidates
  trend/momentum readings computed in a calmer regime.
- Corporate actions (bonus, split, rights issue, buyback) after the data date can distort price/volume levels
  not yet reflected here -- always re-check the corporate actions calendar before entry.
- A large single-day gap (earnings, regulatory news) can invalidate the computed support/resistance and
  stop-loss levels instantly.
- Data staleness: indicators computed on data more than 1-2 sessions old should be refreshed before acting.
- This is a technical screen only; it does not incorporate fundamentals, valuation, or news-driven catalysts.

## Data Quality Notes

- **Adjusted prices:** yfinance is called with `auto_adjust=True`, so OHLC reflects split/dividend adjustment.
  This can cause historical price levels (and therefore SMA/EMA/support-resistance) to differ slightly from
  unadjusted charts on other platforms -- expected, not an error.
- **Symbols that failed to fetch or had insufficient history:** {", ".join(errors.keys()) if errors else "None."}
"""
    if errors:
        content += "\n" + "\n".join(f"  - `{sym}`: {msg}" for sym, msg in errors.items()) + "\n"

    content += f"""
- **Stale data flags** (latest date differs from the modal data date across the universe):
  {", ".join(stale_symbols) if stale_symbols else "None."}

---

*Generated by the reproducible pipeline in this folder. See README.md to rerun with fresh data.*
"""
    out_path.write_text(content)


def print_summary(data_date: str, top10: list[dict], portfolio_a: dict, portfolio_b: dict, ranked_rows: list[dict]):
    breakout_candidates = [r for r in top10 if r["setup_type"] == "Breakout"]
    pullback_candidates = [r for r in top10 if r["setup_type"] == "Pullback in Uptrend"]
    lowest_risk = min(top10, key=lambda r: r["atr_pct"]) if top10 else None
    avoid_list = [r["symbol"] for r in ranked_rows if r["grade"] == "Avoid"]

    def portfolio_line(p):
        if not p["picks"]:
            return "No qualifying setups -- capital held in cash"
        return ", ".join(f"{x['symbol']} x{x['qty']}" for x in p["picks"])

    print("\nDATA DATE:", data_date)
    print("TOP 5:")
    for i, r in enumerate(top10[:5], 1):
        print(f"{i}. {r['symbol']} (score {r['score_total']:.1f}, {r['setup_type']})")
    print()
    print("BEST BREAKOUT:", breakout_candidates[0]["symbol"] if breakout_candidates else "None qualifying")
    print("BEST PULLBACK:", pullback_candidates[0]["symbol"] if pullback_candidates else "None qualifying")
    print("LOWEST-RISK SETUP:", lowest_risk["symbol"] if lowest_risk else "n/a")
    print("STOCKS TO AVOID:", ", ".join(avoid_list) if avoid_list else "None flagged")
    print("PORTFOLIO A:", portfolio_line(portfolio_a))
    print("PORTFOLIO B:", portfolio_line(portfolio_b))
    print("KEY MARKET RISK: Broad NIFTY 50 drawdown or a volatility spike would invalidate trend/momentum "
          "readings across the whole universe simultaneously.")
