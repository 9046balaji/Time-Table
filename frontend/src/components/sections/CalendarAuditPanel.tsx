"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, HelpCircle, RefreshCw, Search, X } from "lucide-react";
import {
  getActiveInstitutionMeta,
  INSTITUTION_CHANGE_EVENT,
  institutionsApi,
  InstitutionCalendarAudit,
} from "@/lib/institutionsApi";
import type { AcademicYearMaster } from "@/lib/types";

const HUMAN_STATUS_MAP: Record<string, string> = {
  VERIFIED_EXPECTED_COVERAGE: "Verified coverage",
  COVERED_EXPECTED_DAYS: "All expected days covered",
  COVERED_EXPECTED_PERIODS: "All expected periods covered",
  VERIFIED_DIGEST_AND_BINDING: "Verified snapshot",
  MISSING: "Missing snapshot",
  INVALID_DIGEST_OR_SCHEMA: "Invalid digest/schema",
  INVALID_BINDING: "Invalid binding",
  STATUS_UNAVAILABLE: "Status unavailable",
};

function humanizeToken(raw: string | null | undefined): string {
  if (!raw) return "Unknown";
  const upper = raw.toUpperCase();
  if (HUMAN_STATUS_MAP[upper]) return HUMAN_STATUS_MAP[upper];
  return raw
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (c) => c.toUpperCase());
}

function daysLabel(days: string[] | null | undefined, unavailable = "Unavailable"): string {
  if (days == null) return unavailable;
  return days.length ? days.join(", ") : "None reported";
}

function periodGapLabel(gap: { day: string; missing_periods: number[]; extra_periods: number[] }): string {
  const details = [
    gap.missing_periods.length ? `missing ${gap.missing_periods.map((p) => `P${p}`).join(", ")}` : null,
    gap.extra_periods.length ? `extra ${gap.extra_periods.map((p) => `P${p}`).join(", ")}` : null,
  ].filter(Boolean).join("; ");
  return details ? `${gap.day}: ${details}` : `${gap.day}: aligned`;
}

function countLabel(label: string, value: number | undefined): string {
  if (value === undefined) return `${label}: unavailable`;
  return `${value} ${label}${value === 1 ? "" : "s"}`;
}

function CalendarStatus({ status }: { status: string }) {
  const normalized = status.toUpperCase();
  const isUnknown = normalized.includes("UNKNOWN") || normalized.includes("UNVERIFIED") || normalized.includes("UNAVAILABLE");
  const isProblem = ["EMPTY", "INVALID", "OVERLAP", "PARTIAL", "MISSING"].some((term) => normalized.includes(term));
  const tone = isUnknown
    ? "border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-muted)]"
    : isProblem
      ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-700/60 dark:bg-amber-950/40 dark:text-amber-200"
      : "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-700/60 dark:bg-emerald-950/40 dark:text-emerald-200";
  const Icon = isUnknown ? HelpCircle : isProblem ? AlertTriangle : CheckCircle2;
  return (
    <span
      title={status}
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${tone}`}
    >
      <Icon size={12} aria-hidden="true" />
      <span>{humanizeToken(status)}</span>
    </span>
  );
}

export function CalendarAuditPanel({ academicYears = [] }: { academicYears?: AcademicYearMaster[] }) {
  const [institutionId, setInstitutionId] = useState<number | null>(null);
  const [audit, setAudit] = useState<InstitutionCalendarAudit | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [bindingSearch, setBindingSearch] = useState("");
  const [bindingFilter, setBindingFilter] = useState<"ALL" | "UNPROFILED" | "ISSUES">("ALL");
  const [snapshotSearch, setSnapshotSearch] = useState("");

  const yearLabelById = useMemo(() => {
    const map = new Map<number, string>();
    for (const year of academicYears) {
      map.set(year.id, year.label || `Year ${year.year} · Sem ${year.semester}`);
    }
    return map;
  }, [academicYears]);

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

  const filteredBindings = useMemo(() => {
    const bindings = audit?.section_shift_audit?.calendar_bindings ?? [];
    const q = bindingSearch.trim().toLowerCase();
    return bindings.filter((item) => {
      if (bindingFilter === "UNPROFILED" && (item.profile_status || "").toLowerCase().includes("explicit")) return false;
      if (bindingFilter === "ISSUES") {
        const calStatus = (item.calendar_status || "").toUpperCase();
        const isIssue = ["EMPTY", "INVALID", "MISSING", "PARTIAL", "OVERLAP", "UNAVAILABLE"].some((t) => calStatus.includes(t));
        if (!isIssue) return false;
      }
      if (!q) return true;
      return `${item.section_name} ${item.shift_status ?? ""} ${item.calendar_status ?? ""} ${item.profile_status ?? ""}`.toLowerCase().includes(q);
    });
  }, [audit, bindingFilter, bindingSearch]);

  const filteredMissingSnapshots = useMemo(() => {
    const list = audit?.historical_snapshot_audit?.versions_missing_period_snapshot ?? [];
    const q = snapshotSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter((item) => `${item.version_label} ${item.source ?? ""}`.toLowerCase().includes(q));
  }, [audit, snapshotSearch]);

  const totalTeaching = audit?.calendars.reduce((sum, c) => sum + (c.teaching_periods_count ?? 0), 0) ?? 0;
  const totalBlocked = audit?.calendars.reduce((sum, c) => sum + (c.blocked_intervals_count ?? 0), 0) ?? 0;
  const totalProblems = audit?.calendars.reduce((sum, c) => sum + (c.invalid_row_count ?? c.invalid_rows?.length ?? 0) + (c.overlap_count ?? c.overlapping_clocks?.length ?? 0), 0) ?? 0;

  return (
    <section aria-labelledby="calendar-audit-title" className="it-panel">
      <header className="it-panel-top it-header mb-0">
        <div>
          <h3 id="calendar-audit-title" className="it-heading">Calendar configuration audit</h3>
          <p className="it-description">
            Read-only diagnostics for saved academic-year and shift calendars, section assignments, and timetable snapshots. This report does not modify configuration.
          </p>
        </div>
        <button type="button" className="it-button shrink-0" disabled={!institutionId || loading} onClick={() => setRefreshKey((value) => value + 1)}>
          <RefreshCw aria-hidden="true" className={loading ? "animate-spin motion-reduce:animate-none" : ""} size={15} />
          {loading ? "Refreshing…" : "Refresh audit"}
        </button>
      </header>

      <div className="space-y-4 p-4 sm:p-5">
        {!institutionId && <p role="status" className="it-empty">Select an active institution to inspect its calendar configuration.</p>}
        {loading && <p role="status" className="it-empty">Loading calendar audit…</p>}
        {error && (
          <div role="alert" className="it-notice it-notice-error">
            <AlertTriangle aria-hidden="true" />
            <span>Calendar audit unavailable: {error}</span>
          </div>
        )}

        {audit && !loading && (
          <>
            {audit.institution_id !== institutionId && (
              <div role="alert" className="it-notice it-notice-warning">
                The returned report belongs to a different institution. Refresh after confirming the active institution.
              </div>
            )}

            {/* Compact KPI strip */}
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <p className="text-xs font-medium text-[var(--color-text-muted)]">Calendars</p>
                <p className="mt-1 text-xl font-semibold tabular-nums text-[var(--color-text-primary)]">{audit.calendars.length}</p>
                <p className="mt-0.5 text-xs text-[var(--color-text-muted)]">
                  {totalProblems === 0 ? "0 row/clock errors" : `${totalProblems} issues found`}
                </p>
              </div>
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <p className="text-xs font-medium text-[var(--color-text-muted)]">Saved intervals</p>
                <p className="mt-1 text-xl font-semibold tabular-nums text-[var(--color-text-primary)]">{totalTeaching}</p>
                <p className="mt-0.5 text-xs text-[var(--color-text-muted)] tabular-nums">{totalBlocked} blocked breaks</p>
              </div>
              {audit.section_shift_audit && (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                  <p className="text-xs font-medium text-[var(--color-text-muted)]">Section bindings</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-[var(--color-text-primary)]">{audit.section_shift_audit.active_sections_count}</p>
                  <p className="mt-0.5 text-xs text-[var(--color-text-muted)] tabular-nums">
                    {audit.section_shift_audit.explicitly_profiled_count} explicit · {audit.section_shift_audit.defaulting_to_regular_count} default
                  </p>
                </div>
              )}
              {audit.historical_snapshot_audit && (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                  <p className="text-xs font-medium text-[var(--color-text-muted)]">Snapshots checked</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-[var(--color-text-primary)]">{audit.historical_snapshot_audit.total_versions}</p>
                  <p className="mt-0.5 text-xs text-[var(--color-text-muted)] tabular-nums">
                    {audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? audit.historical_snapshot_audit.versions_missing_period_snapshot?.length ?? 0} missing
                  </p>
                </div>
              )}
            </div>

            {/* Year and shift calendars */}
            <div className="space-y-2.5">
              <h4 className="text-sm font-semibold text-[var(--color-text-primary)]">Year and shift calendars ({audit.calendars.length})</h4>
              {audit.calendars.length === 0 ? (
                <p className="it-note">No saved year and shift calendars were returned for this institution.</p>
              ) : (
                <ul className="space-y-3">
                  {audit.calendars.map((calendar, index) => {
                    const periodLabel = calendar.academic_year_id == null
                      ? "Institution default"
                      : yearLabelById.get(calendar.academic_year_id) || `Academic period #${calendar.academic_year_id}`;
                    const expectedEntries = Object.entries(calendar.expected_periods_by_day ?? {});
                    return (
                      <li
                        key={`${calendar.academic_year_id ?? "default"}-${calendar.shift_id}-${index}`}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 space-y-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <strong className="text-sm font-semibold text-[var(--color-text-primary)]">{periodLabel} · {calendar.shift_id}</strong>
                            <CalendarStatus status={calendar.status || "STATUS_UNAVAILABLE"} />
                          </div>
                          <span className="text-xs tabular-nums text-[var(--color-text-muted)]">
                            {countLabel("teaching period", calendar.teaching_periods_count)} · {countLabel("break", calendar.blocked_intervals_count)}
                          </span>
                        </div>

                        <div className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
                          <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface)] px-3 py-2">
                            <span className="block text-[var(--color-text-muted)]">Day coverage</span>
                            <span className="mt-0.5 block font-medium text-[var(--color-text-primary)]">
                              {humanizeToken(calendar.coverage_status)}
                            </span>
                            <span className="mt-0.5 block text-[var(--color-text-muted)]">
                              {calendar.expected_days == null
                                ? "Expected days: Not established for this scope"
                                : `Covered: ${daysLabel(calendar.covered_days)}`}
                              {calendar.missing_days?.length ? ` · Missing: ${calendar.missing_days.join(", ")}` : ""}
                            </span>
                          </div>
                          <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface)] px-3 py-2">
                            <span className="block text-[var(--color-text-muted)]">Period coverage</span>
                            <span className="mt-0.5 block font-medium text-[var(--color-text-primary)]">
                              {humanizeToken(calendar.period_coverage_status)}
                            </span>
                            <span className="mt-0.5 block text-[var(--color-text-muted)] tabular-nums">
                              {countLabel("invalid row", calendar.invalid_row_count ?? calendar.invalid_rows?.length)} · {countLabel("overlap", calendar.overlap_count ?? calendar.overlapping_clocks?.length)}
                            </span>
                          </div>
                          <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface)] px-3 py-2">
                            <span className="block text-[var(--color-text-muted)]">Expectation source</span>
                            <span className="mt-0.5 block font-medium text-[var(--color-text-primary)]">
                              {humanizeToken(calendar.expected_days_source)}
                            </span>
                            {calendar.expectation_manifest_status && (
                              <span className="mt-0.5 block text-[var(--color-text-muted)]">
                                Manifest: {humanizeToken(calendar.expectation_manifest_status)}
                              </span>
                            )}
                          </div>
                        </div>

                        {expectedEntries.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {expectedEntries.map(([day, periods]) => (
                              <span
                                key={day}
                                className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-0.5 text-[11px] font-medium tabular-nums text-[var(--color-text-primary)]"
                              >
                                <span className="text-[var(--color-text-muted)]">{day}</span>
                                <span>{periods.length > 2 ? `P${periods[0]}–P${periods[periods.length - 1]}` : periods.map((p) => `P${p}`).join(", ")}</span>
                              </span>
                            ))}
                          </div>
                        )}

                        {calendar.period_gaps?.length ? (
                          <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-700/60 dark:bg-amber-950/35 dark:text-amber-200">
                            <strong>Period gaps:</strong> {calendar.period_gaps.map(periodGapLabel).join(" · ")}
                          </div>
                        ) : null}

                        {calendar.overlapping_clocks?.length ? (
                          <ul className="list-inside list-disc rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-700/60 dark:bg-amber-950/35 dark:text-amber-200">
                            {calendar.overlapping_clocks.map((overlap, overlapIndex) => (
                              <li key={`${overlap.day}-${overlapIndex}`}>{overlap.day}: {overlap.first} overlaps {overlap.second}</li>
                            ))}
                          </ul>
                        ) : null}

                        {calendar.intervals?.length ? (
                          <details className="text-xs text-[var(--color-text-muted)]">
                            <summary className="cursor-pointer font-semibold text-[var(--color-primary)] dark:text-indigo-300 hover:underline">
                              View saved periods and breaks ({calendar.intervals.length}{calendar.intervals_truncated ? "+" : ""})
                            </summary>
                            <div className="mt-2 grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
                              {calendar.intervals.map((interval, intervalIndex) => (
                                <div
                                  key={`${interval.day}-${interval.period}-${intervalIndex}`}
                                  className={`rounded-md border px-2.5 py-1.5 tabular-nums ${
                                    interval.is_blocked
                                      ? "border-amber-300/70 bg-amber-50/70 text-amber-900 dark:border-amber-700/50 dark:bg-amber-950/30 dark:text-amber-200"
                                      : "border-[var(--color-border-subtle)] bg-[var(--color-surface)] text-[var(--color-text-primary)]"
                                  }`}
                                >
                                  <span className="font-semibold">{interval.day} · {interval.slot_label || (interval.is_blocked ? "Break" : `P${interval.period}`)}</span>{" "}
                                  <span className="opacity-80">{interval.start_time.slice(0, 5)}–{interval.end_time.slice(0, 5)} ({interval.duration_minutes} min){interval.is_blocked ? " · blocked" : ""}</span>
                                </div>
                              ))}
                            </div>
                            {calendar.intervals_truncated && (
                              <p className="mt-1.5 text-amber-700 dark:text-amber-300">Showing the first 240 intervals for this calendar.</p>
                            )}
                          </details>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Section shift bindings */}
            {audit.section_shift_audit && (
              <section aria-labelledby="calendar-audit-sections" className="rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 id="calendar-audit-sections" className="text-sm font-semibold text-[var(--color-text-primary)]">Section shift bindings</h4>
                  <span className="text-xs tabular-nums text-[var(--color-text-muted)]">
                    {audit.section_shift_audit.active_sections_count} active · {audit.section_shift_audit.explicitly_profiled_count} explicit · {audit.section_shift_audit.defaulting_to_regular_count} default
                  </span>
                </div>
                {audit.section_shift_audit.unprofiled_sections.length > 0 && (
                  <p className="text-xs text-amber-800 dark:text-amber-300">
                    {audit.section_shift_audit.defaulting_to_regular_count} active section{audit.section_shift_audit.defaulting_to_regular_count === 1 ? "" : "s"} currently use the default shift profile.
                  </p>
                )}
                {(audit.section_shift_audit.calendar_bindings?.length || audit.section_shift_audit.unprofiled_sections.length > 0) ? (
                  <details className="text-xs">
                    <summary className="cursor-pointer font-semibold text-[var(--color-primary)] dark:text-indigo-300 hover:underline">
                      Review section details ({audit.section_shift_audit.calendar_bindings?.length ?? 0} bindings)
                    </summary>
                    <div className="mt-3 space-y-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="relative flex-1 min-w-[200px] max-w-xs">
                          <Search size={13} aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]" />
                          <input
                            type="search"
                            aria-label="Search section bindings"
                            placeholder="Filter section name or status…"
                            value={bindingSearch}
                            onChange={(e) => setBindingSearch(e.target.value)}
                            className="!h-9 !min-h-0 !py-0 !pl-8 !pr-7 text-xs"
                          />
                          {bindingSearch && (
                            <button
                              type="button"
                              aria-label="Clear section binding search"
                              onClick={() => setBindingSearch("")}
                              className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]"
                            >
                              <X size={13} />
                            </button>
                          )}
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {(["ALL", "UNPROFILED", "ISSUES"] as const).map((mode) => (
                            <button
                              key={mode}
                              type="button"
                              aria-pressed={bindingFilter === mode}
                              onClick={() => setBindingFilter(mode)}
                              className={`it-button !min-h-8 !px-2.5 !py-0 text-xs ${bindingFilter === mode ? "it-button-primary" : ""}`}
                            >
                              {mode === "ALL" ? "All" : mode === "UNPROFILED" ? "Default only" : "With issues"}
                            </button>
                          ))}
                        </div>
                      </div>
                      {filteredBindings.length === 0 ? (
                        <p className="text-[var(--color-text-muted)]">No section bindings match the current filter.</p>
                      ) : (
                        <div className="max-h-72 overflow-y-auto rounded-lg border border-[var(--color-border)]">
                          <table className="w-full text-left text-xs">
                            <thead className="sticky top-0 bg-[var(--color-surface)] text-[var(--color-text-muted)]">
                              <tr className="border-b border-[var(--color-border)]">
                                <th scope="col" className="px-3 py-2 font-semibold">Section</th>
                                <th scope="col" className="px-3 py-2 font-semibold">Profile</th>
                                <th scope="col" className="px-3 py-2 font-semibold">Shift</th>
                                <th scope="col" className="px-3 py-2 font-semibold">Calendar</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[var(--color-border-subtle)]">
                              {filteredBindings.map((item) => (
                                <tr key={`${item.section_id}-${item.academic_year_id}`}>
                                  <td className="px-3 py-2 font-medium text-[var(--color-text-primary)]">{item.section_name}</td>
                                  <td className="px-3 py-2 text-[var(--color-text-muted)]">{humanizeToken(item.profile_status)}</td>
                                  <td className="px-3 py-2 text-[var(--color-text-muted)]">{humanizeToken(item.shift_status)}</td>
                                  <td className="px-3 py-2 text-[var(--color-text-muted)]">
                                    {humanizeToken(item.calendar_status)}
                                    {item.calendar_scope ? ` · ${humanizeToken(item.calendar_scope)}` : ""}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                      {audit.section_shift_audit.calendar_bindings_truncated && (
                        <p className="text-amber-700 dark:text-amber-300">Showing the first 200 bindings.</p>
                      )}
                    </div>
                  </details>
                ) : null}
              </section>
            )}

            {/* Historical period snapshots */}
            {audit.historical_snapshot_audit && (
              <section aria-labelledby="calendar-audit-snapshots" className="rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 id="calendar-audit-snapshots" className="text-sm font-semibold text-[var(--color-text-primary)]">Historical period snapshots</h4>
                  <span className="text-xs tabular-nums text-[var(--color-text-muted)]">
                    {audit.historical_snapshot_audit.total_versions} versions examined
                  </span>
                </div>

                {(audit.historical_snapshot_audit.current_versions || audit.historical_snapshot_audit.archived_versions) && (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {[
                      { title: "Current versions", counts: audit.historical_snapshot_audit.current_versions ?? {} },
                      { title: "Archived versions", counts: audit.historical_snapshot_audit.archived_versions ?? {} },
                    ].map(({ title, counts }) => (
                      <div key={title} className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface)] p-3">
                        <p className="text-xs font-semibold text-[var(--color-text-primary)] mb-2">{title}</p>
                        {Object.keys(counts).length === 0 ? (
                          <p className="text-xs text-[var(--color-text-muted)]">No counts returned</p>
                        ) : (
                          <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
                            {Object.entries(counts).map(([key, value]) => (
                              <div key={key} className="flex items-center justify-between gap-2">
                                <dt className="text-[var(--color-text-muted)] truncate" title={key}>{humanizeToken(key)}</dt>
                                <dd className={`font-semibold tabular-nums ${
                                  key.includes("MISSING") && value > 0
                                    ? "text-amber-700 dark:text-amber-300"
                                    : key.includes("INVALID") && value > 0
                                      ? "text-red-700 dark:text-red-300"
                                      : "text-[var(--color-text-primary)]"
                                }`}>
                                  {value}
                                </dd>
                              </div>
                            ))}
                          </dl>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {audit.historical_snapshot_audit.versions_missing_period_snapshot?.length ? (
                  <details className="text-xs">
                    <summary className="cursor-pointer font-semibold text-amber-700 dark:text-amber-300 hover:underline">
                      Review missing snapshot versions ({audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? audit.historical_snapshot_audit.versions_missing_period_snapshot.length})
                    </summary>
                    <div className="mt-2.5 space-y-2">
                      {audit.historical_snapshot_audit.versions_missing_period_snapshot.length > 6 && (
                        <input
                          type="search"
                          aria-label="Filter missing snapshot versions"
                          placeholder="Filter version label…"
                          value={snapshotSearch}
                          onChange={(e) => setSnapshotSearch(e.target.value)}
                          className="!h-9 !min-h-0 !py-0 !max-w-xs text-xs"
                        />
                      )}
                      <div className="flex flex-wrap gap-1.5">
                        {filteredMissingSnapshots.map((item) => (
                          <span key={item.version_id} className="it-badge tabular-nums">
                            {item.version_label}
                          </span>
                        ))}
                      </div>
                      {(audit.historical_snapshot_audit.versions_missing_period_snapshot_count ?? 0) > audit.historical_snapshot_audit.versions_missing_period_snapshot.length && (
                        <p className="text-amber-700 dark:text-amber-300">
                          Showing the first {audit.historical_snapshot_audit.versions_missing_period_snapshot.length} versions.
                        </p>
                      )}
                    </div>
                  </details>
                ) : null}
              </section>
            )}

            <p className="text-xs text-[var(--color-text-muted)]">
              &ldquo;Unknown&rdquo; or &ldquo;unverified&rdquo; means available evidence could not confirm coverage; it is neither a pass nor a confirmed failure.
            </p>
          </>
        )}
      </div>
    </section>
  );
}
