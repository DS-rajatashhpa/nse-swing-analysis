# NSE Swing Trading Analysis

A reproducible technical screen over a fixed NSE universe (+ NIFTY 50
benchmark) approximating Nifty 100 breadth, aimed at finding liquid
swing-trade candidates with a ~20-40 trading-session (1-2 month) holding
horizon. Built for a moderate risk profile and a ₹30,000 account.

The universe (`config.UNIVERSE`) isn't pulled live from an index provider —
it's a curated, hand-maintained list of large-cap/liquid names. Index
membership shifts at each periodic reconstitution, so treat it as "broadly
Nifty 100-like" rather than an exact live mirror of the index. If a symbol
gets renamed/delisted/reclassified between updates, the pipeline flags and
skips just that one (see the "Symbols that failed to fetch" note in the
generated report) instead of failing the whole run.

**This is a quantitative screening tool, not investment advice.** It ranks
stocks by a rules-based technical score and derives entry/stop/target levels
from chart structure. No output here should be treated as a guaranteed
outcome. See `swing_analysis_output/<date>/swing_report.md` (after running)
for the full "no-trade conditions" and "what would invalidate this analysis"
sections.

## What it does

1. Downloads 18 months of daily OHLCV for the universe + `^NSEI` via
   `yfinance` (cached locally in `data_cache/` so re-runs on the same day
   don't re-hit the network).
2. Computes indicators per stock: EMA20/EMA100/SMA50/SMA200, RSI(14), MACD,
   ADX(14)+DI+/DI-, ATR(14), Bollinger Bands(20,2), Supertrend(10,3), a
   weekly-timeframe trend read (resampled from the daily data), volume
   ratios, 20/60-day returns, relative strength vs NIFTY, swing-based
   support/resistance, and a derived entry/stop/target trade plan with
   reward-to-risk.
3. Scores every stock 0-100 across seven weighted components (trend,
   momentum, relative strength, volume, setup quality, reward-to-risk,
   volatility/liquidity) and grades it A/B/C/Avoid. Bollinger/Supertrend/
   weekly-trend are informational only right now -- displayed in the report
   and on the charts, but not yet wired into the score itself.
4. Builds two model portfolios (conservative 2-3 stocks, higher-risk 3-4
   stocks) sized to a 1%-of-capital risk budget per trade, capped at 40% of
   capital in any one name, holding cash back if nothing qualifies.
5. Writes a CSV of every computed field, a full Markdown report, and two
   charts per top stock: a daily candlestick chart (EMA/SMA/Bollinger/
   Supertrend/volume/RSI/ADX-DI/entry-stop-target) and a simpler weekly
   candlestick chart (20W/50W EMA/volume) for the bigger-picture trend.

## Requirements

- Python 3.10+
- Outbound internet access to Yahoo Finance (`query1/2.finance.yahoo.com`).
  **Sandboxed/CI environments that block general internet egress will not be
  able to fetch data** — run this somewhere with normal internet access, or
  drop pre-downloaded CSVs into `data_cache/` (see below).

## Setup

```bash
cd nse_swing_analysis
pip install -r requirements.txt
```

## Running

```bash
python run_analysis.py
```

Each run writes into its own dated folder, `swing_analysis_output/<data-date>/`
(e.g. `swing_analysis_output/2026-07-28/`) — **a new day's report never
overwrites a prior day's**, so you can look back at exactly what a report
said versus what actually happened. Re-running on the *same* data date
updates that date's folder rather than piling up duplicates.

Inside each dated folder:
- `all_stocks_indicators.csv` — every computed indicator/score for every stock
- `swing_report.md` — the full narrative report (your existing holdings review
  if `current_holdings.csv` exists, ranked table, top-10 detail, portfolios,
  no-trade conditions, data-quality notes)
- `charts/<SYMBOL>.png` — daily candlestick chart: EMA20/EMA100/SMA50/SMA200,
  Bollinger Bands, Supertrend, volume, RSI, ADX+DI+/DI-, and entry/stop/
  target/support/resistance levels, for the top N stocks (default 5)
- `charts/<SYMBOL>_weekly.png` — companion weekly-timeframe chart (20W/50W
  EMA + volume) for the same stocks, for a "zoom out" trend check

A compact summary (data date, top 5, best breakout/pullback, portfolios,
existing-holdings actions, key market risk) is also printed to stdout at the
end of the run. `live_check.py` auto-detects the most recent dated folder,
so you don't need to point it anywhere manually.

Useful flags:

```bash
python run_analysis.py --force-refresh   # ignore cache, re-download everything
python run_analysis.py --top-n 15        # detail more than 10 stocks in the report
python run_analysis.py --chart-n 8       # chart more than 5 stocks
```

## Running offline / with your own data

`data_fetch.py` checks `data_cache/<SYMBOL>.csv` before calling `yfinance`
(cache is considered fresh for 20 hours). To run without live network access,
place a CSV per symbol in `data_cache/` with columns
`Date,Open,High,Low,Close,Volume` (one row per trading day, `Date` as the
index) — file names replace `.` with nothing special but do replace `^` with
`IDX_` and `&` with `AND` (see `data_fetch._cache_path`), e.g. the NIFTY
benchmark `^NSEI` is cached as `IDX_NSEI.csv` and `M&M.NS` as `MANDM.NS.csv`.

## Before you actually place a trade: `live_check.py`

`run_analysis.py` is intentionally end-of-day -- correct for a 20-40 session
swing-trading decision, but that means the entry/stop/target levels can be a
day (or more) old by the time you're about to click buy. `live_check.py` is
a separate, lightweight script for exactly that moment: it fetches a
near-real-time quote (via `yfinance`, typically ~15 min delayed for NSE --
not execution-grade, just a sanity check) for stocks already in your CSV and
flags anything that's moved too far since the report was generated:

```bash
python live_check.py                      # check every stock in the CSV
python live_check.py DIVISLAB.NS GAIL.NS   # check just the ones you care about
```

It flags three situations: the stop-loss has already been hit (don't enter),
the price has gapped up too far past the entry zone (reward:risk no longer
holds), or price has already reached Target 1 (you'd be entering after the
move already happened). It also shows each stock's time-stop deadline and
days remaining (see below). For genuinely real-time execution-grade quotes
(not just a pre-trade sanity check), you'd need a broker API (Zerodha Kite
Connect, Upstox, Angel One SmartAPI) or a paid data feed -- out of scope
for this tool.

## Tracking your existing holdings

If you've already bought something based on a prior report, the fresh-entry
score isn't the question anymore — "hold, trim, or exit" is. There's no
public Groww API for individual read-only access (unlike Zerodha's Kite
Connect or Upstox's API), so this can't pull your positions live from the
app. Instead, maintain a `current_holdings.csv` yourself (see
`current_holdings.example.csv` for the format — `symbol,quantity,buy_price,buy_date`)
in the project root. **Never commit this file** — it's your real position
data; `.gitignore` already excludes it.

When it exists, every `run_analysis.py` run will:
- Evaluate each holding against *that day's* technicals and print a
  HOLD / TRIM / MONITOR / EXIT action with a plain-English reason, in both
  the report (a new "Your Existing Holdings" section at the top) and stdout
- Show your actual P&L (using your real `buy_price`, not the report's entry
  suggestion)
- Exclude anything you already hold from the two model portfolios — this
  tool recommends *new* entries, not doubling up on a name you're already in

The action rules are intentionally simple and separate from the 0-100
scoring model (which is calibrated for picking new entries, not managing
open ones): downtrend or a break below both your buy price and the 50-day
SMA means EXIT; overbought (RSI > 75, or an "Extended Breakout (Chasing)"
setup) means TRIM; an intact Breakout or Pullback-in-Uptrend structure means
HOLD; anything else (faded to "Mixed/No Clear Setup" without an outright
breakdown) means MONITOR.

## Time-stop: an exit deadline, not a prediction

Every stock's trade plan includes a `time_stop_date` (in the CSV, the
report's per-stock detail table, and the model portfolio tables) -- a
calendar deadline derived from that setup type's expected holding period
(e.g. a Breakout's 20-30 session window becomes a date roughly 6 weeks out).

**This is not a prediction of when the target will be hit** -- that isn't
knowable, and this tool doesn't claim otherwise (see the "100% predictions"
discussion: no amount of data makes market timing certain). It's a
discipline rule instead: if the time-stop date arrives and Target 1 hasn't
been reached, exit at market regardless of price, even if the stop-loss
hasn't technically been hit. A trade that hasn't confirmed its thesis in
its expected window is dead capital, not a trade worth waiting on
indefinitely.

The date approximates trading days as Mon-Fri and does not account for NSE
market holidays, so treat it as accurate to within a few sessions rather
than the exact day. See `analysis.SETUP_HOLDING_SESSIONS` to adjust the
session-count assumptions per setup type.

## Scoring model version, and why it's tracked

Every stock's score is broken down into its named components (Trend,
Momentum, Relative Strength, Volume, Setup Quality, Reward-to-Risk,
Volatility & Liquidity, plus any active penalties) in the report's per-stock
detail section, along with the point change for each component versus the
most recent prior dated run. This is pure explainability — it never changes
what a stock scores, only how visible the "why" is.

`config.SCORING_VERSION` gets bumped whenever an actual scoring **rule**
changes (a classification threshold, a new penalty, a reweighted
component) — not for reporting-only additions like the breakdown itself.
It's stored in every CSV row, and if a run-over-run comparison spans a
version bump, the report explicitly flags it ("scoring model changed, some
of this delta is rule changes, not market movement") instead of silently
presenting a rules change as if it were the market moving.

**v1.0** — original 7-component scorer; Breakout required only "near a
20-day high, volume ≥ 1.2x, price above 50 SMA."
**v2.0** — tightened Breakout/Extended-Breakout classification: now also
requires price above the actual computed resistance level (not just the
20-day-high proxy), volume ≥ 1.5x, the weekly trend agreeing, and an ADX
confirmation (rising over the last 3 sessions, or already ≥ 30 — a mature
trend easing slightly from a high level still counts, per the standard
this was calibrated against). Also added an EMA20-extension penalty
(0 / -2 / -5 / -10 for 0-4% / 4-7% / 7-10% / >10% above EMA20) — buying an
already-extended move is a worse risk:reward even if every other signal
looks identical to a fresh breakout.

This tightening will visibly reduce how many stocks qualify as a clean
"Breakout" compared to earlier runs — that's the intended effect, not a
bug, and it's exactly why the version tag exists.

**v3.0** — Breakout gate additionally requires the candle itself not be
"weak" (Doji, Shooting Star, or upper-wick-dominant) — a breakout on an
indecisive candle means price pushed to a new high but buyers didn't hold
it, which volume/ADX/weekly-trend alone can't detect. Also computes and
exposes (in the CSV and the per-stock rules checklist) three new fields
that are **not yet wired into any score or classification**:
- `candle_pattern` / `candle_strong_bullish` — full pattern detection
  (Marubozu, Bullish Engulfing, Large Bullish Candle, Wide Range Breakout)
  beyond just the weak/not-weak gate
- `ema20_slope_pct` / `sma50_slope_pct` / `ema100_slope_pct` — % change in
  each moving average over the last 5 sessions, a simple trend-acceleration
  read (steeper = stronger). Computed and shown, but deliberately not
  scored yet — there's no agreed formula for how many points slope should
  be worth, and guessing one for a live-money tool isn't a place to improvise
- `vol_ratio_5d` — 5-day average volume ÷ 20-day average, to distinguish a
  genuine one-day volume spike from sustained accumulation building over a
  week; the rules checklist warns when today's volume looks strong but the
  5-day average doesn't back it up

Candlestick pattern definitions here are standard, widely-used heuristics
(body-to-range ratio, wick dominance, engulfing) — not backtested against
this specific universe, so treat them as a confirming/disqualifying signal
layered on top of the other rules, not a precision instrument on their own.

**v3.1** — EMA20/SMA50 5-day slope now feeds the score, by design *inside*
the existing 25-point Trend Structure bucket rather than as a new one.
Rebalanced: the five positional checks (close vs EMA20/SMA50/SMA200, MA
ordering) dropped from 7/6/6/3/3 to 5/5/5/2/2 (still 19 of the 25 points),
freeing 6 points split evenly between EMA20 slope and SMA50 slope (0-3
points each, scaled from 0% to +3% change over 5 sessions). EMA100 slope
and the Market Regime filter were both deliberately left out of this
change — the plan is to run v3.1 for a month or two first and measure its
real impact before layering on anything else, rather than changing several
things at once and losing the ability to attribute results to any one of
them. The 0%-to-+3% calibration for "flat" to "steep" has no universal
standard behind it; it's a starting point in `scoring.score_trend_structure`,
adjustable if live results say otherwise.

## Editing the universe or risk parameters

All of this lives in `config.py`: the stock universe (symbol → company name,
sector), capital, per-trade risk %, max allocation per stock, minimum
reward-to-risk, and grade bands. Change it there rather than in the
analysis modules.

## Module layout

| File | Responsibility |
|---|---|
| `config.py` | Universe, capital, risk constants, grade bands |
| `indicators.py` | EMA/SMA/RSI/MACD/ATR/ADX/Bollinger/Supertrend/weekly-resample (pure pandas/numpy, no `ta` dependency) |
| `data_fetch.py` | yfinance download + local CSV cache |
| `analysis.py` | Per-stock metrics, setup classification, support/resistance, trade plan |
| `scoring.py` | The seven-component 0-100 weighted score |
| `portfolio.py` | Position sizing and the two model portfolios |
| `charts.py` | mplfinance daily + weekly candlestick/indicator charts |
| `report.py` | Markdown report + stdout summary |
| `run_analysis.py` | Orchestrates the above; the script you actually run |
| `live_check.py` | Standalone pre-trade live-quote sanity check (see below) |
| `holdings.py` | Evaluates `current_holdings.csv` positions against today's technicals |

## Known limitations / caveats

- `yfinance` is called with `auto_adjust=True`, so historical prices are
  split/dividend-adjusted; this can shift absolute price levels slightly vs.
  unadjusted charts elsewhere. Documented in the generated report's data
  quality section too.
- Setup classification (`Breakout`, `Extended Breakout (Chasing)`,
  `Pullback in Uptrend`, `Consolidation`, `Downtrend`, `Possible Reversal`)
  is a documented rule-based heuristic in `analysis.classify_setup`, not a
  statistical model — treat it as an interpretation layer on top of the raw
  indicators in the CSV, not a ground truth label. `Extended Breakout
  (Chasing)` specifically exists because a stock can have a technically
  valid breakout structure (new high, strong volume) while RSI > 75 makes
  it a poor risk:reward entry — it's excluded from the model portfolios for
  that reason, even though it still shows up in the ranked table.
- With only 22 candidates, sector overlap across the two portfolios is
  sometimes unavoidable (e.g. multiple PSU banks or defence names ranking
  highly at once); the code deduplicates by sector *within* each portfolio
  but does not coordinate across Portfolio A and B.
- Small-capital position sizing means a stop that's wide relative to a
  stock's price (e.g. a high-ATR% name) can force quantity to 0 under the 1%
  risk cap — such stocks are excluded from the portfolios even if they score
  well; check the CSV/report for the reason.
- Bollinger Bands, Supertrend, and the weekly trend flag are computed and
  shown for context but are **not yet part of the 0-100 score** — they don't
  currently change a stock's rank or grade.
- The Supertrend line on the daily chart is drawn in a single color based on
  the *current* direction, even though the underlying line correctly flips
  between acting as support/resistance at each historical trend change. If a
  stock flipped direction multiple times in the plotted window, the color
  won't visually reflect the earlier flips — check `supertrend_direction`
  in the CSV for the current state, and the line's own kinks for where past
  flips happened.
- The weekly-trend read is intentionally simple (weekly close vs. 20-week
  EMA) — it's a quick "is the bigger picture still up" flag, not a full
  weekly-timeframe re-run of RSI/MACD/etc.
- The EMA20-extension penalty bands (`scoring.EXTENDED_MOVE_BANDS`) use one
  fixed set of thresholds for every stock. 8% above EMA20 means something
  different for a low-beta FMCG name than a high-beta auto or IT stock;
  calibrating the bands by sector or by the stock's own ATR% would be more
  accurate, but isn't implemented yet.
