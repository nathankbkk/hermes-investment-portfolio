# Thai Fund NAV Scraping — Known Limitations

## Historical NAV Availability

Thai fund websites (Kasikorn Asset, UOBAM, SCBAM) **do not publish historical NAV via public scrapers**. Each website only serves the current NAV value. This is a structural constraint of the data providers, not a code bug.

**Implications for price history:**
- Daily snapshots of Thai fund positions will record the **same NAV value** repeatedly
- The store deduplicates by date, so no harm done — but daily records are redundant
- Thai investors typically DCA monthly — **monthly snapshots** are more appropriate and meaningful
- True historical analysis for Thai funds requires a paid data provider (Bloomberg, Reuters, etc.)

**Workaround in Phase 1 design:**
- `append_daily()` deduplicates by `(symbol, date)` — repeated daily NAVs are silently skipped
- For Thai funds, consider running `snapshot` only on the **last day of each month** instead of daily
- Phase 2 may add a `--period monthly` flag to the snapshot command specifically for Thai funds

## USDTHB Historical Rate

Yahoo Finance `USDTHB=X` supports `range=5y` — historical USD/THB rates ARE available.
This is the primary use case for Phase 2: backfill historical portfolio value in THB terms.

## Test Date Anti-Pattern

When writing unit tests for aggregation logic, **never hardcode future dates**. Tests that assume specific calendar dates will silently fail once `date.today()` passes those dates.

**Wrong:**
```python
# Fails when today > 2026-06-15
self._add_daily_for_week(store, "SCHD", "2026-06-08", 5, 32.00)
```

**Correct — use date.today()-relative helpers:**
```python
def _past_week_range(self, weeks_ago: int) -> tuple[str, str, str]:
    today = date.today()
    days_since_monday = today.weekday()
    current_monday = today - timedelta(days=days_since_monday)
    target_monday = current_monday - timedelta(weeks=weeks_ago)
    week_ending = target_monday + timedelta(days=5)  # Saturday
    return target_monday.isoformat(), week_ending.isoformat()
```

The same principle applies to any date-dependent logic tested via unit tests.
