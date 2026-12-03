"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  getActiveInstitutionMeta,
  INSTITUTION_CHANGE_EVENT,
  institutionsApi,
  InstitutionCalendarAudit,
} from "@/lib/institutionsApi";

function daysLabel(days: string[] | null | undefined, unavailable = "Unavailable"): string {
  if (days == null) return unavailable;
  return days.length ? days.join(", ") : "None reported";
}

function periodGapLabel(gap: { day: string; missing_periods: number[]; extra_periods: number[] }): string {
  const details = [
    gap.missing_periods.length ? `missing periods ${gap.missing_periods.join(", ")}` : null,
    gap.extra_periods.length ? `extra periods ${gap.extra_periods.join(", ")}` : null,
  ].filter(Boolean).join("; ");
  return details ? `${gap.day}: ${details}` : `${gap.day}: no period difference reported`;
}

function count(label: string, value: number | undefined): string {
  if (value === undefined) return `${label} count unavailable`;
  return `${value} ${label}${value === 1 ? "" : "s"}`;
}

function CalendarStatus({ status }: { status: string }) {
  const normalized = status.toUpperCase();
  const isUnknown = normalized.includes("UNKNOWN") || normalized.includes("UNVERIFIED");
  const isProblem = ["EMPTY", "INVALID", "OVERLAP", "PARTIAL", "MISSING"].some((term) => normalized.includes(term));
  const tone = isUnknown
    ? "border-slate-300 bg-slate-50 text-slate-700"
    : isProblem
      ? "border-amber-300 bg-amber-50 text-amber-900"
      : "border-emerald-300 bg-emerald-50 text-emerald-900";
  return <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${tone}`}>{status}</span>;
}

export function CalendarAuditPanel() {
  const [institutionId, setInstitutionId] = useState<number | null>(null);
  const [audit, setAudit] = useState<InstitutionCalendarAudit | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const current = getActiveInstitutionMeta()?.id ?? null;
    setInstitutionId(current);
    const onInstitutionChange = (event: Event) => {
      const selected = (event as CustomEvent<{ id?: number } | null>).detail;
      setInstitutionId(selected?.id ?? getActiveInstitutionMeta()?.id ?? null);
      setAudit(null);
      setError(null);
    };
    window.addEventListener(INSTITUTION_CHANGE_EVENT, onInstitutionChange);
    return () => window.removeEventListener(INSTITUTION_CHANGE_EVENT, onInstitutionChange);
  }, []);

  useEffect(() => {
    if (!institutionId) {
      setAudit(null);
      setError(null);
      setLoading(false);
      return;
    }
    let current = true;
    setLoading(true);
    setAudit(null);
    setError(null);
    institutionsApi.getCalendarAudit(institutionId)
      .then((response) => { if (current) setAudit(response.data); })
      .catch((cause: unknown) => {
        if (!current) return;
        const message = cause instanceof Error ? cause.message : "Calendar audit could not be loaded.";
        setError(message);
      })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [institutionId, refreshKey]);

  return (
    <section aria-labelledby="calendar-audit-title" className="mb-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <header className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="calendar-audit-title" className="text-base font-semibold text-slate-900">Calendar configuration audit</h3>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">Read-only diagnostics for saved academic-year and shift calendars, section assignments, and timetable snapshots. This report does not change configuration or certify institutional policy.</p>
        </div>
        <button type="button" className="it-button" disabled={!institutionId || loading} onClick={() => setRefreshKey((value) => value + 1)}>
          <RefreshCw aria-hidden="true" className={loading ? "animate-spin" : ""} size={16} />
          {loading ? "Refreshing…" : "Refresh audit"}
        </button>
      </header>

      {!institutionId && <p role="status" className="text-sm text-slate-600">Select an active institution to inspect its calendar configuration.</p>}
      {loading && <p role="status" className="text-sm text-slate-600">Loading calendar audit…</p>}
      {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">Calendar audit unavailable: {error}</div>}
      {audit && !loading && (
        <div className="space-y-4">
          {audit.institution_id !== institutionId && <p role="alert" className="text-sm text-amber-800">The returned report belongs to a different institution. Refresh after confirming the active institution.</p>}
          <div>
            <h4 className="mb-2 text-sm font-semibold text-slate-800">Year and shift calendars ({audit.calendars.length})</h4>
            {audit.calendars.length === 0 ? <p className="text-sm text-slate-600">No saved year and shift calendars were returned for this institution.</p> : (
              <ul className="space-y-2">
                {audit.calendars.map((calendar, index) => (
                  <li key={`${calendar.academic_year_id ?? "default"}-${calendar.shift_id}-${index}`} className="rounded-md border border-slate-200 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <strong className="text-sm text-slate-900">{calendar.academic_year_id == null ? "Institution default" : `Academic period ${calendar.academic_year_id}`} · {calendar.shift_id}</strong>
                      <CalendarStatus status={calendar.status || "STATUS_UNAVAILABLE"} />
                      {calendar.coverage_status && <span className="text-xs text-slate-600">Coverage: {calendar.coverage_status}</span>}
                      {calendar.period_coverage_status && <span className="text-xs text-slate-600">Period coverage: {calendar.period_coverage_status}</span>}
                    </div>
                    <p className="mt-2 text-xs text-slate-700">Expected days: {daysLabel(calendar.expected_days, "Not established for this scope")} · Covered: {daysLabel(calendar.covered_days)} · Missing: {daysLabel(calendar.missing_days)}</p>
                    {calendar.expected_days_source && <p className="mt-1 text-xs text-slate-600">Expectation source: {calendar.expected_days_source}{calendar.expectation_manifest_status ? ` · Manifest: ${calendar.expectation_manifest_status}` : ""}</p>}
                    {calendar.expected_periods_by_day && <p className="mt-1 text-xs text-slate-700">Required periods: {Object.entries(calendar.expected_periods_by_day).map(([day, periods]) => `${day} ${periods.join(", ")}`).join(" · ") || "None reported"}</p>}
                    {calendar.period_gaps?.length ? <ul className="mt-1 list-inside list-disc text-xs text-amber-800"><li>Period gaps: {calendar.period_gaps.map(periodGapLabel).join(" · ")}</li></ul> : null}
                    <p className="mt-1 text-xs text-slate-600">{count("teaching period", calendar.teaching_periods_count)} · {count("blocked interval", calendar.blocked_intervals_count)} · {count("invalid row", calendar.invalid_row_count ?? calendar.invalid_rows?.length)} · {count("clock overlap", calendar.overlap_count ?? calendar.overlapping_clocks?.length)}</p>
                    {calendar.intervals?.length ? <details className="mt-2 text-xs text-slate-700">
                      <summary className="cursor-pointer font-medium">View saved periods and breaks ({calendar.intervals.length}{calendar.intervals_truncated ? "+" : ""})</summary>
                      <ul className="mt-1 grid gap-1 sm:grid-cols-2 lg:grid-cols-3">{calendar.intervals.map((interval, intervalIndex) => <li key={`${interval.day}-${interval.period}-${intervalIndex}`}>
                        {interval.day} · {interval.slot_label || (interval.is_blocked ? "Break" : `P${interval.period}`)} · {interval.start_time}–{interval.end_time} ({interval.duration_minutes} min){interval.is_blocked ? " · blocked" : ""}
                      </li>)}</ul>
                      {calendar.intervals_truncated && <p className="mt-1 text-amber-800">The interval listing is capped at 240 rows for this calendar.</p>}
                    </details> : null}
                    {calendar.overlapping_clocks?.length ? <ul className="mt-2 list-inside list-disc text-xs text-amber-800">{calendar.overlapping_clocks.map((overlap, overlapIndex) => <li key={`${overlap.day}-${overlapIndex}`}>{overlap.day}: {overlap.first} overlaps {overlap.second}</li>)}</ul> : null}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {audit.section_shift_audit && <section aria-labelledby="calendar-audit-sections">
            <h4 id="calendar-audit-sections" className="mb-1 text-sm font-semibold text-slate-800">Section shift bindings</h4>
            <p className="text-sm text-slate-700">{audit.section_shift_audit.active_sections_count} active sections · {audit.section_shift_audit.explicitly_profiled_count} explicitly profiled · {audit.section_shift_audit.defaulting_to_regular_count} defaulting to regular</p>
            {audit.section_shift_audit.unprofiled_sections.length > 0 && <p className="mt-1 text-xs text-amber-800">{audit.section_shift_audit.defaulting_to_regular_count} sections use the default shift profile.</p>}
            {(audit.section_shift_audit.calendar_bindings?.length || audit.section_shift_audit.unprofiled_sections.length > 0) ? <details className="mt-2 text-xs text-slate-700">
              <summary className="cursor-pointer font-medium">Review section details ({audit.section_shift_audit.calendar_bindings?.length ?? 0} bindings{audit.section_shift_audit.unprofiled_sections.length ? ` · ${audit.section_shift_audit.defaulting_to_regular_count} without explicit profile` : ""})</summary>
              {audit.section_shift_audit.unprofiled_sections.length > 0 && <p className="mt-2 text-amber-800">Sections without an explicit shift profile{audit.section_shift_audit.defaulting_to_regular_count > audit.section_shift_audit.unprofiled_sections.length ? ` (first ${audit.section_shift_audit.unprofiled_sections.length} shown)` : ""}: {audit.section_shift_audit.unprofiled_sections.map((item) => item.section_name).join(", ")}</p>}
              {audit.section_shift_audit.calendar_bindings?.length ? <ul className="mt-2 space-y-1">{audit.section_shift_audit.calendar_bindings.map((item) => <li key={`${item.section_id}-${item.academic_year_id}`}><strong>{item.section_name}</strong> · profile {item.profile_status ?? "unknown"} · shift {item.shift_status ?? "unknown"} · calendar {item.calendar_status ?? "unknown"} ({item.calendar_scope ?? "scope unknown"}; availability {item.calendar_availability ?? "unknown"})</li>)}</ul> : null}
              {audit.section_shift_audit.calendar_bindings_truncated && <p className="mt-1 text-amber-800">The binding list is capped at 200 rows.</p>}
            </details> : null}
          </section>}

          {audit.historical_snapshot_audit && <section aria-labelledby="calendar-audit-snapshots">
            <h4 id="calendar-audit-snapshots" className="mb-1 text-sm font-semibold text-slate-800">Historical period snapshots</h4>
            <p className="text-sm text-slate-700">{audit.historical_snapshot_audit.total_versions} versions examined.</p>
            {(audit.historical_snapshot_audit.current_versions || audit.historical_snapshot_audit.archived_versions) && <div className="mt-1 grid gap-1 text-xs text-slate-700 sm:grid-cols-2"><p>Current: {Object.entries(audit.historical_snapshot_audit.current_versions ?? {}).map(([key, value]) => `${key}: ${value}`).join(" · ") || "No counts returned"}</p><p>Archived: {Object.entries(audit.historical_snapshot_audit.archived_versions ?? {}).map(([key, value]) => `${key}: ${value}`).join(" · ") || "No counts returned"}</p></div>}
            {audit.historical_snapshot_audit.versions_missing_period_snapshot?.length ? <details className="mt-2 text-xs text-amber-800">
              <summary className="cursor-pointer font-medium">Review missing snapshot versions ({audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? audit.historical_snapshot_audit.versions_missing_period_snapshot.length})</summary>
              <p className="mt-1">Missing snapshot{(audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? audit.historical_snapshot_audit.versions_missing_period_snapshot.length) === 1 ? "" : "s"}: {audit.historical_snapshot_audit.versions_missing_period_snapshot.map((item) => item.version_label).join(", ")}</p>
              {(audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? 0) > audit.historical_snapshot_audit.versions_missing_period_snapshot.length && <p className="mt-1">The list is capped at {audit.historical_snapshot_audit.versions_missing_period_snapshot.length} versions.</p>}
            </details> : null}
          </section>}
          <p className="text-xs text-slate-500">“Unknown” or “unverified” means available evidence could not confirm coverage; it is neither a pass nor a confirmed failure.</p>
        </div>
      )}
    </section>
  );
}
