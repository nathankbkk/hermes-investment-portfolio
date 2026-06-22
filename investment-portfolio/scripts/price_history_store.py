"""
PriceHistoryStore — Append-only time-series storage for portfolio price history.

Schema (price_history.json):
{
  "symbols": {
    "<SYMBOL>": {
      "class": "STOCK|FUND|GOLD|FX",
      "currency": "THB|USD",
      "broker": "string",
      "daily":   [{ date, price, priceTHB, usdThbRate, source, fetchedAt }],
      "weekly":  [{ weekEnding, open, high, low, close, closeTHB, volume, usdThbRate, source }],
      "monthly": [{ month, open, high, low, close, closeTHB, avgPrice, avgPriceTHB, usdThbRate, source }],
      "yearly":  [{ year, open, high, low, close, closeTHB, avgPrice, avgPriceTHB, usdThbRate, source }]
    }
  },
  "metadata": {
    "version": "1.0",
    "lastUpdated": "ISO-8601",
    "lastAggregate": { "daily": "date", "weekly": "date", "monthly": "date", "yearly": "date" }
  }
}

Key principles:
- Append-only for daily records (never overwrite — enables gap detection)
- Idempotent aggregation (safe to re-run — deduplicates by key)
- Lazy aggregation (only compute when records cross period boundary)
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

# ------------------------------------------------------------------
# Types
# ------------------------------------------------------------------

DailyRecord = dict[str, Any]
WeeklyRecord = dict[str, Any]
MonthlyRecord = dict[str, Any]
SymbolStore = dict[str, Any]
PriceHistory = dict[str, Any]

# ------------------------------------------------------------------
# ISO helpers
# ------------------------------------------------------------------


def today_str() -> str:
    return date.today().isoformat()


def week_end(dt: date | str) -> str:
    """Return the ISO week-ending Saturday for a given date."""
    if isinstance(dt, str):
        dt = date.fromisoformat(dt)
    # Python: weekday() -> Mon=0, Sun=6; ISO week starts Mon, ends Sat
    days_until_sat = (5 - dt.weekday()) % 7
    sat = dt + timedelta(days=days_until_sat)
    return sat.isoformat()


def month_end(dt: date | str) -> str:
    """Return 'YYYY-MM' for the calendar month containing the date."""
    if isinstance(dt, str) and len(dt) == 7:
        return dt  # already 'YYYY-MM'
    if isinstance(dt, str):
        dt = date.fromisoformat(dt)
    return f"{dt.year:04d}-{dt.month:02d}"


def year_end(dt: date | str) -> str:
    """Return 'YYYY' for the year containing the date."""
    if isinstance(dt, str) and len(dt) == 4 and dt.isdigit():
        return dt
    if isinstance(dt, str):
        dt = date.fromisoformat(dt)
    return str(dt.year)


# ------------------------------------------------------------------
# Core CRUD
# ------------------------------------------------------------------


def load(path: Path) -> PriceHistory:
    """Load existing price history, or return empty scaffold."""
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        # Normalize: always have metadata
        if "metadata" not in raw:
            raw["metadata"] = {"version": "1.0", "lastUpdated": None, "lastAggregate": {}}
        return raw
    return {
        "symbols": {},
        "metadata": {
            "version": "1.0",
            "lastUpdated": None,
            "lastAggregate": {"daily": None, "weekly": None, "monthly": None, "yearly": None},
        },
    }


def save(path: Path, store: PriceHistory) -> None:
    """Write store atomically (write → temp → rename)."""
    store["metadata"]["lastUpdated"] = datetime.now().isoformat()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.rename(path)


# ------------------------------------------------------------------
# Append daily record (idempotent — skips duplicate date per symbol)
# ------------------------------------------------------------------


def append_daily(
    store: PriceHistory,
    symbol: str,
    price: float,
    *,
    currency: str = "THB",
    price_thb: float | None = None,
    usd_thb_rate: float = 1.0,
    source: str = "unknown",
    record_date: str | None = None,
    extra: dict | None = None,
    # Optional OHLC fields (from historical fetcher)
    open_: float | None = None,
    high: float | None = None,
    low: float | None = None,
    close: float | None = None,
    volume: int | None = None,
) -> Literal["added", "duplicate", "skipped"]:
    """
    Append a daily OHLC record for a symbol.

    Returns:
        "added"     — new record inserted
        "duplicate" — record for this date already exists (no-op)
        "skipped"   — price is None or invalid
    """
    if price is None or (isinstance(price, float) and math.isnan(price)):
        return "skipped"

    record_date = record_date or today_str()
    sym = store.setdefault("symbols", {}).setdefault(symbol, {
        "daily": [], "weekly": [], "monthly": [], "yearly": []
    })

    # Deduplicate by date
    if any(r["date"] == record_date for r in sym.get("daily", [])):
        return "duplicate"

    rec: dict[str, Any] = {
        "date": record_date,
        "price": round(float(price), 6),
        "priceTHB": round(float(price_thb or price), 6),
        "usdThbRate": round(float(usd_thb_rate), 6),
        "source": source,
        "fetchedAt": datetime.now().isoformat(),
    }
    # Attach OHLC if provided (from Yahoo historical fetcher)
    if open_ is not None:
        rec["open"] = round(float(open_), 6)
    if high is not None:
        rec["high"] = round(float(high), 6)
    if low is not None:
        rec["low"] = round(float(low), 6)
    if close is not None:
        rec["close"] = round(float(close), 6)
    if volume is not None:
        rec["volume"] = int(volume)
    if extra:
        rec.update(extra)

    sym.setdefault("daily", []).append(rec)
    return "added"


# ------------------------------------------------------------------
# Enrich from positions (capture current prices as a daily snapshot)
# ------------------------------------------------------------------


def snapshot_from_positions(
    store: PriceHistory,
    positions: list[dict],
    usd_thb_rate: float = 1.0,
) -> dict[str, Literal["added", "duplicate", "skipped"]]:
    """
    Iterate positions and append daily record for each.
    Returns dict mapping symbol -> status.
    """
    results = {}
    for pos in positions:
        sym = pos.get("symbol", "")
        if not sym or sym.startswith("CASH"):
            continue

        price = pos.get("currentPrice")
        currency = pos.get("currency", "THB")

        if currency == "USD":
            price_thb = (price * usd_thb_rate) if price else None
        else:
            price_thb = price

        status = append_daily(
            store,
            symbol=sym,
            price=price,
            currency=currency,
            price_thb=price_thb,
            usd_thb_rate=usd_thb_rate,
            source=pos.get("dataSource", "position_snapshot"),
            extra={
                "class": pos.get("class"),
                "broker": pos.get("broker"),
                "avgCost": pos.get("avgCost"),
            },
        )
        results[sym] = status
    return results


# ------------------------------------------------------------------
# Aggregation helpers
# ------------------------------------------------------------------


def _ohlc(records: list[DailyRecord]) -> dict:
    """Compute OHL (open/high/low/close) from a list of daily records."""
    prices = [r["priceTHB"] for r in records if r.get("priceTHB") is not None]
    if not prices:
        return {"open": None, "high": None, "low": None, "close": None}
    return {
        "open": prices[0],
        "high": max(prices),
        "low": min(prices),
        "close": prices[-1],
    }


def _avg(records: list[DailyRecord], field: str = "priceTHB") -> float | None:
    vals = [r[field] for r in records if r.get(field) is not None]
    return round(sum(vals) / len(vals), 6) if vals else None


# ------------------------------------------------------------------
# Daily → Weekly aggregation
# Group daily records by Saturday week-ending date
# ------------------------------------------------------------------


def aggregate_weekly(store: PriceHistory) -> dict[str, int]:
    """
    For every symbol with daily records, roll up completed weeks into weekly bars.
    Only weeks where the Saturday has passed are aggregated (no partial weeks).

    Returns {symbol: count of new weekly records added}.
    """
    today = date.today()
    added: dict[str, int] = {}

    for symbol, sym_data in store.get("symbols", {}).items():
        daily = sym_data.get("daily", [])
        if not daily:
            continue

        # Group by week-ending (Saturday)
        weeks: dict[str, list[DailyRecord]] = {}
        for rec in daily:
            we = week_end(rec["date"])
            # Only aggregate if week has already ended
            if date.fromisoformat(we) < today:
                weeks.setdefault(we, []).append(rec)

        # Load existing weekly keys to deduplicate
        existing_weeks = {r["weekEnding"] for r in sym_data.get("weekly", [])}
        new_records: list[WeeklyRecord] = []

        for we, recs in sorted(weeks.items()):
            if we in existing_weeks:
                continue
            ohlc = _ohlc(recs)
            wr: WeeklyRecord = {
                "weekEnding": we,
                "open": ohlc["open"],
                "high": ohlc["high"],
                "low": ohlc["low"],
                "close": ohlc["close"],
                "closeTHB": ohlc["close"],
                "volume": len(recs),  # count of trading days in week
                "usdThbRate": recs[-1].get("usdThbRate"),
                "source": "aggregated",
            }
            new_records.append(wr)

        if new_records:
            sym_data.setdefault("weekly", []).extend(new_records)
            added[symbol] = len(new_records)

    return added


# ------------------------------------------------------------------
# Weekly → Monthly aggregation
# Use the weekEnding Saturday to determine which calendar month it belongs to
# ------------------------------------------------------------------


def aggregate_monthly(store: PriceHistory) -> dict[str, int]:
    """
    Roll up weekly records into monthly bars.
    A week belongs to the month containing its Saturday.

    Returns {symbol: count of new monthly records added}.
    """
    added: dict[str, int] = {}

    for symbol, sym_data in store.get("symbols", {}).items():
        weekly = sym_data.get("weekly", [])
        if not weekly:
            continue

        # Group by 'YYYY-MM'
        months: dict[str, list[WeeklyRecord]] = {}
        for rec in weekly:
            we_date = date.fromisoformat(rec["weekEnding"])
            month_key = f"{we_date.year:04d}-{we_date.month:02d}"
            months.setdefault(month_key, []).append(rec)

        existing_months = {r["month"] for r in sym_data.get("monthly", [])}
        new_records: list[MonthlyRecord] = []

        for month_key, recs in sorted(months.items()):
            if month_key in existing_months:
                continue
            ohlc = _ohlc(recs)
            mr: MonthlyRecord = {
                "month": month_key,
                "open": ohlc["open"],
                "high": ohlc["high"],
                "low": ohlc["low"],
                "close": ohlc["close"],
                "closeTHB": ohlc["close"],
                "avgPrice": _avg(recs, "close"),
                "avgPriceTHB": _avg(recs, "closeTHB"),
                "usdThbRate": recs[-1].get("usdThbRate"),
                "source": "aggregated",
            }
            new_records.append(mr)

        if new_records:
            sym_data.setdefault("monthly", []).extend(new_records)
            added[symbol] = len(new_records)

    return added


# ------------------------------------------------------------------
# Monthly → Yearly aggregation
# ------------------------------------------------------------------


def aggregate_yearly(store: PriceHistory) -> dict[str, int]:
    """Roll up monthly records into yearly bars."""
    added: dict[str, int] = {}

    for symbol, sym_data in store.get("symbols", {}).items():
        monthly = sym_data.get("monthly", [])
        if not monthly:
            continue

        years: dict[str, list[MonthlyRecord]] = {}
        for rec in monthly:
            yr = rec["month"][:4]
            years.setdefault(yr, []).append(rec)

        existing_years = {r["year"] for r in sym_data.get("yearly", [])}
        new_records: list[dict] = []

        for yr, recs in sorted(years.items()):
            if yr in existing_years:
                continue
            ohlc = _ohlc(recs)
            yr_rec = {
                "year": yr,
                "open": ohlc["open"],
                "high": ohlc["high"],
                "low": ohlc["low"],
                "close": ohlc["close"],
                "closeTHB": ohlc["close"],
                "avgPrice": _avg(recs, "close"),
                "avgPriceTHB": _avg(recs, "closeTHB"),
                "usdThbRate": recs[-1].get("usdThbRate"),
                "source": "aggregated",
            }
            new_records.append(yr_rec)

        if new_records:
            sym_data.setdefault("yearly", []).extend(new_records)
            added[symbol] = len(new_records)

    return added


# ------------------------------------------------------------------
# Read helpers
# ------------------------------------------------------------------


def get_symbol(store: PriceHistory, symbol: str) -> dict | None:
    return store.get("symbols", {}).get(symbol)


def get_daily(
    store: PriceHistory,
    symbol: str,
    days: int = 30,
) -> list[DailyRecord]:
    """Return the last `days` daily records for a symbol, newest last."""
    sym = get_symbol(store, symbol)
    if not sym:
        return []
    records = sorted(sym.get("daily", []), key=lambda r: r["date"])
    return records[-days:] if days else records


def get_weekly(
    store: PriceHistory,
    symbol: str,
    weeks: int = 12,
) -> list[WeeklyRecord]:
    sym = get_symbol(store, symbol)
    if not sym:
        return []
    records = sorted(sym.get("weekly", []), key=lambda r: r["weekEnding"])
    return records[-weeks:] if weeks else records


def get_monthly(
    store: PriceHistory,
    symbol: str,
    months: int = 12,
) -> list[MonthlyRecord]:
    sym = get_symbol(store, symbol)
    if not sym:
        return []
    records = sorted(sym.get("monthly", []), key=lambda r: r["month"])
    return records[-months:] if months else records


def summary(store: PriceHistory) -> dict:
    """Return a human-readable summary of what's in the store."""
    symbols = store.get("symbols", {})
    total_daily = sum(len(s.get("daily", [])) for s in symbols.values())
    total_weekly = sum(len(s.get("weekly", [])) for s in symbols.values())
    total_monthly = sum(len(s.get("monthly", [])) for s in symbols.values())
    total_yearly = sum(len(s.get("yearly", [])) for s in symbols.values())
    last_updated = store.get("metadata", {}).get("lastUpdated")
    last_agg = store.get("metadata", {}).get("lastAggregate", {})
    return {
        "symbols": list(symbols.keys()),
        "symbol_count": len(symbols),
        "total_daily": total_daily,
        "total_weekly": total_weekly,
        "total_monthly": total_monthly,
        "total_yearly": total_yearly,
        "lastUpdated": last_updated,
        "lastAggregate": last_agg,
    }


# ------------------------------------------------------------------
# Gap detection
# ------------------------------------------------------------------


def detect_gaps(store: PriceHistory, symbol: str, max_gap_days: int = 5) -> list[dict]:
    """
    Find gaps in daily records larger than max_gap_days.
    Useful for alerting on stale data.
    """
    sym = get_symbol(store, symbol)
    if not sym:
        return []
    daily = sorted(sym.get("daily", []), key=lambda r: r["date"])
    gaps = []
    for i in range(1, len(daily)):
        prev = date.fromisoformat(daily[i - 1]["date"])
        curr = date.fromisoformat(daily[i]["date"])
        delta = (curr - prev).days
        if delta > max_gap_days:
            gaps.append({
                "symbol": symbol,
                "gapStart": daily[i - 1]["date"],
                "gapEnd": daily[i]["date"],
                "gapDays": delta,
            })
    return gaps
