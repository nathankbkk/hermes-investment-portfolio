"""
Unit tests for price_history_store module.
Run with: python3 -m pytest tests/test_price_history_store.py -v
"""

import unittest
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory



sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import price_history_store as phs


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def new_store() -> dict:
    return {
        "symbols": {},
        "metadata": {
            "version": "1.0",
            "lastUpdated": None,
            "lastAggregate": {"daily": None, "weekly": None, "monthly": None, "yearly": None},
        },
    }


# ------------------------------------------------------------------
# append_daily
# ------------------------------------------------------------------

class TestAppendDaily(unittest.TestCase):
    def test_adds_first_record(self):
        store = new_store()
        status = phs.append_daily(store, "SCHD", 32.29, currency="USD",
                                    price_thb=1058.83, usd_thb_rate=32.79,
                                    source="yahoo_scraper", record_date="2026-06-09")
        assert status == "added"
        assert "SCHD" in store["symbols"]
        rec = store["symbols"]["SCHD"]["daily"][0]
        assert rec["date"] == "2026-06-09"
        assert rec["price"] == 32.29
        assert rec["priceTHB"] == 1058.83
        assert rec["usdThbRate"] == 32.79
        assert rec["source"] == "yahoo_scraper"

    def test_duplicate_date_rejected(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.29, source="yahoo", record_date="2026-06-09")
        status2 = phs.append_daily(store, "SCHD", 33.00, source="yahoo", record_date="2026-06-09")
        assert status2 == "duplicate"
        assert len(store["symbols"]["SCHD"]["daily"]) == 1
        assert store["symbols"]["SCHD"]["daily"][0]["price"] == 32.29  # original kept

    def test_different_date_added(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.29, source="yahoo", record_date="2026-06-09")
        status2 = phs.append_daily(store, "SCHD", 33.00, source="yahoo", record_date="2026-10")
        assert status2 == "added"
        assert len(store["symbols"]["SCHD"]["daily"]) == 2

    def test_none_price_skipped(self):
        store = new_store()
        status = phs.append_daily(store, "SCHD", None, source="yahoo", record_date="2026-06-09")
        assert status == "skipped"
        assert "SCHD" not in store["symbols"]

    def test_nan_price_skipped(self):
        store = new_store()
        status = phs.append_daily(store, "SCHD", float("nan"), source="yahoo", record_date="2026-06-09")
        assert status == "skipped"

    def test_multiple_symbols_independent(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.29, source="yahoo", record_date="2026-06-09")
        phs.append_daily(store, "GOLD", 67300.0, source="gold", record_date="2026-06-09")
        phs.append_daily(store, "K-ATECH", 11.69, source="kasikorn", record_date="2026-06-09")
        assert len(store["symbols"]) == 3
        assert len(store["symbols"]["SCHD"]["daily"]) == 1
        assert len(store["symbols"]["GOLD"]["daily"]) == 1

    def test_extra_fields_attached(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.29, source="yahoo",
                         extra={"class": "STOCK", "broker": "Dime", "avgCost": 27.547},
                         record_date="2026-06-09")
        rec = store["symbols"]["SCHD"]["daily"][0]
        assert rec["class"] == "STOCK"
        assert rec["broker"] == "Dime"
        assert rec["avgCost"] == 27.547


# ------------------------------------------------------------------
# snapshot_from_positions
# ------------------------------------------------------------------

class TestSnapshotFromPositions(unittest.TestCase):
    def test_captures_all_non_cash_positions(self):
        store = new_store()
        positions = [
            {"symbol": "SCHD", "class": "STOCK", "currency": "USD",
             "currentPrice": 32.29, "usdThbRate": 32.79, "dataSource": "yahoo_scraper"},
            {"symbol": "K-ATECH", "class": "FUND", "currency": "THB",
             "currentPrice": 11.69, "dataSource": "kasikorn_scraper"},
            {"symbol": "CASH_THB", "class": "CASH", "currency": "THB",
             "currentPrice": 1.0, "dataSource": "internal"},
        ]
        results = phs.snapshot_from_positions(store, positions, usd_thb_rate=32.79)
        assert set(results.keys()) == {"SCHD", "K-ATECH"}
        assert results["SCHD"] == "added"
        assert results["K-ATECH"] == "added"

        schd_rec = store["symbols"]["SCHD"]["daily"][0]
        assert abs(schd_rec["priceTHB"] - (32.29 * 32.79)) < 0.01

        k_rec = store["symbols"]["K-ATECH"]["daily"][0]
        assert k_rec["priceTHB"] == 11.69  # THB, no conversion

    def test_duplicate_snapshot_idempotent(self):
        store = new_store()
        positions = [
            {"symbol": "SCHD", "class": "STOCK", "currency": "USD",
             "currentPrice": 32.29, "usdThbRate": 32.79, "dataSource": "yahoo"},
        ]
        phs.snapshot_from_positions(store, positions, usd_thb_rate=32.79)
        results2 = phs.snapshot_from_positions(store, positions, usd_thb_rate=32.79)
        assert results2["SCHD"] == "duplicate"
        assert len(store["symbols"]["SCHD"]["daily"]) == 1


# ------------------------------------------------------------------
# Aggregation helpers
# ------------------------------------------------------------------

class TestWeekEnd(unittest.TestCase):
    def test_week_end_saturday(self):
        # Monday 2026-06-08 -> Saturday 2026-06-13
        assert phs.week_end("2026-06-08") == "2026-06-13"
        # Saturday 2026-06-13 -> same day
        assert phs.week_end("2026-06-13") == "2026-06-13"
        # Sunday 2026-06-14 -> next Saturday 2026-06-20
        assert phs.week_end("2026-06-14") == "2026-06-20"
        # Thursday 2026-06-11 -> Saturday 2026-06-13
        assert phs.week_end("2026-06-11") == "2026-06-13"

    def test_week_end_date_object(self):
        d = date(2026, 6, 8)
        assert phs.week_end(d) == "2026-06-13"


class TestMonthEnd(unittest.TestCase):
    def test_month_end(self):
        assert phs.month_end("2026-06-08") == "2026-06"
        assert phs.month_end("2026-01-15") == "2026-01"
        assert phs.month_end("2026-12-31") == "2026-12"
        assert phs.month_end("2026-06") == "2026-06"  # already YYYY-MM


class TestYearEnd(unittest.TestCase):
    def test_year_end(self):
        assert phs.year_end("2026-06-08") == "2026"
        assert phs.year_end("2026-12-31") == "2026"
        assert phs.year_end("2026") == "2026"


# ------------------------------------------------------------------
# aggregate_weekly
# ------------------------------------------------------------------

class TestAggregateWeekly(unittest.TestCase):
    def _past_week_range(self, weeks_ago: int) -> tuple[str, str, str]:
        """Return (monday_iso, friday_iso, week_ending_iso) for a completed past week."""
        today = date.today()
        days_since_monday = today.weekday()  # Mon=0
        current_monday = today - timedelta(days=days_since_monday)
        target_monday = current_monday - timedelta(weeks=weeks_ago)
        target_friday = target_monday + timedelta(days=4)
        week_ending = target_monday + timedelta(days=5)  # Saturday
        return target_monday.isoformat(), target_friday.isoformat(), week_ending.isoformat()

    def _add_daily_for_week(self, store: dict, symbol: str, start_date: str, count: int, price: float):
        dt = date.fromisoformat(start_date)
        for i in range(count):
            d = (dt + timedelta(days=i)).isoformat()
            phs.append_daily(store, symbol, price + i * 0.1,
                             price_thb=price + i * 0.1,
                             source="test", record_date=d)

    def test_completes_week_aggregates(self):
        store = new_store()
        # Two completed past weeks (relative to today=2026-06-09)
        mon1, fri1, we1 = self._past_week_range(2)   # 2 weeks ago
        mon2, fri2, we2 = self._past_week_range(1)   # 1 week ago

        self._add_daily_for_week(store, "SCHD", mon1, 5, 32.00)
        self._add_daily_for_week(store, "SCHD", mon2, 5, 33.00)

        result = phs.aggregate_weekly(store)
        assert "SCHD" in result, f"Expected SCHD in result, got {result}"
        assert result["SCHD"] == 2, f"Expected 2 weekly records, got {result}"

        weekly = store["symbols"]["SCHD"]["weekly"]
        assert len(weekly) == 2
        today_iso = date.today().isoformat()
        for wr in weekly:
            assert wr["weekEnding"] < today_iso

    def test_partial_week_not_aggregated(self):
        store = new_store()
        today = date.today()
        mon = today - timedelta(days=today.weekday())
        phs.append_daily(store, "SCHD", 32.00, source="test", record_date=(mon).isoformat())
        phs.append_daily(store, "SCHD", 32.10, source="test", record_date=(mon + timedelta(days=1)).isoformat())

        result = phs.aggregate_weekly(store)
        assert result == {}
        assert len(store["symbols"]["SCHD"].get("weekly", [])) == 0

    def test_idempotent_re_run(self):
        store = new_store()
        mon1, fri1, we1 = self._past_week_range(1)
        self._add_daily_for_week(store, "SCHD", mon1, 5, 32.00)
        phs.aggregate_weekly(store)
        result2 = phs.aggregate_weekly(store)
        assert result2 == {}

    def test_multiple_symbols(self):
        store = new_store()
        mon1, fri1, we1 = self._past_week_range(1)
        self._add_daily_for_week(store, "SCHD", mon1, 5, 32.00)
        self._add_daily_for_week(store, "GOLD", mon1, 5, 67300.0)
        result = phs.aggregate_weekly(store)
        assert "SCHD" in result, f"SCHD missing from {result}"
        assert "GOLD" in result, f"GOLD missing from {result}"
        assert result["SCHD"] == 1
        assert result["GOLD"] == 1


# ------------------------------------------------------------------
# aggregate_monthly
# ------------------------------------------------------------------

class TestAggregateMonthly(unittest.TestCase):
    def _months_ago_date(self, months_back: int, day: int) -> date:
        """Return a date `months_back` months ago, clamped to given day."""
        m = (date.today().month - months_back - 1) % 12 + 1
        y = date.today().year - (date.today().month - months_back - 1) // 12
        return date(y, m, min(day, 28))

    def test_weeks_roll_into_month(self):
        store = new_store()
        # Two past weeks in two different months
        # Week in month-2: Mon 20 days ago to Fri 16 days ago
        base = self._months_ago_date(2, 20)
        for i in range(5):
            d = base + timedelta(days=i)
            phs.append_daily(store, "SCHD", 32.00 + i, source="test",
                             record_date=d.isoformat())
        # Week in month-1: Mon 10 days ago to Fri 6 days ago
        base2 = self._months_ago_date(1, 20)
        for i in range(5):
            d = base2 + timedelta(days=i)
            phs.append_daily(store, "SCHD", 33.00 + i, source="test",
                             record_date=d.isoformat())

        phs.aggregate_weekly(store)
        result = phs.aggregate_monthly(store)

        assert "SCHD" in result, f"SCHD missing from {result}"
        monthly = store["symbols"]["SCHD"]["monthly"]
        assert len(monthly) == 2, f"Expected 2 monthly records, got {len(monthly)}"

    def test_idempotent(self):
        store = new_store()
        base = self._months_ago_date(1, 20)
        for i in range(5):
            d = base + timedelta(days=i)
            phs.append_daily(store, "SCHD", 32.00 + i, source="test",
                             record_date=d.isoformat())
        phs.aggregate_weekly(store)
        phs.aggregate_monthly(store)
        r2 = phs.aggregate_monthly(store)
        assert r2 == {}


# ------------------------------------------------------------------
# aggregate_yearly
# ------------------------------------------------------------------

class TestAggregateYearly(unittest.TestCase):
    def _months_ago_date(self, months_back: int, day: int) -> date:
        m = (date.today().month - months_back - 1) % 12 + 1
        y = date.today().year - (date.today().month - months_back - 1) // 12
        return date(y, m, min(day, 28))

    def test_months_roll_into_year(self):
        store = new_store()
        # Build 2 monthly records in different years
        # Month in year-1
        base1 = self._months_ago_date(13, 15)
        store["symbols"]["SCHD"] = {
            "daily": [],
            "weekly": [],
            "monthly": [
                {"month": f"{base1.year:04d}-{base1.month:02d}",
                 "open": 30.0, "high": 31.0, "low": 29.0, "close": 30.5,
                 "closeTHB": 30.5, "usdThbRate": 32.0, "source": "test"},
            ],
            "yearly": [],
        }
        # Month in current year
        base2 = self._months_ago_date(1, 15)
        store["symbols"]["SCHD"]["monthly"].append(
            {"month": f"{base2.year:04d}-{base2.month:02d}",
             "open": 31.0, "high": 32.0, "low": 30.5, "close": 31.5,
             "closeTHB": 31.5, "usdThbRate": 32.0, "source": "test"}
        )
        phs.aggregate_yearly(store)
        yearly = store["symbols"]["SCHD"]["yearly"]
        assert len(yearly) == 2, f"Expected 2 yearly records, got {len(yearly)}"
        years = {r["year"] for r in yearly}
        assert years == {str(base1.year), str(base2.year)}


# ------------------------------------------------------------------
# Read helpers
# ------------------------------------------------------------------

class TestGetHelpers(unittest.TestCase):
    def test_get_daily_limit(self):
        store = new_store()
        for i in range(40):
            phs.append_daily(store, "SCHD", 32.0 + i, source="test",
                             record_date=f"2026-{i//10+1:02d}-{i%10+1:02d}")
        daily = phs.get_daily(store, "SCHD", days=10)
        assert len(daily) == 10
        assert daily[0]["price"] == 32.0 + 30  # first of last 10

    def test_get_daily_missing_symbol(self):
        store = new_store()
        assert phs.get_daily(store, "MISSING") == []

    def test_summary_counts(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.0, source="test", record_date="2026-06-09")
        phs.append_daily(store, "GOLD", 67300.0, source="test", record_date="2026-06-09")
        s = phs.summary(store)
        assert s["symbol_count"] == 2
        assert s["total_daily"] == 2


# ------------------------------------------------------------------
# Gap detection
# ------------------------------------------------------------------

class TestGapDetection(unittest.TestCase):
    def test_detects_gap_over_threshold(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.0, source="test", record_date="2026-06-01")
        phs.append_daily(store, "SCHD", 33.0, source="test", record_date="2026-06-02")
        # Skip 2026-06-03 to 2026-06-07 (5 days gap — 2026-06-03 is 1 day after 2026-06-02)
        phs.append_daily(store, "SCHD", 34.0, source="test", record_date="2026-06-08")
        gaps = phs.detect_gaps(store, "SCHD", max_gap_days=5)
        assert len(gaps) == 1
        assert gaps[0]["gapDays"] == 6
        assert gaps[0]["gapStart"] == "2026-06-02"
        assert gaps[0]["gapEnd"] == "2026-06-08"

    def test_no_gap_below_threshold(self):
        store = new_store()
        phs.append_daily(store, "SCHD", 32.0, source="test", record_date="2026-06-01")
        phs.append_daily(store, "SCHD", 33.0, source="test", record_date="2026-06-03")  # 2-day gap
        gaps = phs.detect_gaps(store, "SCHD", max_gap_days=5)
        assert gaps == []

    def test_no_gap_continuous(self):
        store = new_store()
        for i in range(10):
            d = (date(2026, 1, 1) + timedelta(days=i)).isoformat()
            phs.append_daily(store, "SCHD", 32.0 + i, source="test", record_date=d)
        gaps = phs.detect_gaps(store, "SCHD", max_gap_days=5)
        assert gaps == []


# ------------------------------------------------------------------
# Integration: load / save roundtrip
# ------------------------------------------------------------------

class TestLoadSave(unittest.TestCase):
    def test_save_load_roundtrip(self):
        with TemporaryDirectory() as tmpdir:
            store = new_store()
            phs.append_daily(store, "SCHD", 32.29, currency="USD",
                             price_thb=1058.83, usd_thb_rate=32.79,
                             source="yahoo", record_date="2026-06-09")

            path = Path(tmpdir) / "price_history.json"
            phs.save(path, store)
            loaded = phs.load(path)

            assert "SCHD" in loaded["symbols"]
            assert loaded["symbols"]["SCHD"]["daily"][0]["price"] == 32.29
            assert loaded["metadata"]["lastUpdated"] is not None

    def test_load_missing_file_returns_scaffold(self):
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "nonexistent.json"
            store = phs.load(path)
            assert store["symbols"] == {}
            assert store["metadata"]["version"] == "1.0"


if __name__ == "__main__":
    import unittest
    unittest.main()
