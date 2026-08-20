"""Candlestick + indicator charts for the top-ranked stocks, via mplfinance."""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # headless rendering, no display needed
import matplotlib.pyplot as plt
import mplfinance as mpf
import pandas as pd

import indicators as ind


def render_stock_chart(symbol: str, company: str, df: pd.DataFrame, row: dict, out_dir: Path, sessions: int = 150):
    plot_df = df.tail(sessions).copy()
    close = df["Close"]

    ema20 = ind.ema(close, 20).tail(sessions)
    ema100 = ind.ema(close, 100).tail(sessions)
    sma50 = ind.sma(close, 50).tail(sessions)
    sma200 = ind.sma(close, 200).tail(sessions)
    rsi14 = ind.rsi(close, 14).tail(sessions)
    adx14, plus_di, minus_di = ind.adx(df, 14)
    adx14, plus_di, minus_di = adx14.tail(sessions), plus_di.tail(sessions), minus_di.tail(sessions)
    bb_upper, _, bb_lower, _ = ind.bollinger_bands(close)
    bb_upper, bb_lower = bb_upper.tail(sessions), bb_lower.tail(sessions)
    st_line, st_direction = ind.supertrend(df)
    st_line = st_line.tail(sessions)
    supertrend_color = "#2ca02c" if row.get("supertrend_direction") == "Up" else "#d62728"

    addplots = [
        mpf.make_addplot(ema20, color="#1f77b4", width=1.0, label="EMA20"),
        mpf.make_addplot(ema100, color="#9467bd", width=1.0, label="EMA100"),
        mpf.make_addplot(sma50, color="#ff7f0e", width=1.0, label="SMA50"),
        mpf.make_addplot(sma200, color="#7f7f7f", width=1.0, label="SMA200"),
        mpf.make_addplot(bb_upper, color="#999999", width=0.7, linestyle="--"),
        mpf.make_addplot(bb_lower, color="#999999", width=0.7, linestyle="--"),
        mpf.make_addplot(st_line, color=supertrend_color, width=1.2, linestyle=":"),
        mpf.make_addplot(rsi14, panel=2, color="#8e44ad", ylabel="RSI(14)"),
        mpf.make_addplot(adx14, panel=3, color="#2c3e50", ylabel="ADX / DI"),
        mpf.make_addplot(plus_di, panel=3, color="#27ae60"),
        mpf.make_addplot(minus_di, panel=3, color="#c0392b"),
    ]

    levels = {
        "Support": (row.get("support"), "#2ca02c"),
        "Resistance": (row.get("resistance"), "#d62728"),
        "Entry": (row.get("entry"), "#1a1a1a"),
        "Stop-Loss": (row.get("stop_loss"), "#e74c3c"),
        "Target 1": (row.get("target1"), "#27ae60"),
        "Target 2": (row.get("target2"), "#16a085"),
    }
    hline_values = [v for v, _ in levels.values() if v is not None]
    hline_colors = [c for v, c in levels.values() if v is not None]

    fig, axlist = mpf.plot(
        plot_df,
        type="candle",
        style="yahoo",
        addplot=addplots,
        volume=True,
        panel_ratios=(6, 2, 2, 2),
        hlines=dict(hlines=hline_values, colors=hline_colors, linestyle="--", linewidths=0.9),
        figsize=(13, 11),
        returnfig=True,
        title=f"\n{symbol} - {company}",
    )

    # RSI reference lines (30/70) on the RSI panel (panel 2 -> axis index 4).
    rsi_ax = axlist[4] if len(axlist) > 4 else None
    if rsi_ax is not None:
        rsi_ax.axhline(70, color="red", linestyle=":", linewidth=0.8)
        rsi_ax.axhline(30, color="green", linestyle=":", linewidth=0.8)
        rsi_ax.set_ylim(0, 100)

    # ADX threshold reference (panel 3 -> axis index 6).
    adx_ax = axlist[6] if len(axlist) > 6 else None
    if adx_ax is not None:
        adx_ax.axhline(25, color="grey", linestyle=":", linewidth=0.8)
        adx_ax.legend(
            handles=[
                plt.Line2D([0], [0], color="#2c3e50", label="ADX"),
                plt.Line2D([0], [0], color="#27ae60", label="+DI"),
                plt.Line2D([0], [0], color="#c0392b", label="-DI"),
            ],
            loc="upper left", fontsize=6,
        )

    # Manual legend for the price panel (mplfinance hlines aren't auto-labeled).
    price_ax = axlist[0]
    handles = [
        plt.Line2D([0], [0], color="#1f77b4", label="EMA20"),
        plt.Line2D([0], [0], color="#9467bd", label="EMA100"),
        plt.Line2D([0], [0], color="#ff7f0e", label="SMA50"),
        plt.Line2D([0], [0], color="#7f7f7f", label="SMA200"),
        plt.Line2D([0], [0], color="#999999", linestyle="--", label="Bollinger(20,2)"),
        plt.Line2D([0], [0], color=supertrend_color, linestyle=":", label=f"Supertrend ({row.get('supertrend_direction', 'n/a')})"),
    ]
    for label, (value, color) in levels.items():
        if value is not None:
            handles.append(plt.Line2D([0], [0], color=color, linestyle="--", label=f"{label} {value:.1f}"))
    price_ax.legend(handles=handles, loc="upper left", fontsize=6, ncol=2)

    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = symbol.replace(".", "_").replace("&", "AND").replace("^", "IDX_")
    out_path = out_dir / f"{safe_name}.png"
    fig.savefig(out_path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_weekly_chart(symbol: str, company: str, df: pd.DataFrame, out_dir: Path, weeks: int = 104):
    """A higher-timeframe companion chart: weekly candles + 20W/50W EMA + volume.

    Kept simpler than the daily chart on purpose -- this is a "zoom out and
    check the bigger trend" view, not a full re-run of every indicator on a
    different timeframe.
    """
    weekly = ind.resample_weekly(df).tail(weeks)
    if len(weekly) < 10:
        return None

    ema20w = ind.ema(weekly["Close"], 20)
    ema50w = ind.ema(weekly["Close"], 50)

    addplots = [
        mpf.make_addplot(ema20w, color="#1f77b4", width=1.2, label="20W EMA"),
        mpf.make_addplot(ema50w, color="#ff7f0e", width=1.2, label="50W EMA"),
    ]

    fig, axlist = mpf.plot(
        weekly,
        type="candle",
        style="yahoo",
        addplot=addplots,
        volume=True,
        panel_ratios=(6, 2),
        figsize=(13, 7),
        returnfig=True,
        title=f"\n{symbol} - {company} (Weekly)",
    )

    price_ax = axlist[0]
    price_ax.legend(
        handles=[
            plt.Line2D([0], [0], color="#1f77b4", label="20W EMA"),
            plt.Line2D([0], [0], color="#ff7f0e", label="50W EMA"),
        ],
        loc="upper left", fontsize=7,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = symbol.replace(".", "_").replace("&", "AND").replace("^", "IDX_")
    out_path = out_dir / f"{safe_name}_weekly.png"
    fig.savefig(out_path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return out_path
