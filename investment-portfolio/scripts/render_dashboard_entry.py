#!/usr/bin/env python3
"""
Render portfolio dashboard HTML from positions.json using Jinja2 template.

Usage:
    python3 scripts/render_dashboard_entry.py [portfolio_name]

If portfolio_name is omitted, reads .active_portfolio file.
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict

from jinja2 import Environment, FileSystemLoader, select_autoescape

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace, get_scripts_dir

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def get_project_root() -> Path:
    """Return workspace root (where portfolio data lives)."""
    return WORKSPACE


def load_portfolio(portfolio_name: str) -> dict:
    """Load positions.json, config.json, transactions.jsonl, and watchlist.json for a portfolio."""
    root = get_project_root()
    portfolio_dir = root / "portfolio" / portfolio_name

    positions_path = portfolio_dir / "positions.json"
    config_path = portfolio_dir / "config.json"
    transactions_path = portfolio_dir / "transactions.jsonl"
    watchlist_path = portfolio_dir / "watchlist.json"

    if not positions_path.exists():
        raise FileNotFoundError(f"positions.json not found: {positions_path}")

    with open(positions_path, "r", encoding="utf-8") as f:
        positions = json.load(f)

    config = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

    # Load transactions from JSONL
    transactions = []
    if transactions_path.exists():
        with open(transactions_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        transactions.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

    # Load watchlist
    watchlist = []
    if watchlist_path.exists():
        with open(watchlist_path, "r", encoding="utf-8") as f:
            watchlist_data = json.load(f)
            # Handle both list format and dict format
            if isinstance(watchlist_data, list):
                watchlist = watchlist_data
            else:
                watchlist = watchlist_data.get("watchlist", [])

    return {
        "name": portfolio_name,
        "dir": portfolio_dir,
        "positions": positions,
        "config": config,
        "transactions": transactions,
        "watchlist": watchlist,
    }


def compute_summary(positions: list, transactions: list = None) -> dict:
    """Compute portfolio summary metrics from positions and transactions."""
    total_value_thb = sum(p.get("marketValueTHB", 0) or 0 for p in positions)
    total_cost_thb = sum(p.get("totalInvested", 0) or 0 for p in positions)
    unrealized_pl_thb = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)

    # Find USD/THB rate from any USD position
    usd_thb_rate = 1.0
    for p in positions:
        if p.get("currency") == "USD" and p.get("usdThbRate"):
            usd_thb_rate = p["usdThbRate"]
            break

    # Calculate realized P&L from transactions (SELL type with realizedPL)
    realized_pl_thb = 0.0
    if transactions:
        for tx in transactions:
            if tx.get("type") == "SELL" and tx.get("realizedPL") is not None:
                # Convert USD realized P&L to THB if needed
                currency = tx.get("currency", "THB")
                fx_rate = tx.get("usdThbRate", 1.0) or 1.0
                if currency == "USD":
                    realized_pl_thb += tx["realizedPL"] * fx_rate
                else:
                    realized_pl_thb += tx["realizedPL"]

    combined_pl_thb = unrealized_pl_thb + realized_pl_thb
    # IMPORTANT: store as decimal RATIO, not percent. The `format_pct`
    # template filter is the single place that multiplies by 100.
    # See format_pct() docstring for the full convention.
    combined_pl_ratio = pct_ratio(combined_pl_thb, total_cost_thb)
    unrealized_pl_ratio = pct_ratio(unrealized_pl_thb, total_cost_thb)
    realized_pl_ratio = pct_ratio(realized_pl_thb, total_cost_thb)

    # Compute cash value (sum of all CASH class positions)
    cash_value_thb = sum(
        p.get("marketValueTHB", 0) or 0 for p in positions if (p.get("class") or "").upper() == "CASH"
    )

    return {
        "total_value_thb": total_value_thb,
        "total_cost_thb": total_cost_thb,
        "cash_value_thb": cash_value_thb,
        "unrealized_pl_thb": unrealized_pl_thb,
        "unrealized_pl_ratio": unrealized_pl_ratio,
        # *_pct keys mirror *_ratio keys for back-compat with any caller
        # still using the old name. Both names refer to the SAME ratio
        # value — neither is a percentage. The single point of *100 is
        # format_pct(). See format_pct() docstring.
        "unrealized_pl_pct": unrealized_pl_ratio,
        "realized_pl_thb": realized_pl_thb,
        "realized_pl_ratio": realized_pl_ratio,
        "realized_pl_pct": realized_pl_ratio,
        "combined_pl_thb": combined_pl_thb,
        "combined_pl_ratio": combined_pl_ratio,
        "combined_pl_pct": combined_pl_ratio,
        "usd_thb_rate": usd_thb_rate,
    }


def build_chart_data(positions: list) -> dict:
    """Build data for P&L bar chart (top 10 by absolute P&L)."""
    sorted_positions = sorted(
        positions,
        key=lambda p: abs(p.get("unrealizedPLTHB", 0) or 0),
        reverse=True,
    )[:10]

    labels = [p["symbol"] for p in sorted_positions]
    data = [p.get("unrealizedPLTHB", 0) or 0 for p in sorted_positions]
    colors = [
        "#2D5A4A" if (p.get("unrealizedPLTHB", 0) or 0) >= 0 else "#B85C5C"
        for p in sorted_positions
    ]

    return {
        "labels": labels,
        "data": data,
        "colors": colors,
    }


def build_allocation(positions: list) -> dict:
    """Group positions by asset class and compute weights."""
    by_class = defaultdict(float)
    for p in positions:
        cls = p.get("class", "OTHER")
        by_class[cls] += p.get("weight", 0) or 0
    return dict(by_class)


def format_thb(value: float) -> str:
    """Format number as Thai Baht."""
    return f"฿{value:,.2f}"


def format_num(value: float, decimals: int = 2) -> str:
    """Format number with specified decimals."""
    return f"{value:,.{decimals}f}"


def format_pct(value: float) -> str:
    """Format a decimal RATIO as a percentage string with sign.

    Convention (enforced across the entire dashboard):
        All percentage values flowing through the template are stored as
        decimal RATIOS in Python (e.g. 0.0144 means 1.44%), and the FINAL
        multiplication by 100 happens HERE — exactly once, in exactly one
        place. Do not multiply by 100 anywhere upstream of this filter.

    Args:
        value: Decimal ratio (e.g. 0.0144 for 1.44%). Must be in the
               range (-1000, 1000). Values outside this range almost
               certainly indicate a double-multiplication bug upstream.

    Returns:
        Formatted string with explicit sign and 2 decimals (e.g. "+1.44%",
        "-0.23%", "+0.00%"). Negative zero collapses to "+0.00%".
    """
    if value is None:
        return "—"
    if abs(value) > 10:
        # 10 = 1000% return. Anything above this is almost certainly
        # a double-multiplication bug upstream. Catches the wild-inflation
        # values from the original dashboard bug (22.54, 166.29, 143.75).
        # The 100x-inflation of small ratios (e.g. 0.002254 → 0.2254)
        # is too plausible to catch here — that protection is in the
        # regression tests in tests/test_render_dashboard_pct.py.
        raise ValueError(
            f"format_pct got {value!r} which is outside the sane range "
            f"(-10, 10) for a portfolio ratio. Did you forget to divide "
            f"by 100, or pass a percent value (e.g. 1.44) instead of a "
            f"ratio (e.g. 0.0144)?"
        )
    # Normalise negative zero so we don't render "-0.00%"
    if value == 0:
        return "+0.00%"
    sign = "+" if value > 0 else "-"
    return f"{sign}{abs(value) * 100:.2f}%"


def pct_ratio(numerator: float, denominator: float) -> float:
    """Compute a percentage ratio in the dashboard's standard convention.

    Returns `numerator / denominator` as a decimal ratio. Use the result
    with `format_pct()` (or the `| fmt_pct` template filter) to render.
    NEVER multiply the result by 100 — that is `format_pct`'s job.

    Example:
        pct_ratio(80, 1000)   # → 0.08   (i.e. 8%)
        pct_ratio(-50, 1000)  # → -0.05  (i.e. -5%)

    Returns 0.0 when `denominator` is zero (no division-by-zero crash).
    """
    return (numerator / denominator) if denominator else 0.0


# ------------------------------------------------------------------
# Inline SVG price-history chart (no JS, no Chart.js)
# ------------------------------------------------------------------
# Geometry — matches the visual style of the dashboard summary cards
CHART_W = 900
CHART_H = 360
PAD = {"top": 24, "right": 24, "bottom": 48, "left": 76}
PLOT_W = CHART_W - PAD["left"] - PAD["right"]
PLOT_H = CHART_H - PAD["top"] - PAD["bottom"]

TIMEFRAMES = [
    {"key": "7",   "label": "1W",  "days": 7},
    {"key": "30",  "label": "1M",  "days": 30},
    {"key": "90",  "label": "3M",  "days": 90},
    {"key": "180", "label": "6M",  "days": 180},
    {"key": "all", "label": "All", "days": None},
]


def _fmt_money(v, currency):
    if v is None:
        return "—"
    if currency == "USD":
        return f"${v:,.4f}" if v < 100 else f"${v:,.2f}"
    return f"฿{v:,.4f}" if v < 100 else f"฿{v:,.2f}"


def _fmt_date_short(d):
    from datetime import datetime as _dt
    return _dt.fromisoformat(d).strftime("%b %-d")


def _compute_sma(prices, period):
    """Simple moving average: None for first (period-1) values, then rolling mean.

    Mirrors the behaviour of performance_analytics.sma. Only emits a value when
    the entire window is non-None, so a gap in the data is treated as a real gap.
    """
    n = len(prices)
    out = [None] * n
    window = []
    for i, p in enumerate(prices):
        window.append(p)
        if len(window) > period:
            window.pop(0)
        if len(window) == period and all(x is not None for x in window):
            out[i] = round(sum(window) / period, 6)
    return out


def _make_svg_path(arr, x_at, y_at, color, width, dash=None, opacity=1.0):
    """Build SVG <path> string from array, splitting at None values to avoid drawing across gaps."""
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    op_attr = f' opacity="{opacity}"' if opacity < 1 else ""
    segments = []
    current = []
    for i, v in enumerate(arr):
        if v is None:
            if len(current) >= 2:
                segments.append(current)
            current = []
        else:
            current.append((x_at(i), y_at(v)))
    if len(current) >= 2:
        segments.append(current)
    paths = []
    for seg in segments:
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in seg)
        paths.append(
            f'<path d="{d}" stroke="{color}" stroke-width="{width}" fill="none" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash_attr}{op_attr}/>'
        )
    return "\n".join(paths)


def _build_svg_for_window(dates, prices, ma7, ma20, ma30, currency, sym, tf):
    """Build inline SVG content for one (symbol, timeframe) window.
    MAs are wrapped in <g class='ma7'/'ma20'/'ma30'> for CSS-only show/hide.
    """
    if not dates:
        return ""

    all_vals = [p for p in prices if p is not None]
    for arr in (ma7, ma20, ma30):
        all_vals.extend(v for v in arr if v is not None)
    y_min, y_max = min(all_vals), max(all_vals)
    if y_min == y_max:
        y_min -= 1
        y_max += 1
    y_pad = (y_max - y_min) * 0.08
    y_min -= y_pad
    y_max += y_pad

    n = len(dates)

    def x_at(i):
        return PAD["left"] + (i / max(1, n - 1)) * PLOT_W

    def y_at(v):
        return PAD["top"] + (1 - (v - y_min) / (y_max - y_min)) * PLOT_H

    parts = []

    # Gridlines + Y-axis labels (5 horizontal lines)
    n_grid = 5
    for i in range(n_grid + 1):
        y = PAD["top"] + (i / n_grid) * PLOT_H
        v = y_max - (i / n_grid) * (y_max - y_min)
        parts.append(
            f'<line x1="{PAD["left"]}" y1="{y:.1f}" x2="{CHART_W - PAD["right"]}" y2="{y:.1f}" '
            f'stroke="#e8e4d8" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{PAD["left"] - 8}" y="{y + 3.5:.1f}" text-anchor="end" '
            f'font-family="ui-monospace,monospace" font-size="10" fill="#6b6b5e">{_fmt_money(v, currency)}</text>'
        )

    # X-axis labels (6 evenly spaced)
    n_xlabels = min(6, n)
    if n_xlabels >= 2:
        for i in range(n_xlabels):
            idx = round(i * (n - 1) / (n_xlabels - 1))
            x = x_at(idx)
            parts.append(
                f'<text x="{x:.1f}" y="{CHART_H - PAD["bottom"] + 16:.1f}" text-anchor="middle" '
                f'font-family="ui-monospace,monospace" font-size="10" fill="#6b6b5e">{_fmt_date_short(dates[idx])}</text>'
            )

    # MA lines wrapped in <g> for CSS toggling
    parts.append('<g class="ma30">')
    parts.append(_make_svg_path(ma30, x_at, y_at, "#A87E5E", 1.2, dash="4 3", opacity=0.55))
    parts.append("</g>")
    parts.append('<g class="ma20">')
    parts.append(_make_svg_path(ma20, x_at, y_at, "#C4956A", 1.2, dash="4 3", opacity=0.7))
    parts.append("</g>")
    parts.append('<g class="ma7">')
    parts.append(_make_svg_path(ma7, x_at, y_at, "#E8A87C", 1.4, dash="4 3"))
    parts.append("</g>")

    # Price line (always visible, no toggle group)
    parts.append(_make_svg_path(prices, x_at, y_at, "#2D5A4A", 2.0))

    # Last-point dot + price label
    last_valid = next((i for i in range(len(prices) - 1, -1, -1) if prices[i] is not None), None)
    if last_valid is not None:
        lx, ly = x_at(last_valid), y_at(prices[last_valid])
        parts.append(
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="#2D5A4A" '
            f'stroke="#fdfcf7" stroke-width="1.5"/>'
        )
        label = _fmt_money(prices[last_valid], currency)
        lx_label = max(PAD["left"] + 30, lx - len(label) * 6 - 8)
        parts.append(
            f'<text x="{lx_label:.1f}" y="{ly - 8:.1f}" font-family="ui-monospace,monospace" '
            f'font-size="10" font-weight="600" fill="#2D5A4A">{label}</text>'
        )

    # Plot frame
    parts.append(
        f'<rect x="{PAD["left"]}" y="{PAD["top"]}" width="{PLOT_W}" height="{PLOT_H}" '
        f'fill="none" stroke="#2D5A4A" stroke-width="0.5" opacity="0.3"/>'
    )
    return "\n".join(parts)


def build_inline_pl_chart(pl_data: dict) -> str:
    """Build inline SVG bar chart for the summary P&L (top 10 by absolute P&L).

    No JS, no Chart.js. Returns the full <svg> string.
    """
    labels = pl_data.get("labels", [])
    data = pl_data.get("data", [])
    colors = pl_data.get("colors", [])
    if not data:
        return '<svg viewBox="0 0 900 280"></svg>'

    # Geometry
    W, H = 900, 280
    PAD = {"top": 28, "right": 24, "bottom": 46, "left": 70}
    PLOT_W = W - PAD["left"] - PAD["right"]
    PLOT_H = H - PAD["top"] - PAD["bottom"]

    y_min = min(data)
    y_max = max(data)
    # Always include zero in the y range
    y_lo = min(y_min, 0)
    y_hi = max(y_max, 0)
    y_range = y_hi - y_lo
    if y_range == 0:
        y_range = 1
    y_pad = y_range * 0.12
    y_lo -= y_pad
    y_hi += y_pad
    y_range = y_hi - y_lo

    def y_at(v):
        return PAD["top"] + (1 - (v - y_lo) / y_range) * PLOT_H

    y_zero = y_at(0)
    n = len(data)
    slot_w = PLOT_W / n
    bar_w = slot_w * 0.7

    def x_at(i):
        return PAD["left"] + i * slot_w + (slot_w - bar_w) / 2

    def fmt_thb(v):
        if abs(v) >= 1_000_000:
            return f"฿{v/1_000_000:.1f}M"
        if abs(v) >= 1_000:
            return f"฿{v/1_000:.0f}k"
        return f"฿{v:,.0f}"

    parts = []
    parts.append(
        f'<svg class="pl-chart" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid meet">'
    )

    # Gridlines (5 horizontal)
    n_grid = 5
    for i in range(n_grid + 1):
        y = PAD["top"] + (i / n_grid) * PLOT_H
        v = y_hi - (i / n_grid) * (y_hi - y_lo)
        parts.append(
            f'<line x1="{PAD["left"]}" y1="{y:.1f}" x2="{W - PAD["right"]}" y2="{y:.1f}" '
            f'stroke="#e8e6e1" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{PAD["left"] - 8}" y="{y + 3.5:.1f}" text-anchor="end" '
            f'font-family="Inter, system-ui, sans-serif" font-size="10" fill="#7A7A7A">{fmt_thb(v)}</text>'
        )

    # Zero baseline (darker)
    parts.append(
        f'<line x1="{PAD["left"]}" y1="{y_zero:.1f}" x2="{W - PAD["right"]}" y2="{y_zero:.1f}" '
        f'stroke="#7A7A7A" stroke-width="0.8"/>'
    )

    # Bars
    for i, (label, v, color) in enumerate(zip(labels, data, colors)):
        bx = x_at(i)
        if v >= 0:
            by = y_at(v)
            bh = y_zero - by
        else:
            by = y_zero
            bh = y_at(v) - y_zero
        # Bar
        parts.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" '
            f'fill="{color}" rx="4" ry="4"/>'
        )
        # Value label above/below the bar
        label_y = by - 6 if v >= 0 else by + bh + 14
        text_anchor = "middle"
        parts.append(
            f'<text x="{bx + bar_w/2:.1f}" y="{label_y:.1f}" text-anchor="{text_anchor}" '
            f'font-family="Inter, system-ui, sans-serif" font-size="10" font-weight="600" '
            f'fill="{color}">{fmt_thb(v)}</text>'
        )
        # X-axis label (symbol)
        parts.append(
            f'<text x="{bx + bar_w/2:.1f}" y="{H - PAD["bottom"] + 16:.1f}" text-anchor="middle" '
            f'font-family="ui-monospace, monospace" font-size="10" fill="#7A7A7A">{label}</text>'
        )

    # Plot frame
    parts.append(
        f'<rect x="{PAD["left"]}" y="{PAD["top"]}" width="{PLOT_W}" height="{PLOT_H}" '
        f'fill="none" stroke="#2D5A4A" stroke-width="0.5" opacity="0.3"/>'
    )
    parts.append('</svg>')
    return "\n".join(parts)


def build_inline_chart(holdings: list, pstore: dict) -> tuple[str, str, list]:
    """Build inline SVG price-history chart with CSS-only switcher (no JS).

    Returns (chart_html, chart_css, chart_syms) where:
      - chart_html: the full <div class='chart-card'> block to drop into the template
      - chart_css:  extra CSS rules for the :has()-based visibility + active labels
      - chart_syms: ordered list of {sym, class, currency, n} for downstream use
    """
    chart_syms = []  # ordered list — drives tab order
    seen_syms = set()

    for pos in holdings:
        sym = pos["symbol"]
        if sym.startswith("CASH"):
            continue
        if sym in seen_syms:
            # Dedup — positions.json may contain the same symbol in two
            # class buckets (e.g. GOLD as both physical and ETF). Chart by symbol only.
            continue
        seen_syms.add(sym)
        sym_store = pstore.get("symbols", {}).get(sym, {})
        daily = sym_store.get("daily", [])
        if len(daily) < 7:
            continue
        chart_syms.append({
            "sym": sym,
            "class": pos.get("class", ""),
            "currency": pos.get("currency", "THB"),
            "n": len(daily),
        })

    if not chart_syms:
        return "", "", []

    # ------------------------------------------------------------------
    # Build per-(sym, tf) SVG and per-(sym, tf) perf strip
    # ------------------------------------------------------------------
    chart_blocks = []
    perf_blocks = []
    meta_blocks = []
    visibility_rules = []
    sym_active_rules = []
    tf_active_rules = []

    for sym_idx, meta in enumerate(chart_syms):
        sym = meta["sym"]
        currency = meta["currency"]
        sym_store = pstore.get("symbols", {}).get(sym, {})
        daily = sorted(sym_store.get("daily", []), key=lambda r: r["date"])
        full_dates = [r["date"] for r in daily]
        full_prices = [float(r.get("price", r.get("priceTHB"))) if r.get("price", r.get("priceTHB")) is not None else None for r in daily]
        full_ma7 = _compute_sma(full_prices, 7)
        full_ma20 = _compute_sma(full_prices, 20)
        full_ma30 = _compute_sma(full_prices, 30)

        for tf_def in TIMEFRAMES:
            tf_key = tf_def["key"]
            tf_days = tf_def["days"]
            if tf_days is None:
                # 'all' — show full history
                d_win = full_dates
                p_win = full_prices
                ma7_win = full_ma7
                ma20_win = full_ma20
                ma30_win = full_ma30
            else:
                start = max(0, len(full_dates) - tf_days)
                d_win = full_dates[start:]
                p_win = full_prices[start:]
                ma7_win = full_ma7[start:]
                ma20_win = full_ma20[start:]
                ma30_win = full_ma30[start:]

            svg_inner = _build_svg_for_window(d_win, p_win, ma7_win, ma20_win, ma30_win, currency, sym, tf_key)
            chart_blocks.append(
                f'<svg class="ds-chart" data-sym-idx="{sym_idx}" data-tf="{tf_key}" '
                f'data-sym="{sym}" viewBox="0 0 {CHART_W} {CHART_H}" '
                f'preserveAspectRatio="xMidYMid meet">{svg_inner}</svg>'
            )

            # Perf strip for this window
            if p_win and p_win[0] is not None and p_win[-1] is not None:
                first_p = p_win[0]
                last_p = p_win[-1]
                # `ret` is a RATIO (e.g. 0.0144 = 1.44%). format_pct will
                # multiply by 100. Same convention as compute_summary.
                ret = ((last_p - first_p) / first_p) if first_p else 0
                ret_cls = "positive" if ret >= 0 else "negative"
                high = max((p for p in p_win if p is not None), default=0)
                low = min((p for p in p_win if p is not None), default=0)
            else:
                ret, first_p, last_p, high, low = 0, 0, 0, 0, 0
                ret_cls = "positive"

            perf_blocks.append(
                f'<div class="ds-perf" data-sym-idx="{sym_idx}" data-tf="{tf_key}">'
                f'<div class="perf-item"><span class="perf-label">Return</span>'
                f'<span class="perf-value {ret_cls}">{format_pct(ret)}</span></div>'
                f'<div class="perf-item"><span class="perf-label">Open</span>'
                f'<span class="perf-value">{_fmt_money(first_p, currency)}</span></div>'
                f'<div class="perf-item"><span class="perf-label">Latest</span>'
                f'<span class="perf-value">{_fmt_money(last_p, currency)}</span></div>'
                f'<div class="perf-item"><span class="perf-label">High</span>'
                f'<span class="perf-value">{_fmt_money(high, currency)}</span></div>'
                f'<div class="perf-item"><span class="perf-label">Low</span>'
                f'<span class="perf-value">{_fmt_money(low, currency)}</span></div>'
                f'<div class="perf-item"><span class="perf-label">Range</span>'
                f'<span class="perf-value">{_fmt_date_short(d_win[0]) if d_win else "—"} → {_fmt_date_short(d_win[-1]) if d_win else "—"}</span></div>'
                f'</div>'
            )

            # chart-meta (range + bar count)
            meta_blocks.append(
                f'<div class="ds-meta" data-sym-idx="{sym_idx}" data-tf="{tf_key}">'
                f'{_fmt_date_short(d_win[0]) if d_win else "—"} → {_fmt_date_short(d_win[-1]) if d_win else "—"} · {len(d_win)} bars'
                f'</div>'
            )

            # CSS rule to show this (sym, tf) combo when its inputs are checked
            visibility_rules.append(
                f'.chart-card:has(> #ds-{sym_idx}:checked):has(> #dt-{tf_key}:checked) '
                f'> .chart-stack > .ds-chart[data-sym-idx="{sym_idx}"][data-tf="{tf_key}"] {{ display: block; }}'
            )
            visibility_rules.append(
                f'.chart-card:has(> #ds-{sym_idx}:checked):has(> #dt-{tf_key}:checked) '
                f'> .perf-stack > .ds-perf[data-sym-idx="{sym_idx}"][data-tf="{tf_key}"] {{ display: flex; }}'
            )
            visibility_rules.append(
                f'.chart-card:has(> #ds-{sym_idx}:checked):has(> #dt-{tf_key}:checked) '
                f'> .chart-header > .chart-title-area > .ds-meta[data-sym-idx="{sym_idx}"][data-tf="{tf_key}"] {{ display: block; }}'
            )

    # ------------------------------------------------------------------
    # Build inputs (sym radio + tf radio + MA checkbox)
    # ------------------------------------------------------------------
    inputs_html = []
    # Symbol radio inputs (hidden — driven by symbol-tabs labels via for= attribute)
    for i, meta in enumerate(chart_syms):
        checked = " checked" if i == 0 else ""
        inputs_html.append(f'<input type="radio" name="ds-sym" id="ds-{i}" class="ds-sym"{checked}>')
    # Timeframe radio inputs (hidden — driven by tf-tabs labels)
    for tf_def in TIMEFRAMES:
        checked = " checked" if tf_def["key"] == "30" else ""
        inputs_html.append(f'<input type="radio" name="ds-tf" id="dt-{tf_def["key"]}" class="ds-tf"{checked}>')
    # MA checkboxes (also drive the CSS — but visible too, styled as toggle chips)
    inputs_html.append('<input type="checkbox" id="dma7" class="ds-ma" data-ma="7" checked>')
    inputs_html.append('<input type="checkbox" id="dma20" class="ds-ma" data-ma="20" checked>')
    inputs_html.append('<input type="checkbox" id="dma30" class="ds-ma" data-ma="30">')

    # Symbol tab labels — these are the clickable chips users see
    sym_labels = []
    for i, meta in enumerate(chart_syms):
        sym_labels.append(
            f'<label for="ds-{i}" class="sym-tab"><span class="sym-name">{meta["sym"]}</span>'
            f'<span class="sym-meta">{meta["class"]} · {meta["n"]}d</span></label>'
        )
    # Timeframe tab labels
    tf_labels = []
    for tf_def in TIMEFRAMES:
        tf_labels.append(
            f'<label for="dt-{tf_def["key"]}" class="tf-tab">{tf_def["label"]}</label>'
        )
    # MA toggle labels — the checkbox is the visible control; label styles it
    ma_labels = [
        '<label for="dma7" class="ma-toggle"><span class="ma-box"></span>MA7</label>',
        '<label for="dma20" class="ma-toggle"><span class="ma-box"></span>MA20</label>',
        '<label for="dma30" class="ma-toggle"><span class="ma-box"></span>MA30</label>',
    ]

    # Active label CSS rules
    for i, meta in enumerate(chart_syms):
        sym_active_rules.append(
            f'.chart-card:has(> #ds-{i}:checked) > .chart-header > .chart-controls > .symbol-tabs '
            f'> label.sym-tab[for="ds-{i}"] {{ background: var(--accent); color: white; border-color: var(--accent); }}'
        )
        sym_active_rules.append(
            f'.chart-card:has(> #ds-{i}:checked) > .chart-header > .chart-controls > .symbol-tabs '
            f'> label.sym-tab[for="ds-{i}"] .sym-meta {{ color: rgba(255,255,255,0.75); }}'
        )
    for tf_def in TIMEFRAMES:
        tf_active_rules.append(
            f'.chart-card:has(> #dt-{tf_def["key"]}:checked) > .chart-header > .chart-controls > .tf-tabs '
            f'> label.tf-tab[for="dt-{tf_def["key"]}"] {{ background: var(--accent); color: white; border-color: var(--accent); }}'
        )

    # Assemble chart HTML
    chart_html = (
        f'<!-- Price History Chart (inline SVG, no JS, no Chart.js) -->\n'
        f'<div class="chart-card" id="chartCard">\n'
        + "\n".join("  " + s for s in inputs_html) + "\n"
        f'  <div class="chart-header">\n'
        f'    <div class="chart-title-area">\n'
        f'      <h2>Price History</h2>\n'
        + "\n".join("      " + s for s in meta_blocks) + "\n"
        f'    </div>\n'
        f'    <div class="chart-controls">\n'
        f'      <div class="symbol-tabs">\n'
        + "\n".join("        " + s for s in sym_labels) + "\n"
        f'      </div>\n'
        f'      <div class="tf-tabs">\n'
        + "\n".join("        " + s for s in tf_labels) + "\n"
        f'      </div>\n'
        f'      <div class="ma-toggles">\n'
        + "\n".join("        " + s for s in ma_labels) + "\n"
        f'      </div>\n'
        f'    </div>\n'
        f'  </div>\n'
        f'  <div class="chart-stack">\n'
        + "\n".join("    " + s for s in chart_blocks) + "\n"
        f'  </div>\n'
        f'  <div class="perf-stack">\n'
        + "\n".join("    " + s for s in perf_blocks) + "\n"
        f'  </div>\n'
        f'</div>\n'
    )

    # Assemble CSS rules
    chart_css_parts = [
        # Hide all chart variants by default; specific :has() rules show the active one
        "  /* Inline chart visibility — CSS-only switcher (no JS) */",
        "  .ds-chart, .ds-perf, .ds-meta { display: none; }",
        "  .ds-chart { width: 100%; height: auto; max-height: 70vh; background: var(--bg-elevated, #fdfcf7); border-radius: 6px; }",
        "  .ds-perf { display: none; gap: 1.5rem; margin-top: 0.75rem; padding-top: 0.75rem; border-top: 1px solid var(--border-default, #e8e4d8); flex-wrap: wrap; }",
        "  .perf-stack .ds-perf .perf-item { display: flex; flex-direction: column; }",
        "  .perf-stack .ds-perf .perf-label { font-size: 0.72rem; color: var(--text-tertiary, #6b6b5e); text-transform: uppercase; letter-spacing: 0.04em; }",
        "  .perf-stack .ds-perf .perf-value { font-size: 0.95rem; font-weight: 600; font-family: ui-monospace, monospace; }",
        "  .perf-stack .ds-perf .perf-value.positive { color: var(--pos, #2D5A4A); }",
        "  .perf-stack .ds-perf .perf-value.negative { color: var(--neg, #B85C5C); }",
        # Hide MA groups by default; show only when their checkbox is checked
        "  .ds-chart .ma7, .ds-chart .ma20, .ds-chart .ma30 { display: none; }",
        "  .chart-card:has(> #dma7:checked) .ds-chart .ma7 { display: inline; }",
        "  .chart-card:has(> #dma20:checked) .ds-chart .ma20 { display: inline; }",
        "  .chart-card:has(> #dma30:checked) .ds-chart .ma30 { display: inline; }",
    ] + visibility_rules + sym_active_rules + tf_active_rules

    return chart_html, "\n".join(chart_css_parts), chart_syms


def render_dashboard(portfolio_name: str, output_path: Path | None = None) -> Path:
    """Render dashboard HTML for a portfolio."""
    portfolio = load_portfolio(portfolio_name)
    positions = portfolio["positions"]
    transactions = portfolio.get("transactions", [])
    watchlist = portfolio.get("watchlist", [])
    summary = compute_summary(positions, transactions)
    chart_data = build_chart_data(positions)
    allocation = build_allocation(positions)

    # Get ALL transactions sorted by date desc, pass all for pagination
    all_transactions = sorted(
        [tx for tx in transactions if tx.get("type") in ("BUY", "SELL")],
        key=lambda tx: tx.get("date", "") + tx.get("timestamp", ""),
        reverse=True,
    )

    # Split positions into holdings (FUND / STOCK / GOLD) and cash (CASH).
    # Sort by unrealized P&L (THB) descending so the default view matches the
    # primary sort column (Unrealized P&L) that the user can interact with.
    def _is_cash(p: dict) -> bool:
        return (p.get("class") or "").upper() == "CASH"

    holdings = [p for p in positions if not _is_cash(p)]
    cash = [p for p in positions if _is_cash(p)]

    holdings_sorted = sorted(
        holdings, key=lambda p: p.get("unrealizedPLTHB", 0) or 0, reverse=True
    )
    cash_sorted = sorted(
        cash, key=lambda p: p.get("unrealizedPLTHB", 0) or 0, reverse=True
    )

    # Determine market status based on current time (Bangkok)
    now = datetime.now()
    hour = now.hour
    market_status = "Market Open" if 9 <= hour < 16 else "Market Closed"

    # Jinja2 setup
    templates_dir = SCRIPT_DIR / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )

    # Register custom filters
    env.filters["fmt_thb"] = format_thb
    env.filters["fmt_num"] = format_num
    env.filters["fmt_pct"] = format_pct

    template = env.get_template("portfolio-dashboard.html.j2")

    # Design tokens
    class_colors = {
        "FUND": "#2D5A4A",
        "STOCK": "#A87E5E",
        "GOLD": "#C4956A",
        "CASH": "#8C8C81",
    }
    class_labels = {
        "FUND": "Thai Funds",
        "STOCK": "US Stocks",
        "GOLD": "Gold",
        "CASH": "Cash",
    }
    icon_colors = [
        "#2D5A4A", "#4A7C6F", "#A87E5E", "#C4956A", "#5E5E55",
        "#8C8C81", "#1B4332", "#3D665B", "#8D6E4E", "#6E543C",
    ]

    # ------------------------------------------------------------------
    # Price history chart — inline SVG with CSS-only switcher (no JS)
    # ------------------------------------------------------------------
    chart_html = ""
    chart_css = ""
    chart_syms = []
    try:
        import price_history_store as phs

        pstore = phs.load(portfolio["dir"] / "price_history.json")
        chart_html, chart_css, chart_syms = build_inline_chart(holdings_sorted, pstore)
    except Exception:
        # Fail silently — chart is optional
        chart_html, chart_css, chart_syms = "", "", []

    # P&L bar chart — also inline SVG (replaces the old Chart.js bar chart)
    pl_chart_html = build_inline_pl_chart(chart_data)

    context = {
        "portfolio_name": portfolio_name.replace("-", " ").title(),
        "timestamp": now.strftime("%d %b %Y, %H:%M"),
        "market_status": market_status,
        "total_value_thb": summary["total_value_thb"],
        "cash_value_thb": summary["cash_value_thb"],
        "unrealized_pl_thb": summary["unrealized_pl_thb"],
        "unrealized_pl_pct": summary["unrealized_pl_ratio"],
        "unrealized_pl_ratio": summary["unrealized_pl_ratio"],
        "realized_pl_thb": summary["realized_pl_thb"],
        "realized_pl_pct": summary["realized_pl_ratio"],
        "realized_pl_ratio": summary["realized_pl_ratio"],
        "combined_pl_thb": summary["combined_pl_thb"],
        "combined_pl_pct": summary["combined_pl_ratio"],
        "combined_pl_ratio": summary["combined_pl_ratio"],
        "usd_thb_rate": summary["usd_thb_rate"],
        "positions": holdings_sorted,
        "cash_positions": cash_sorted,
        "holdings_count": len(holdings_sorted),
        "cash_count": len(cash_sorted),
        "allocation_by_class": allocation,
        "class_colors": class_colors,
        "class_labels": class_labels,
        "icon_colors": icon_colors,
        "pl_chart_labels": chart_data["labels"],
        "pl_chart_data": chart_data["data"],
        "pl_chart_colors": chart_data["colors"],
        "pl_chart_html": pl_chart_html,
        "recent_transactions": all_transactions,
        "watchlist": watchlist,
        "chart_html": chart_html,
        "chart_css": chart_css,
        "chart_syms": chart_syms,
    }

    html = template.render(**context)

    if output_path is None:
        output_path = portfolio["dir"] / "portfolio-dashboard.html"

    output_path.write_text(html, encoding="utf-8")
    print(json.dumps({
        "status": "rendered",
        "portfolio": portfolio_name,
        "output": str(output_path),
        "positions": len(positions),
        "total_value_thb": summary["total_value_thb"],
    }))
    return output_path


def main():
    root = get_project_root()
    active_file = root / ".active_portfolio"

    if len(sys.argv) > 1:
        portfolio_name = sys.argv[1]
    elif active_file.exists():
        portfolio_name = active_file.read_text().strip()
    else:
        print("Usage: python3 render_dashboard_entry.py [portfolio_name]", file=sys.stderr)
        sys.exit(1)

    render_dashboard(portfolio_name)


if __name__ == "__main__":
    main()
