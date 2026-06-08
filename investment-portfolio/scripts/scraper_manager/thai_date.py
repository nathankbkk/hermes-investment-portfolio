"""
Thai date → ISO 8601 date converter.
Handles:
  - Full month:   "24 เมษายน 2569"
  - Abbreviated:   "24 เม.ย. 2569"
  - Slash format:  "27/04/2569"
"""

import re
from datetime import datetime

THAI_MONTHS_FULL = {
    "มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4,
    "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7, "สิงหาคม": 8,
    "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12,
}

THAI_MONTHS_ABB = {
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4,
    "พ.ค.": 5, "มิ.ย.": 6, "ก.ค.": 7, "ส.ค.": 8,
    "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
}


def thai_date_to_iso(thai_date: str) -> str | None:
    """
    Convert a Thai date string to ISO 8601 (YYYY-MM-DD).

    Supports:
      - Full month:   "24 เมษายน 2569"
      - Abbreviated:  "24 เม.ย. 2569"
      - Slash format: "27/04/2569"

    Returns None if the date cannot be parsed.
    """
    if not thai_date:
        return None

    # Slash format: DD/MM/BBBB (Thai Buddhist year)
    slash = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", thai_date.strip())
    if slash:
        d, m, y = slash.groups()
        be_year = int(y)
        ad_year = be_year - 543
        try:
            return datetime(ad_year, int(m), int(d)).strftime("%Y-%m-%d")
        except ValueError:
            return None

    # Full / abbreviated month: "DD month YYYY"
    # Try full month names first
    for month_name, month_num in THAI_MONTHS_FULL.items():
        if month_name in thai_date:
            parts = thai_date.strip().split()
            try:
                day = int(parts[0])
                be_year = int(parts[-1])
                ad_year = be_year - 543
                return datetime(ad_year, month_num, day).strftime("%Y-%m-%d")
            except (ValueError, IndexError):
                return None

    # Try abbreviated month names
    for month_name, month_num in THAI_MONTHS_ABB.items():
        if month_name in thai_date:
            parts = thai_date.strip().split()
            try:
                day = int(parts[0])
                be_year = int(parts[-1])
                ad_year = be_year - 543
                return datetime(ad_year, month_num, day).strftime("%Y-%m-%d")
            except (ValueError, IndexError):
                return None

    return None
