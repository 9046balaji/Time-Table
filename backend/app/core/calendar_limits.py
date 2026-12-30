"""Shared bounds for persisted timetable calendar coordinates."""

# Dynamic calendars, readiness, solver inputs, and interactive calendar controls
# share this technical coordinate ceiling. Legacy solver adapters may retain a
# smaller explicitly named bound until callers opt into dynamic calendars.
MAX_CALENDAR_PERIODS = 16
