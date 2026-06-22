"""
Performance Analytics — time-series metrics for portfolio price history.

Provides:
- Simple Moving Average (SMA): 7-day, 20-day, 30-day, 90-day
- Exponential Moving Average (EMA): 12-day, 26-day (for MACD)
- MACD (12, 26, 9)
- Bollinger Bands
- Portfolio-level performance: total return, annualized return, volatility, drawdown
- Per-symbol performance attribution by period

Usage:
    from performance_analytics import get_ma, get_performance, get_drawdown
    result = get_ma(store, "SCHD", periods=[7, 20, 30])
    result = get_performance(store, "SCHD", period="3mo")
    result = get_portfolio_performance(store, positions)
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Literal

# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _parse_date(d: str | date) -> date:
    if isinstance(d, date):
        return d
    return date.fromisoformat(d)


def _dates_match(d1: date, d2: date) -> bool:
    return d1 == d2


def _sorted_daily(sym: dict) -> list[dict]:
    """Return daily records sorted oldest→newest."""
    return sorted(sym.get("daily", []), key=lambda r: r["date"])


def _sorted_weekly(sym: dict) -> list[dict]:
    return sorted(sym.get("weekly", []), key=lambda r: r["weekEnding"])


def _sorted_monthly(sym: dict) -> list[dict]:
    return sorted(sym.get("monthly", []), key=lambda r: r["month"])


# ------------------------------------------------------------------
# Moving Average
# ------------------------------------------------------------------


def sma(prices: list[float], period: int) -> list[float | None]:
    """
    Compute Simple Moving Average over a price list.
    Returns list of same length — None for first (period-1) values.

    Args:
        prices: List of prices oldest→newest
        period: SMA window size (e.g. 7, 20, 30)

    Returns:
        List of SMA values (None where insufficient data)
    """
    if len(prices) < period:
        return [None] * len(prices)

    result: list[float | None] = [None] * (period - 1)
    window_sum = sum(prices[:period])
    result.append(round(window_sum / period, 6))

    for i in range(period, len(prices)):
        window_sum = window_sum - prices[i - period] + prices[i]
        result.append(round(window_sum / period, 6))

    return result


def ema(prices: list[float], period: int) -> list[float | None]:
    """
    Compute Exponential Moving Average.
    Uses standard smoothing factor: k = 2 / (period + 1)

    Returns list of same length — None for first values.
    """
    if len(prices) < period:
        return [None] * len(prices)

    k = 2 / (period + 1)
    # Seed EMA with SMA of first `period` prices
    seed = sum(prices[:period]) / period
    result: list[float | None] = [None] * (period - 1)
    result.append(round(seed, 6))

    for i in range(period, len(prices)):
        val = prices[i] * k + result[-1] * (1 - k)
        result.append(round(val, 6))

    return result


def macd(
    prices: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """
    Compute MACD line, signal line, and histogram.

    Returns: (macd_line, signal_line, histogram)
    - macd_line[i] = EMA(fast)[i] - EMA(slow)[i]
    - signal_line = EMA(macd_line, signal_period)
    - histogram = macd_line - signal_line
    """
    ema_fast = ema(prices, fast)
    ema_slow = ema(prices, slow)

    macd_line: list[float | None] = []
    for f, s in zip(ema_fast, ema_slow):
        if f is None or s is None:
            macd_line.append(None)
        else:
            macd_line.append(round(f - s, 6))

    # Signal = EMA of MACD line (skip Nones at start)
    # Find first valid MACD value
    first_valid = next((i for i, v in enumerate(macd_line) if v is not None), None)
    if first_valid is None or len(macd_line) < first_valid + slow:
        return macd_line, [None] * len(macd_line), [None] * len(macd_line)

    # For signal, use only valid values
    valid_macd = [v for v in macd_line if v is not None]
    valid_signal = ema(valid_macd, signal)

    signal_line: list[float | None] = [None] * len(macd_line)
    histogram: list[float | None] = [None] * len(macd_line)

    # Map back
    valid_idx = 0
    for i, v in enumerate(macd_line):
        if v is None:
            continue
        sig_val = valid_signal[valid_idx]
        signal_line[i] = sig_val
        histogram[i] = round(v - sig_val, 6) if sig_val is not None else None
        valid_idx += 1

    return macd_line, signal_line, histogram


def bollinger_bands(
    prices: list[float],
    period: int = 20,
    std_mult: float = 2.0,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """
    Compute Bollinger Bands: upper, middle (SMA), lower.

    Returns: (upper_band, middle_band, lower_band)
    """
    middle = sma(prices, period)
    upper: list[float | None] = []
    lower: list[float | None] = []

    for i, m_val in enumerate(middle):
        if m_val is None:
            upper.append(None)
            lower.append(None)
            continue

        window = prices[max(0, i - period + 1):i + 1]
        if len(window) < period:
            upper.append(None)
            lower.append(None)
            continue

        mean = m_val
        variance = sum((p - mean) ** 2 for p in window) / period
        std = math.sqrt(variance)
        upper.append(round(mean + std_mult * std, 6))
        lower.append(round(mean - std_mult * std, 6))

    return upper, middle, lower


# ------------------------------------------------------------------
# High-level wrappers using price_history store
# ------------------------------------------------------------------


def get_ma(
    store: dict,
    symbol: str,
    periods: list[int] = [7, 20, 30],
    price_field: str = "close",
) -> dict[str, Any]:
    """
    Compute SMAs for a symbol from its daily records.

    Args:
        store: price_history store dict
        symbol: ticker symbol
        periods: list of SMA periods to compute
        price_field: "close", "open", "high", "low", "priceTHB"

    Returns:
        {
            "symbol": str,
            "field": str,
            "prices": [...],       # aligned price list
            "dates": [...],         # ISO date strings aligned to prices
            "ma_7": [...],          # None where insufficient data
            "ma_20": [...],
            ...
        }
    """
    sym = store.get("symbols", {}).get(symbol, {})
    daily = _sorted_daily(sym)

    if not daily:
        return {"symbol": symbol, "error": "No daily data", "ma": {}}

    prices = [r.get(price_field, r.get("price")) for r in daily]
    dates = [r["date"] for r in daily]

    result: dict[str, Any] = {
        "symbol": symbol,
        "field": price_field,
        "dates": dates,
        "prices": prices,
        "ma": {},
    }
    for p in periods:
        result["ma"][f"ma_{p}"] = sma(prices, p)

    # Also compute EMA
    for p in [12, 26]:
        result["ma"][f"ema_{p}"] = ema(prices, p)

    macd_line, signal_line, histogram = macd(prices)
    result["ma"]["macd_line"] = macd_line
    result["ma"]["macd_signal"] = signal_line
    result["ma"]["macd_histogram"] = histogram

    bb_upper, bb_middle, bb_lower = bollinger_bands(prices)
    result["ma"]["bb_upper"] = bb_upper
    result["ma"]["bb_middle"] = bb_middle
    result["ma"]["bb_lower"] = bb_lower

    return result


# ------------------------------------------------------------------
# Performance metrics
# ------------------------------------------------------------------


def _period_return(prices: list[float], start: float, end: float) -> float | None:
    if not start or start == 0:
        return None
    return round((end - start) / start * 100, 4)


def get_performance(
    store: dict,
    symbol: str,
    period: str = "1mo",
    price_field: str = "close",
) -> dict[str, Any]:
    """
    Compute performance metrics for a symbol over a given period.

    period: "1wk", "1mo", "3mo", "6mo", "1y", "all"
    price_field: "close" (default) or "priceTHB" for USD stocks in THB

    Returns dict with: total_return, annualized_return, volatility,
    max_drawdown, win_rate, sharpe_ratio (approx), period_start, period_end
    """
    sym = store.get("symbols", {}).get(symbol, {})
    daily = _sorted_daily(sym)

    if not daily:
        return {"symbol": symbol, "error": "No daily data"}

    # Determine cutoff date
    today = date.today()
    period_days = {
        "1wk": 7, "1mo": 30, "3mo": 90,
        "6mo": 180, "1y": 365, "all": None,
    }
    days = period_days.get(period)
    cutoff = today - timedelta(days=days) if days else None

    # Filter to period
    if cutoff:
        filtered = [r for r in daily if _parse_date(r["date"]) >= cutoff]
    else:
        filtered = daily

    if len(filtered) < 2:
        return {"symbol": symbol, "error": f"Not enough data for period {period}"}

    prices = [r.get(price_field, r.get("price")) for r in filtered]
    dates = [r["date"] for r in filtered]
    start_price = prices[0]
    end_price = prices[-1]

    total_return = _period_return(prices, start_price, end_price)

    # Annualized return
    n_days = len(prices)
    if days and total_return is not None:
        years = n_days / 365.0
        annualized = round(((1 + total_return / 100) ** (1 / years) - 1) * 100, 4) if years > 0 else None
    else:
        annualized = None

    # Volatility (annualized std dev of daily returns)
    daily_returns: list[float] = []
    for i in range(1, len(prices)):
        if prices[i - 1] and prices[i] and prices[i - 1] != 0:
            ret = (prices[i] - prices[i - 1]) / prices[i - 1]
            daily_returns.append(ret)

    if daily_returns:
        mean_ret = sum(daily_returns) / len(daily_returns)
        variance = sum((r - mean_ret) ** 2 for r in daily_returns) / len(daily_returns)
        daily_vol = math.sqrt(variance)
        annualized_vol = round(daily_vol * math.sqrt(252) * 100, 4)
    else:
        annualized_vol = None

    # Max drawdown
    peak = prices[0]
    max_dd = 0.0
    for p in prices:
        if p > peak:
            peak = p
        dd = (p - peak) / peak * 100
        if dd < max_dd:
            max_dd = round(dd, 4)

    # Win rate
    wins = sum(1 for r in daily_returns if r > 0)
    win_rate = round(wins / len(daily_returns) * 100, 2) if daily_returns else None

    # Approximate Sharpe Ratio (risk-free = 0 for simplicity)
    if annualized_vol and annualized_vol > 0 and annualized is not None:
        sharpe = round(annualized / annualized_vol, 4)
    else:
        sharpe = None

    return {
        "symbol": symbol,
        "period": period,
        "field": price_field,
        "start_date": dates[0],
        "end_date": dates[-1],
        "n_days": n_days,
        "start_price": start_price,
        "end_price": end_price,
        "total_return_pct": total_return,
        "annualized_return_pct": annualized,
        "annualized_volatility_pct": annualized_vol,
        "max_drawdown_pct": max_dd,
        "win_rate_pct": win_rate,
        "sharpe_ratio_approx": sharpe,
        "daily_prices": dict(zip(dates, prices)),
    }


def get_portfolio_performance(
    store: dict,
    positions: list[dict],
    period: str = "1mo",
) -> dict[str, Any]:
    """
    Compute portfolio-level performance by aggregating all positions.

    Returns per-symbol and portfolio totals.
    """
    # Non-cash positions only
    positions_ = [
        p for p in positions
        if not p.get("symbol", "").startswith("CASH")
        and p.get("class", "").upper() != "CASH"
    ]

    total_value = sum(p.get("marketValueTHB", 0) or 0 for p in positions_)
    weights = {
        p["symbol"]: (p.get("marketValueTHB", 0) or 0) / total_value
        for p in positions_
        if total_value > 0
    }

    per_symbol = {}
    for p in positions_:
        sym = p["symbol"]
        pf = get_performance(store, sym, period=period, price_field="priceTHB")
        if "error" not in pf:
            per_symbol[sym] = pf

    # Weighted average return = sum of (return_pct * weight)
    weighted_return = 0.0
    for sym, pf in per_symbol.items():
        w = weights.get(sym, 0)
        ret = pf.get("total_return_pct") or 0
        weighted_return += ret * w

    return {
        "period": period,
        "per_symbol": per_symbol,
        "weights": weights,
        "portfolio_return_pct": round(weighted_return, 4),
        "total_value_thb": total_value,
    }


# ------------------------------------------------------------------
# Gap / stale data detection
# ------------------------------------------------------------------


def get_stale_symbols(
    store: dict,
    max_gap_days: int = 5,
) -> list[dict]:
    """
    Find all symbols with gaps in daily data larger than max_gap_days.
    Returns list of gap objects.
    """
    from price_history_store import detect_gaps as _detect_gaps

    stale = []
    for symbol, sym_data in store.get("symbols", {}).items():
        gaps = _detect_gaps(store, symbol, max_gap_days=max_gap_days)
        stale.extend(gaps)
    return stale
