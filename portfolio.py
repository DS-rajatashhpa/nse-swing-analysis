"""Model portfolio construction under the stated capital/risk constraints."""

from __future__ import annotations

import math

import config


def _position_size(entry: float, stop: float, capital: float = config.CAPITAL):
    risk_amount = capital * config.RISK_PCT_PER_TRADE
    per_share_risk = entry - stop
    if per_share_risk <= 0:
        return 0, 0.0, "invalid stop (>= entry)"

    qty_risk_based = math.floor(risk_amount / per_share_risk)
    max_alloc = capital * config.MAX_ALLOCATION_PCT_PER_STOCK
    qty_cap_based = math.floor(max_alloc / entry)
    qty = min(qty_risk_based, qty_cap_based)

    if qty < 1:
        reason = (
            f"1% risk budget (Rs {risk_amount:.0f}) buys 0 shares at this stop "
            f"distance (Rs {per_share_risk:.2f}/share)"
        )
        return 0, 0.0, reason
    return qty, qty * entry, None


def _build_portfolio(name: str, candidates: list[dict], max_stocks: int, capital: float):
    picks = []
    used_sectors = set()
    remaining_capital = capital

    for row in candidates:
        if len(picks) >= max_stocks:
            break
        sector = config.UNIVERSE.get(row["symbol"], (row["symbol"], "Unknown"))[1]
        if sector in used_sectors:
            continue  # keep sector diversification within each portfolio

        qty, cost, skip_reason = _position_size(row["entry"], row["stop_loss"], capital)
        if skip_reason:
            continue
        if cost > remaining_capital:
            continue

        picks.append(
            {
                "symbol": row["symbol"],
                "company": config.UNIVERSE.get(row["symbol"], (row["symbol"], ""))[0],
                "sector": sector,
                "grade": row["grade"],
                "entry": row["entry"],
                "stop_loss": row["stop_loss"],
                "target1": row["target1"],
                "qty": qty,
                "cost": round(cost, 2),
                "risk_amount": round(qty * (row["entry"] - row["stop_loss"]), 2),
                "reward_risk_ratio": row["reward_risk_ratio"],
                "time_stop_date": row.get("time_stop_date"),
            }
        )
        used_sectors.add(sector)
        remaining_capital -= cost

    return {
        "name": name,
        "picks": picks,
        "capital_allocated": round(capital - remaining_capital, 2),
        "capital_remaining": round(remaining_capital, 2),
        "total_capital": capital,
    }


def build_portfolios(ranked_rows: list[dict], held_symbols: set[str] | None = None):
    """ranked_rows must already be sorted best-first and contain scoring +
    trade-plan fields (grade, reward_risk_ratio, entry, stop_loss, ...).

    Portfolio A stays strict (Grade A/B only) so it draws from the safer end
    of the screen. Portfolio B additionally admits Grade C names (still
    gated on reward-to-risk and not-a-downtrend) so it has a genuinely
    larger, riskier pool of its own -- otherwise, whenever the strict A/B
    pool is thin (common), both portfolios collapse to the same one or two
    picks and "higher-risk" stops meaning anything distinct from
    "conservative".

    held_symbols: symbols already held (from current_holdings.csv, if any)
    are excluded from fresh-buy eligibility -- this tool recommends new
    entries, not doubling up on a position you're already carrying. It does
    NOT reduce available capital to account for money already deployed
    elsewhere; the Rs 30,000 here is treated as separate fresh capital.
    """

    held_symbols = held_symbols or set()
    INELIGIBLE_SETUPS = ("Downtrend", "Extended Breakout (Chasing)", "Mixed / No Clear Setup")

    def _passes_common_gate(r):
        return (
            r["reward_risk_ratio"] >= config.MIN_REWARD_RISK_RATIO
            and r["setup_type"] not in INELIGIBLE_SETUPS
            and r["symbol"] not in held_symbols
        )

    eligible_ab = [r for r in ranked_rows if r["grade"] in ("A", "B") and _passes_common_gate(r)]
    eligible_abc = [r for r in ranked_rows if r["grade"] in ("A", "B", "C") and _passes_common_gate(r)]

    conservative_pool = [r for r in eligible_ab if r["grade"] == "A" and r["atr_pct"] <= 4.5]
    if len(conservative_pool) < 2:
        conservative_pool = [r for r in eligible_ab if r["atr_pct"] <= 4.5]

    portfolio_a = _build_portfolio("Portfolio A (Conservative)", conservative_pool, max_stocks=3, capital=config.CAPITAL)

    portfolio_b = _build_portfolio("Portfolio B (Higher-Risk)", eligible_abc, max_stocks=4, capital=config.CAPITAL)

    return portfolio_a, portfolio_b, eligible_ab
