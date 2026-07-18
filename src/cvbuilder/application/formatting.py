"""Shared presentation helpers (date formatting, contact lines)."""

from __future__ import annotations

_MONTHS = [
    "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


def format_month(value: str | None) -> str:
    """Turn ``"2025-11"`` into ``"Nov 2025"``; pass through other tokens."""
    if not value:
        return ""
    if value.lower() in {"present", "current"}:
        return "Present"
    parts = value.split("-")
    if len(parts) == 2 and parts[1].isdigit():
        month = int(parts[1])
        if 1 <= month <= 12:
            return f"{_MONTHS[month]} {parts[0]}"
    return value


def format_range(start: str | None, end: str | None) -> str:
    """Format a start/end pair as ``"Nov 2025 – Dec 2025"``."""
    start_s = format_month(start)
    end_s = format_month(end)
    if start_s and end_s:
        return f"{start_s} – {end_s}"
    return start_s or end_s
