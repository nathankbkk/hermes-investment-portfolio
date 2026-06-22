#!/usr/bin/env python3
"""
Historical Price Fetcher — fetch historical OHLC bars from Yahoo Finance.

Phase 2 of the price history project: populate price_history.json with
real daily OHLC bars for US stocks (SCHD, ABR, O, etc.) and USDTHB rates.

Usage:
    python3 historical_fetcher_entry.py [portfolio] [--symbols SYM1,SYM2] [--range 3mo]

This is a manual/ondemand script — it does NOT run automatically in the pipeline.
Run it once after Phase 1 to backfill ~3 months of US stock history.

Design:
- Fetches daily OHLC bars via Yahoo Finance chart API (interval=1d, range=3mo)
- For USDTHB, fetches via Yahoo as "USDTHB=X" ticker
- Appends bars to price_history.json daily[] array (deduplicated by date)
- Rate-limited: 0.3s sleep between calls to avoid Yahoo 429s
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
import price_history_store as phs
from yahoo_scraper.scraper import get_historical_bars


# ------------------------------------------------------------------
# Config
# ------------------------------------------------------------------

DEFAULT_RANGE = "3mo"
USDTHB_TICKER = "USDTHB=X"


# ------------------------------------------------------------------
# Core logic
# ------------------------------------------------------------------


def fetch_usdthb_bars(range_: str = "1y") -> tuple[list[dict] | None, str | None]:
    """Fetch historical USDTHB rate bars from Yahoo."""
    bars, err = get_historical_bars(USDTHB_TICKER, interval="1d", range_=range_)
    if err:
        return None, err
    return [
        {
            "date": b["date"],
            "rate": b["close"],
            "open": b["open"],
            "high": b["high"],
            "low": b["low"],
            "source": "yahoo_finance",
            "fetchedAt": datetime.now().isoformat(),
        }
        for b in bars
        if b.get("close") is not None
    ], None


def append_ohlc_bars_to_store(
    store: dict,
    symbol: str,
    bars: list[dict],
    currency: str = "USD",
    usd_thb_rate: float = 1.0,
    source: str = "yahoo_scraper",
) -> dict[str, int]:
    """
    Append OHLC bars to a symbol's daily array in the store.
    Deduplicates by date. Returns {"added": N, "duplicate": N, "skipped": N}.
    Uses append_daily() with OHLC parameters.
    """
    stats = {"added": 0, "duplicate": 0, "skipped": 0}
    sym = store.setdefault("symbols", {}).setdefault(symbol, {
        "class": "FX" if currency != "USD" else "STOCK",
        "currency": currency,
        "daily": [],
        "weekly": [],
        "monthly": [],
        "yearly": [],
    })
    existing_dates = {r["date"] for r in sym.get("daily", [])}

    for bar in bars:
        if bar.get("close") is None:
            stats["skipped"] += 1
            continue
        date_str = bar["date"]
        if date_str in existing_dates:
            stats["duplicate"] += 1
            continue

        price_thb = bar["close"] * usd_thb_rate if currency == "USD" else bar["close"]

        # Use append_daily with OHLC fields
        status = phs.append_daily(
            store,
            symbol,
            price=bar["close"],
            currency=currency,
            price_thb=round(price_thb, 6),
            usd_thb_rate=usd_thb_rate if currency == "USD" else 1.0,
            source=source,
            record_date=date_str,
            open_=bar.get("open"),
            high=bar.get("high"),
            low=bar.get("low"),
            close=bar["close"],
            volume=bar.get("volume", 0),
        )
        if status == "added":
            stats["added"] += 1
            existing_dates.add(date_str)
        elif status == "duplicate":
            stats["duplicate"] += 1
        else:
            stats["skipped"] += 1

    return stats


def get_usdthb_rate_for_date(store: dict, date_str: str) -> float:
    """Look up USDTHB rate for a specific date from store, or most recent prior."""
    sym = store.get("symbols", {}).get(USDTHB_TICKER, {})
    daily = sorted(sym.get("daily", []), key=lambda r: r["date"])
    if not daily:
        return 1.0
    exact = next((r for r in daily if r["date"] == date_str), None)
    if exact:
        return exact.get("rate", 1.0)
    prior = [r for r in daily if r["date"] < date_str]
    return prior[-1].get("rate", 1.0) if prior else 1.0


def fetch_and_store_usdthb(store: dict, range_: str = "1y") -> dict[str, int | str]:
    bars, err = fetch_usdthb_bars(range_=range_)
    if err:
        return {"error": err}
    if not bars:
        return {"error": "No USDTHB bars returned"}
    return append_ohlc_bars_to_store(
        store, USDTHB_TICKER, bars,
        currency="USD",
        usd_thb_rate=1.0,
        source="yahoo_finance",
    )


def fetch_and_store_stock(
    store: dict,
    symbol: str,
    range_: str = "3mo",
    usd_thb_rate: float = 1.0,
) -> dict[str, int | str]:
    bars, err = get_historical_bars(symbol, interval="1d", range_=range_)
    if err:
        return {"error": err}

    processed = []
    for bar in bars:
        if bar.get("close") is None:
            continue
        bar["usdThbRate"] = get_usdthb_rate_for_date(store, bar["date"])
        processed.append(bar)

    return append_ohlc_bars_to_store(
        store, symbol, processed,
        currency="USD",
        usd_thb_rate=usd_thb_rate,
        source="yahoo_scraper",
    )


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Historical Price Fetcher — Phase 2")
    parser.add_argument("portfolio", nargs="?", help="Portfolio name")
    parser.add_argument("--symbols", help="Comma-separated symbols (default: all USD stocks)")
    parser.add_argument("--range", default=DEFAULT_RANGE,
                        choices=["1mo", "3mo", "6mo", "1y", "2y", "5y"],
                        help=f"Yahoo range to fetch (default: {DEFAULT_RANGE})")
    parser.add_argument("--include-usdthb", action="store_true", default=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    WORKSPACE = get_workspace_root()
    bootstrap_workspace(WORKSPACE)

    if args.portfolio:
        portfolio_name = args.portfolio
    else:
        active = WORKSPACE / ".active_portfolio"
        portfolio_name = active.read_text().strip() if active.exists() else ""

    if not portfolio_name:
        print("[historical_fetcher] No portfolio specified.", file=sys.stderr)
        sys.exit(1)

    pos_file = WORKSPACE / "portfolio" / portfolio_name / "positions.json"
    if not pos_file.exists():
        print(f"[historical_fetcher] positions.json not found: {pos_file}", file=sys.stderr)
        sys.exit(1)

    positions = json.loads(pos_file.read_text(encoding="utf-8"))
    if isinstance(positions, dict):
        positions = positions.get("positions", [])

    if args.symbols:
        symbols = args.symbols.split(",")
    else:
        symbols = [
            p["symbol"] for p in positions
            if p.get("class", "").upper() == "STOCK"
            and p.get("currency", "").upper() == "USD"
            and not p.get("symbol", "").startswith("CASH")
        ]

    if not symbols:
        print("[historical_fetcher] No USD STOCK positions found.")
        sys.exit(0)

    pstore_path = WORKSPACE / "portfolio" / portfolio_name / "price_history.json"
    pstore = phs.load(pstore_path)

    usd_thb_rate = next(
        (p["usdThbRate"] for p in positions if p.get("currency") == "USD" and p.get("usdThbRate")),
        1.0,
    )

    # Step 1: USDTHB
    if args.include_usdthb:
        print(f"[historical_fetcher] Fetching USDTHB ({args.range})...")
        res = fetch_and_store_usdthb(pstore, range_=args.range)
        if "error" in res:
            print(f"  [ERROR] USDTHB: {res['error']}")
        else:
            print(f"  USDTHB: added={res['added']}, dups={res['duplicate']}, skipped={res['skipped']}")

    # Step 2: US stocks
    total_added = 0
    errors = []
    for sym in symbols:
        print(f"[historical_fetcher] Fetching {sym} ({args.range})...")
        res = fetch_and_store_stock(pstore, sym, range_=args.range, usd_thb_rate=usd_thb_rate)
        if "error" in res:
            print(f"  [ERROR] {sym}: {res['error']}")
            errors.append({"symbol": sym, "error": res["error"]})
        else:
            print(f"  {sym}: added={res['added']}, dups={res['duplicate']}, skipped={res['skipped']}")
            total_added += res["added"]
        time.sleep(0.3)

    if args.dry_run:
        print("\n[dry-run] Nothing written.")
        return

    phs.save(pstore_path, pstore)
    print(f"\n[historical_fetcher] Done. Total bars added: {total_added}")
    if errors:
        for e in errors:
            print(f"  {e['symbol']}: {e['error']}")

    s = phs.summary(pstore)
    print(f"[store] symbols={s['symbol_count']}, daily={s['total_daily']}, "
          f"weekly={s['total_weekly']}, monthly={s['total_monthly']}")


if __name__ == "__main__":
    main()
