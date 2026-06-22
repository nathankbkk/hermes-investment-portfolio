"""
Unit tests for render_dashboard_entry — percentage convention regression tests.

These tests pin the "all percentages are decimal ratios in Python, multiplied
by 100 in EXACTLY ONE place (format_pct)" convention. The dashboard bug
that motivated these tests was a 100× inflation in summary cards caused by
double-multiplication (compute_summary returning a percent value, format_pct
also multiplying by 100). If these tests ever fail, the percentage convention
has drifted and the dashboard summary cards are very likely wrong.

Run with: python3 -m pytest tests/test_render_dashboard_pct.py -v
"""

import unittest
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import render_dashboard_entry as rde


# ------------------------------------------------------------------
# format_pct — the single point of multiplication by 100
# ------------------------------------------------------------------

class TestFormatPct(unittest.TestCase):
    """format_pct is the ONLY function that multiplies by 100."""

    def test_positive_ratio_renders_with_plus_sign(self):
        self.assertEqual(rde.format_pct(0.0144), "+1.44%")

    def test_negative_ratio_renders_with_minus_sign(self):
        # -0.002254 * 100 = -0.2254... → "-0.23%" (rounded)
        self.assertEqual(rde.format_pct(-0.002254), "-0.23%")
        # Smaller value rounds to -0.22% (float imprecision of -0.00225 * 100)
        self.assertEqual(rde.format_pct(-0.00225), "-0.22%")

    def test_zero_renders_as_positive_zero(self):
        # The old implementation rendered "-0.00%" — make sure we don't regress.
        self.assertEqual(rde.format_pct(0), "+0.00%")

    def test_none_renders_as_em_dash(self):
        self.assertEqual(rde.format_pct(None), "—")

    def test_already_multiplied_pct_raises(self):
        """A value > 10 (i.e. > 1000% return) means someone forgot to
        divide by 100. This is the runtime guardrail for the gross
        case of the bug class that produced -22.54% / +166.29% /
        +143.75% on the dashboard.
        """
        with self.assertRaises(ValueError) as ctx:
            rde.format_pct(15.0)
        msg = str(ctx.exception)
        self.assertIn("outside the sane range", msg)
        self.assertIn("15.0", msg)

    def test_extreme_inflation_raises(self):
        """The actual inflated values the buggy dashboard would have
        printed (those that exceed the 10x / 1000% threshold).

        The 100x inflation of small ratios (e.g. 0.002254 → 0.2254) is
        too plausible to reject at runtime — a 22.54% return is
        legitimate. The protection against THAT bug comes from
        TestComputeSummary and TestRegressionChirarPortfolio, which pin
        the expected ratio values. This test catches only the gross
        inflation (≥10x) that is virtually impossible in practice.
        """
        # The dashboard's own wild inflation values
        with self.assertRaises(ValueError):
            rde.format_pct(-22.54)   # would render as "-2254.00%"
        with self.assertRaises(ValueError):
            rde.format_pct(166.29)   # would render as "+16629.00%"
        with self.assertRaises(ValueError):
            rde.format_pct(143.75)   # would render as "+14375.00%"

    def test_ratios_near_one_are_legal(self):
        """A 90% return (ratio 0.9) is plausible and must not trip the check.
        This is the trade-off: we accept that 100x-inflation of small ratios
        (e.g. 0.002254 → 0.2254) is below the threshold and won't be caught
        here — those are pinned by TestRegressionChirarPortfolio instead."""
        self.assertEqual(rde.format_pct(0.9), "+90.00%")
        self.assertEqual(rde.format_pct(-0.9), "-90.00%")
        # 22.54% return is legal (e.g. a great day on a single position)
        self.assertEqual(rde.format_pct(0.2254), "+22.54%")

    def test_huge_but_plausible_return_is_legal(self):
        """A 900% return (ratio 9.0, e.g. 10-bagger) is still legal —
        this is the edge of the threshold, not over it."""
        self.assertEqual(rde.format_pct(9.0), "+900.00%")


# ------------------------------------------------------------------
# pct_ratio — the helper used by compute_summary
# ------------------------------------------------------------------

class TestPctRatio(unittest.TestCase):
    def test_basic_division(self):
        self.assertAlmostEqual(rde.pct_ratio(80, 1000), 0.08)
        self.assertAlmostEqual(rde.pct_ratio(-50, 1000), -0.05)

    def test_zero_denominator_returns_zero(self):
        # No ZeroDivisionError crash — we explicitly guard against it.
        self.assertEqual(rde.pct_ratio(100, 0), 0.0)
        self.assertEqual(rde.pct_ratio(100, None), 0.0)

    def test_zero_numerator_returns_zero(self):
        self.assertEqual(rde.pct_ratio(0, 1000), 0.0)

    def test_output_is_decimal_ratio_not_percent(self):
        """The whole point: pct_ratio(80, 1000) returns 0.08, NOT 8.

        If this ever returns 8.0, the format_pct filter will produce 800%
        on the dashboard — the exact bug we are guarding against.
        """
        self.assertEqual(rde.pct_ratio(80, 1000), 0.08)
        # Pin the rendered string too, end-to-end
        self.assertEqual(rde.format_pct(rde.pct_ratio(80, 1000)), "+8.00%")
        # The inflation case (0.08 * 100 = 8.0) is legal at ratio = 8.0
        # (that's 800%, plausible for a 9-bagger). The real protection is
        # that callers never multiply the ratio by 100. The runtime
        # threshold of 50 catches inflation that crosses 5000% (see
        # TestFormatPct.test_exact_dashboard_bug_values_raise).


# ------------------------------------------------------------------
# compute_summary — the source of the wrong-multiplication bug
# ------------------------------------------------------------------

def _mk_position(symbol, market_value, total_invested, unrealized_pl, **extra):
    p = {
        "symbol": symbol,
        "class": "ETF",
        "currency": "THB",
        "marketValueTHB": market_value,
        "totalInvested": total_invested,
        "unrealizedPLTHB": unrealized_pl,
    }
    p.update(extra)
    return p


class TestComputeSummary(unittest.TestCase):
    def test_returns_ratio_keys_not_pct_keys(self):
        """The output dict uses `*_ratio` keys to make the convention
        unambiguous at the call site. If `*_pct` keys ever come back, a
        template will likely treat them as percent and multiply by 100
        again."""
        positions = [_mk_position("A", 1100, 1000, 100)]
        s = rde.compute_summary(positions, transactions=[])
        self.assertIn("combined_pl_ratio", s)
        self.assertIn("unrealized_pl_ratio", s)
        self.assertIn("realized_pl_ratio", s)
        # *_pct keys are kept for back-compat but must mirror _ratio keys
        for k_ratio, k_pct in [
            ("unrealized_pl_ratio", "unrealized_pl_pct"),
            ("realized_pl_ratio", "realized_pl_pct"),
            ("combined_pl_ratio", "combined_pl_pct"),
        ]:
            self.assertEqual(s[k_ratio], s[k_pct], f"{k_ratio} != {k_pct}")

    def test_ratios_are_in_sane_range(self):
        """A daily P&L ratio on a 5M THB portfolio with a 1k THB swing is
        about 0.0002. If compute_summary ever returns a value like 0.02
        (i.e. 2.0) or 2.0 (i.e. 200%), something has multiplied by 100
        upstream."""
        positions = [_mk_position("A", 5_100_000, 5_000_000, 100_000)]
        s = rde.compute_summary(positions, transactions=[])
        self.assertAlmostEqual(s["unrealized_pl_ratio"], 0.02, places=6)
        # And it must render as "+2.00%" not "+200.00%"
        self.assertEqual(rde.format_pct(s["unrealized_pl_ratio"]), "+2.00%")

    def test_combined_ratio_is_unrealized_plus_realized(self):
        positions = [_mk_position("A", 1100, 1000, 100)]
        tx = [{"type": "SELL", "realizedPL": 50, "currency": "THB"}]
        s = rde.compute_summary(positions, tx)
        self.assertAlmostEqual(s["unrealized_pl_ratio"], 0.10)
        self.assertAlmostEqual(s["realized_pl_ratio"], 0.05)
        self.assertAlmostEqual(s["combined_pl_ratio"], 0.15)
        # End-to-end render — this is the exact check that catches the
        # 100x-inflation bug
        self.assertEqual(rde.format_pct(s["combined_pl_ratio"]), "+15.00%")

    def test_zero_cost_does_not_crash(self):
        positions = [_mk_position("A", 0, 0, 0)]
        s = rde.compute_summary(positions, transactions=[])
        self.assertEqual(s["combined_pl_ratio"], 0.0)
        self.assertEqual(s["unrealized_pl_ratio"], 0.0)
        self.assertEqual(s["realized_pl_ratio"], 0.0)


# ------------------------------------------------------------------
# Regression — exact values from the production dashboard
# ------------------------------------------------------------------

class TestRegressionChirarPortfolio(unittest.TestCase):
    """Pin the actual values rendered on the user's live dashboard.

    If the percentage convention ever regresses, the math below will
    produce wildly different values, and these tests will fail loudly.
    """

    @classmethod
    def setUpClass(cls):
        portfolio = Path("/workspace/investment-agent/portfolio/chirar-portfolio")
        import json
        with open(portfolio / "positions.json") as f:
            cls.positions = json.load(f)
        with open(portfolio / "transactions.jsonl") as f:
            cls.transactions = [json.loads(line) for line in f if line.strip()]

    def test_combined_pct_renders_as_plus_1_44_percent(self):
        s = rde.compute_summary(self.positions, self.transactions)
        self.assertEqual(rde.format_pct(s["combined_pl_ratio"]), "+1.44%")

    def test_unrealized_pct_renders_as_minus_0_23_percent(self):
        s = rde.compute_summary(self.positions, self.transactions)
        self.assertEqual(rde.format_pct(s["unrealized_pl_ratio"]), "-0.23%")

    def test_realized_pct_renders_as_plus_1_66_percent(self):
        s = rde.compute_summary(self.positions, self.transactions)
        self.assertEqual(rde.format_pct(s["realized_pl_ratio"]), "+1.66%")


if __name__ == "__main__":
    unittest.main()
