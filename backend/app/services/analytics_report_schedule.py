from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from collections.abc import Sequence
from typing import Any


def schedule_validation_error(frequency: str, day_of_week: int | None, day_of_month: int | None,
                              follow_current_version: bool, version_id: int | None,
                              recipient_ids: Sequence[int], consent_confirmed: bool) -> str | None:
    if not consent_confirmed:
        return "Explicit consent is required"
    if len(set(recipient_ids)) != len(recipient_ids):
        return "Recipient list contains duplicates"
    if follow_current_version == (version_id is not None):
        return "Choose either a fixed version or follow current version"
    if frequency == "weekly" and (day_of_week is None or day_of_month is not None or not 0 <= day_of_week <= 6):
        return "Weekly schedules require only day_of_week in range 0..6"
    if frequency == "monthly" and (day_of_month is None or not 1 <= day_of_month <= 28 or day_of_week is not None):
        return "Monthly schedules require day_of_month in range 1..28 only"
    return None


def delivery_skip_reason(*, schedule_active: bool, version_available: bool,
                         audit_status: str | None, recipients_eligible: bool) -> str | None:
    if not schedule_active:
        return "SCHEDULE_INACTIVE"
    if not version_available:
        return "NO_CURRENT_VERSION"
    if audit_status != "complete":
        return "COMPLETE_AUDIT_REQUIRED"
    if not recipients_eligible:
        return "RECIPIENTS_NO_LONGER_ELIGIBLE"
    return None


def recipient_ids_are_eligible(requested_ids: Sequence[int], active_tenant_ids: Sequence[int]) -> bool:
    return bool(requested_ids) and len(set(requested_ids)) == len(requested_ids) and set(requested_ids) == set(active_tenant_ids)


async def dispatch_report_targets(dispatcher: Any, targets: list[Any], provider_key: str | None):
    """Return None when provider is unavailable and never invoke the adapter."""
    if not provider_key:
        return None
    return await dispatcher.dispatch_all(targets)


def next_occurrence(now: datetime, frequency: str, day_of_week: int | None, day_of_month: int | None, local_time: time, timezone_name: str) -> datetime:
    """Return next UTC run; monthly dates are restricted to 1..28 to avoid clamping."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown IANA time zone") from exc
    local_now = now.astimezone(zone)
    now_utc = now.astimezone(timezone.utc)

    def resolve_wall_time(candidate_date: date) -> datetime:
        """Choose fold 0 and move nonexistent local times forward through the DST gap."""
        candidate = datetime.combine(candidate_date, local_time, zone).replace(fold=0)
        candidate_utc = candidate.astimezone(timezone.utc)
        roundtrip = candidate_utc.astimezone(zone)
        if roundtrip.replace(tzinfo=None) != candidate.replace(tzinfo=None):
            candidate = roundtrip
        return candidate

    if frequency == "weekly":
        if day_of_week is None or not 0 <= day_of_week <= 6:
            raise ValueError("weekly schedule requires weekday 0..6")
        delta = (day_of_week - local_now.weekday()) % 7
        candidate = resolve_wall_time(local_now.date() + timedelta(days=delta))
        if candidate.astimezone(timezone.utc) <= now_utc:
            candidate = resolve_wall_time(candidate.date() + timedelta(days=7))
    elif frequency == "monthly":
        if day_of_month is None or not 1 <= day_of_month <= 28:
            raise ValueError("monthly day must be 1..28")
        year, month = local_now.year, local_now.month
        candidate = resolve_wall_time(date(year, month, day_of_month))
        if candidate.astimezone(timezone.utc) <= now_utc:
            month = 1 if month == 12 else month + 1
            year += int(local_now.month == 12)
            candidate = resolve_wall_time(date(year, month, day_of_month))
    else:
        raise ValueError("frequency must be weekly or monthly")
    return candidate.astimezone(timezone.utc)


def period_key(due_at: datetime, frequency: str, timezone_name: str) -> str:
    local = due_at.astimezone(ZoneInfo(timezone_name))
    return local.strftime("%Y-W%W") if frequency == "weekly" else local.strftime("%Y-%m")
