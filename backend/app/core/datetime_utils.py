from datetime import datetime, timezone, timedelta, date
from typing import Optional, Union

# Indian Standard Time (UTC+05:30)
IST_TIMEZONE = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    """Return the current datetime in Indian Standard Time (IST)."""
    return datetime.now(IST_TIMEZONE)


def _parse_iso_if_str(dt: Optional[Union[datetime, date, str]]) -> Optional[Union[datetime, date]]:
    if isinstance(dt, str):
        raw = dt.strip()
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return date.fromisoformat(raw[:10])
    return dt


def format_indian_12h(
    dt: Optional[Union[datetime, date, str]], 
    include_tz: bool = False
) -> Optional[str]:
    """
    Format a datetime object into Indian 12-hour format:
    e.g., '02-10-2026, 09:24:55 PM' (or '... PM IST' if include_tz=True).
    Handles naive datetimes (assumed UTC), ISO strings, and timezone-aware datetimes cleanly.
    """
    dt = _parse_iso_if_str(dt)
    if dt is None:
        return None
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return dt.strftime("%d-%m-%Y")
    
    # If naive datetime, assume UTC
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    
    ist_dt = dt.astimezone(IST_TIMEZONE)
    tz_suffix = " IST" if include_tz else ""
    return ist_dt.strftime(f"%d-%m-%Y, %I:%M:%S %p{tz_suffix}")


def format_institution_12h(
    dt: Optional[Union[datetime, date, str]],
    tz_name: Optional[str] = None,
    include_tz: bool = False,
) -> Optional[str]:
    """Format a datetime using the institution's configured IANA timezone (fallback UTC)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    dt = _parse_iso_if_str(dt)
    if dt is None:
        return None
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return dt.strftime("%d-%m-%Y")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    raw_tz = str(tz_name or "UTC").strip() or "UTC"
    try:
        tz_obj = ZoneInfo(raw_tz)
        tz_label = raw_tz
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        tz_obj = timezone.utc
        tz_label = "UTC"

    local_dt = dt.astimezone(tz_obj)
    tz_suffix = f" {tz_label}" if include_tz else ""
    return local_dt.strftime(f"%d-%m-%Y, %I:%M:%S %p{tz_suffix}")


def format_indian_date(dt: Optional[Union[datetime, date, str]]) -> Optional[str]:
    """
    Format a date or datetime object into Indian date format:
    e.g., '02-10-2026'.
    """
    dt = _parse_iso_if_str(dt)
    if dt is None:
        return None
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_TIMEZONE).strftime("%d-%m-%Y")
    return dt.strftime("%d-%m-%Y")
