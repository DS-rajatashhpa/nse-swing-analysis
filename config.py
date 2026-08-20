"""Static configuration: universe, capital, and risk parameters."""

# Bump this whenever a scoring/classification RULE changes (not for pure
# reporting additions). Stored in every CSV row and shown in the report so a
# ranking shift can always be traced to a named model version rather than
# looking like unexplained noise.
#   1.0 -- original 7-component scorer, Breakout classification with no
#          volume/weekly-trend/ADX-direction gate, no EMA20-extension penalty
#   2.0 -- tightened Breakout/Extended-Breakout classification (needs
#          resistance broken, volume >= 1.5x, weekly trend up, ADX
#          confirmation) + new Extended-Move penalty component
#   3.0 -- Breakout gate additionally requires the candle itself not be
#          weak (Doji / Shooting Star / upper-wick-dominant). New computed
#          fields (candle pattern, EMA20/SMA50/EMA100 slope, 5-day relative
#          volume) exposed in the CSV/report but not yet scored -- see
#          README for what's computed-but-unused vs. actually gating.
#   3.1 -- Trend Structure (still 25 points, no new bucket) rebalanced to
#          fold in EMA20/SMA50 5-day slope (trend acceleration) at the
#          expense of the positional sub-checks. EMA100 slope and Market
#          Regime were deliberately deferred -- v3.1 is meant to run for a
#          while before either is layered on, so their impact can be
#          measured separately rather than blurred together.
SCORING_VERSION = "3.1"

CAPITAL = 30_000.0
RISK_PCT_PER_TRADE = 0.01          # 1% of capital risked per trade
MAX_ALLOCATION_PCT_PER_STOCK = 0.40  # never put more than 40% of capital in one name
MIN_REWARD_RISK_RATIO = 1.8

BENCHMARK = "^NSEI"
LOOKBACK_MONTHS = 18

# symbol -> (company name, sector)
UNIVERSE = {
    "BEL.NS":        ("Bharat Electronics Ltd", "Defence/PSU"),
    "ICICIBANK.NS":  ("ICICI Bank Ltd", "Private Bank"),
    "BHARTIARTL.NS": ("Bharti Airtel Ltd", "Telecom"),
    "RELIANCE.NS":   ("Reliance Industries Ltd", "Energy/Conglomerate"),
    "TMCV.NS":       ("Tata Motors Commercial Vehicles Ltd", "Automobile"),
    "TVSMOTOR.NS":   ("TVS Motor Company Ltd", "Automobile"),
    "TRENT.NS":      ("Trent Ltd", "Retail"),
    "TITAN.NS":      ("Titan Company Ltd", "Consumer Durables"),
    "CUMMINSIND.NS": ("Cummins India Ltd", "Capital Goods"),
    "SUNPHARMA.NS":  ("Sun Pharmaceutical Industries Ltd", "Pharmaceuticals"),
    "LT.NS":         ("Larsen & Toubro Ltd", "Capital Goods/Infra"),
    "INFY.NS":       ("Infosys Ltd", "IT Services"),
    "HDFCBANK.NS":   ("HDFC Bank Ltd", "Private Bank"),
    "SBIN.NS":       ("State Bank of India", "PSU Bank"),
    "MARUTI.NS":     ("Maruti Suzuki India Ltd", "Automobile"),
    "M&M.NS":        ("Mahindra & Mahindra Ltd", "Automobile"),
    "AXISBANK.NS":   ("Axis Bank Ltd", "Private Bank"),
    "BAJFINANCE.NS": ("Bajaj Finance Ltd", "NBFC"),
    "NTPC.NS":       ("NTPC Ltd", "Power/PSU"),
    "POWERGRID.NS":  ("Power Grid Corporation of India Ltd", "Power/PSU"),
    "COALINDIA.NS":  ("Coal India Ltd", "Mining/PSU"),
    "HAL.NS":        ("Hindustan Aeronautics Ltd", "Defence/PSU"),

    # --- Broadened to approximate Nifty 100 breadth (remaining Nifty 50 +
    # a curated set of liquid Nifty Next 50 names). Index membership shifts
    # at each periodic reconstitution and isn't independently verified here
    # -- if any symbol below has been renamed/reclassified, the pipeline
    # will flag and skip it gracefully (see data_fetch.fetch_universe)
    # rather than fail the whole run, same as it did for a stale ticker
    # before.
    "HCLTECH.NS":    ("HCL Technologies Ltd", "IT Services"),
    "WIPRO.NS":      ("Wipro Ltd", "IT Services"),
    "TECHM.NS":      ("Tech Mahindra Ltd", "IT Services"),
    "LTM.NS":        ("LTIMindtree Ltd", "IT Services"),
    "KOTAKBANK.NS":  ("Kotak Mahindra Bank Ltd", "Private Bank"),
    "ITC.NS":        ("ITC Ltd", "FMCG"),
    "HINDUNILVR.NS": ("Hindustan Unilever Ltd", "FMCG"),
    "NESTLEIND.NS":  ("Nestle India Ltd", "FMCG"),
    "BRITANNIA.NS":  ("Britannia Industries Ltd", "FMCG"),
    "TATACONSUM.NS": ("Tata Consumer Products Ltd", "FMCG"),
    "ASIANPAINT.NS": ("Asian Paints Ltd", "Consumer/Paints"),
    "ULTRACEMCO.NS": ("UltraTech Cement Ltd", "Cement"),
    "GRASIM.NS":     ("Grasim Industries Ltd", "Cement/Diversified"),
    "TATASTEEL.NS":  ("Tata Steel Ltd", "Metals"),
    "JSWSTEEL.NS":   ("JSW Steel Ltd", "Metals"),
    "HINDALCO.NS":   ("Hindalco Industries Ltd", "Metals"),
    "ADANIPORTS.NS": ("Adani Ports & SEZ Ltd", "Infra/Ports"),
    "ADANIENT.NS":   ("Adani Enterprises Ltd", "Diversified/Conglomerate"),
    "ONGC.NS":       ("Oil & Natural Gas Corporation Ltd", "Energy/PSU"),
    "BPCL.NS":       ("Bharat Petroleum Corporation Ltd", "Energy/PSU"),
    "DRREDDY.NS":    ("Dr. Reddy's Laboratories Ltd", "Pharmaceuticals"),
    "CIPLA.NS":      ("Cipla Ltd", "Pharmaceuticals"),
    "DIVISLAB.NS":   ("Divi's Laboratories Ltd", "Pharmaceuticals"),
    "APOLLOHOSP.NS": ("Apollo Hospitals Enterprise Ltd", "Healthcare"),
    "EICHERMOT.NS":  ("Eicher Motors Ltd", "Automobile"),
    "HEROMOTOCO.NS": ("Hero MotoCorp Ltd", "Automobile"),
    "BAJAJ-AUTO.NS": ("Bajaj Auto Ltd", "Automobile"),
    "BAJAJFINSV.NS": ("Bajaj Finserv Ltd", "NBFC/Insurance"),
    "INDUSINDBK.NS": ("IndusInd Bank Ltd", "Private Bank"),
    "SHRIRAMFIN.NS": ("Shriram Finance Ltd", "NBFC"),
    "SBILIFE.NS":    ("SBI Life Insurance Company Ltd", "Insurance"),
    "HDFCLIFE.NS":   ("HDFC Life Insurance Company Ltd", "Insurance"),
    "UPL.NS":        ("UPL Ltd", "Agrochemicals"),
    "DLF.NS":        ("DLF Ltd", "Real Estate"),
    "GODREJCP.NS":   ("Godrej Consumer Products Ltd", "FMCG"),
    "DABUR.NS":      ("Dabur India Ltd", "FMCG"),
    "MARICO.NS":     ("Marico Ltd", "FMCG"),
    "COLPAL.NS":     ("Colgate-Palmolive (India) Ltd", "FMCG"),
    "PIDILITIND.NS": ("Pidilite Industries Ltd", "Chemicals/Consumer"),
    "HAVELLS.NS":    ("Havells India Ltd", "Consumer Durables/Electricals"),
    "SIEMENS.NS":    ("Siemens Ltd", "Capital Goods"),
    "ABB.NS":        ("ABB India Ltd", "Capital Goods"),
    "BOSCHLTD.NS":   ("Bosch Ltd", "Auto Ancillary"),
    "MOTHERSON.NS":  ("Samvardhana Motherson International Ltd", "Auto Ancillary"),
    "TORNTPHARM.NS": ("Torrent Pharmaceuticals Ltd", "Pharmaceuticals"),
    "LUPIN.NS":      ("Lupin Ltd", "Pharmaceuticals"),
    "AUROPHARMA.NS": ("Aurobindo Pharma Ltd", "Pharmaceuticals"),
    "GAIL.NS":       ("GAIL (India) Ltd", "Energy/PSU"),
    "IOC.NS":        ("Indian Oil Corporation Ltd", "Energy/PSU"),
    "VEDL.NS":       ("Vedanta Ltd", "Metals/Mining"),
    "SAIL.NS":       ("Steel Authority of India Ltd", "Metals/PSU"),
    "AMBUJACEM.NS":  ("Ambuja Cements Ltd", "Cement"),
    "ACC.NS":        ("ACC Ltd", "Cement"),
    "SHREECEM.NS":   ("Shree Cement Ltd", "Cement"),
    "PNB.NS":        ("Punjab National Bank", "PSU Bank"),
    "BANKBARODA.NS": ("Bank of Baroda", "PSU Bank"),
    "CANBK.NS":      ("Canara Bank", "PSU Bank"),
    "ICICIPRULI.NS": ("ICICI Prudential Life Insurance Company Ltd", "Insurance"),
    "ICICIGI.NS":    ("ICICI Lombard General Insurance Company Ltd", "Insurance"),
    "MUTHOOTFIN.NS": ("Muthoot Finance Ltd", "NBFC"),
    "INDIGO.NS":     ("InterGlobe Aviation Ltd", "Aviation"),
    "NAUKRI.NS":     ("Info Edge (India) Ltd", "Internet/Tech"),
    "LICI.NS":       ("Life Insurance Corporation of India", "Insurance"),

    # --- Additional liquid large/mid-caps, added on request to broaden the
    # pool. Same caveat as above: being in this list does not mean a stock
    # is expected to be profitable -- it's just a candidate the screener
    # will evaluate on its actual technicals each run.
    "DMART.NS":      ("Avenue Supermarts Ltd", "Retail"),
    "ETERNAL.NS":    ("Eternal Ltd", "Internet/Consumer Tech"),
    "BHARATFORG.NS": ("Bharat Forge Ltd", "Auto Ancillary"),
    "SRF.NS":        ("SRF Ltd", "Chemicals"),
    "PIIND.NS":      ("PI Industries Ltd", "Agrochemicals"),
    "TORNTPOWER.NS": ("Torrent Power Ltd", "Power"),
    "JIOFIN.NS":     ("Jio Financial Services Ltd", "NBFC"),
    "VBL.NS":        ("Varun Beverages Ltd", "FMCG/Beverages"),
    "JUBLFOOD.NS":   ("Jubilant FoodWorks Ltd", "QSR/Consumer"),
    "POLYCAB.NS":    ("Polycab India Ltd", "Consumer Durables/Electricals"),
    "PERSISTENT.NS": ("Persistent Systems Ltd", "IT Services"),
    "COFORGE.NS":    ("Coforge Ltd", "IT Services"),
    "ZYDUSLIFE.NS":  ("Zydus Lifesciences Ltd", "Pharmaceuticals"),
    "ALKEM.NS":      ("Alkem Laboratories Ltd", "Pharmaceuticals"),
    "HDFCAMC.NS":    ("HDFC Asset Management Company Ltd", "Financial Services"),
}

# Below this average daily turnover (price * 20d avg volume, in INR), a stock
# is treated as poor-liquidity for a small (Rs 30,000) account.
MIN_AVG_TURNOVER_INR = 50_000_000  # Rs 5 crore/day

GRADE_BANDS = [
    (80, 100, "A"),
    (65, 79.999, "B"),
    (50, 64.999, "C"),
    (0, 49.999, "Avoid"),
]


def grade_for_score(score: float) -> str:
    for low, high, label in GRADE_BANDS:
        if low <= score <= high:
            return label
    return "Avoid"
