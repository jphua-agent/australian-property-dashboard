"""Normalization helpers and unified data record structures."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Keep common Australian suburb tokens formatted cleanly
_LOWER_WORDS = {"of", "the", "and", "at", "on", "in", "by"}
_UPPER_WORDS = {"cbd", "act", "nsw", "vic", "sa"}
_MC_RE = re.compile(r"\bMc([a-z])")
_APOS_RE = re.compile(r"([A-Za-z])'([A-Z])\b")


@dataclass(frozen=True)
class SuburbPriceRecord:
    """Single suburb price observation in the unified schema."""

    state: str            # NSW | VIC | SA
    suburb: str           # Normalized Title Case suburb name
    postcode: str         # 4-digit postcode if available, else ""
    lga: str              # Council / LGA if available, else ""
    property_type: str    # house | unit | land
    granularity: str      # annual | quarterly
    period: str           # "2025" for annual, "2026-Q3" for quarterly
    median_price: int     # AUD whole dollars
    sales_count: Optional[int]  # Number of settled sales (None for VIC annual)
    source: str           # Source identifier (e.g. "VGNSW", "VGV", "VGSA")
    is_derived: bool = False  # True for SA annual weighted rollups derived from quarters


def normalize_suburb_name(raw: str) -> str:
    """Convert raw suburb strings into clean, consistent Australian Title Case."""
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", " ", raw.strip())
    if not cleaned:
        return ""

    # Preserve parentheses content cleanly, e.g. "ST KILDA (VIC)" -> "St Kilda"
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()

    words = cleaned.lower().split(" ")
    formatted: list[str] = []
    for idx, word in enumerate(words):
        if not word:
            continue
        if word in _UPPER_WORDS:
            formatted.append(word.upper())
        elif idx > 0 and word in _LOWER_WORDS:
            formatted.append(word)
        elif "-" in word:
            formatted.append("-".join(part.capitalize() for part in word.split("-")))
        else:
            formatted.append(word.capitalize())

    result = " ".join(formatted)
    # Fix Mc* names (e.g. McMahons Point, McLaren Vale) and possessives (O'Connor, St Mary's)
    result = _MC_RE.sub(lambda m: f"Mc{m.group(1).upper()}", result)
    result = re.sub(r"\bO'([a-z])", lambda m: f"O'{m.group(1).upper()}", result)
    result = _APOS_RE.sub(lambda m: f"{m.group(1)}'{m.group(2).lower()}", result)
    return result


def parse_price(value) -> Optional[int]:
    """Parse numeric or formatted currency strings into whole AUD integers."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if value != value:  # NaN
            return None
        val = int(round(value))
        return val if val > 0 else None

    s = str(value).strip()
    if not s or s.lower() in {"na", "n/a", "-", "null", "none", ""}:
        return None
    s = s.replace("$", "").replace(",", "").replace(" ", "")
    try:
        val = int(round(float(s)))
        return val if val > 0 else None
    except ValueError:
        return None


def parse_int(value) -> Optional[int]:
    """Parse an integer count safely."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if value != value:
            return None
        return int(round(value))
    s = str(value).strip().replace(",", "")
    if not s or s.lower() in {"na", "n/a", "-", "null", "none"}:
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def period_sort_key(period: str) -> tuple[int, int]:
    """Sort key for both annual ('2025') and quarterly ('2025-Q3') periods."""
    if "-Q" in period:
        yr, q = period.split("-Q", 1)
        return (int(yr), int(q))
    return (int(period), 0)
