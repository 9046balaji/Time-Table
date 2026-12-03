import Link from 'next/link';
import { CalendarX2 } from 'lucide-react';
import type { ExcelImportCalendarConfiguration } from '@/lib/types';

interface ImportCalendarWarningNoticeProps {
  calendarConfiguration?: ExcelImportCalendarConfiguration | null;
}

export function ImportCalendarWarningNotice({
  calendarConfiguration,
}: ImportCalendarWarningNoticeProps) {
  if (!calendarConfiguration) return null;

  const isNotImported = calendarConfiguration.status === 'NOT_IMPORTED';
  const profiles = calendarConfiguration.profiles ?? [];
  const hasEvidence = calendarConfiguration.preview_only === true && profiles.length > 0;

  return (
    <section
      className="rounded-xl border border-amber-300 dark:border-amber-800/60 bg-amber-50 dark:bg-amber-950/30 p-4 flex items-start gap-3 text-amber-950 dark:text-amber-100"
      data-calendar-status={calendarConfiguration.status}
      role="status"
      aria-live="polite"
      aria-label="Calendar configuration import status"
    >
      <CalendarX2 className="w-5 h-5 shrink-0 mt-0.5 text-amber-700 dark:text-amber-300" aria-hidden="true" />
      <div className="space-y-1.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-bold text-sm">
            {hasEvidence
              ? 'Calendar Evidence — Preview Only'
              : isNotImported
              ? 'Break & Period Calendar Not Imported'
              : `Calendar Status: ${calendarConfiguration.status}`}
          </h2>
          <span className="rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold bg-amber-200/70 dark:bg-amber-900/60">
            {calendarConfiguration.status}
          </span>
        </div>
        <p className="leading-relaxed">
          {hasEvidence
            ? `These source windows are review evidence only. Nothing was saved. Academic year, term, and shift scope are ${calendarConfiguration.scope_status?.toLowerCase() ?? 'unresolved'}. Resolve the diagnostics and confirm the approved scope before configuring a calendar.`
            : <>Clash validation (<span className="font-semibold">VALID / NEEDS_FIX</span>) only checks timetable entries. Break and lunch headers from spreadsheets are not saved as year/shift calendar configuration.</>}
        </p>
        {hasEvidence && (
          <div className="space-y-3 pt-1">
            {profiles.map((profile) => {
              const rows = [
                ...profile.period_windows.map((window) => ({ ...window, kind: 'Teaching window', label: window.label || '' })),
                ...profile.break_windows.map((window) => ({ ...window, kind: 'Break', label: window.label })),
                ...(profile.other_windows || []).map((window) => ({ ...window, kind: window.interval_type, label: window.label })),
              ].sort((a, b) => a.coordinate - b.coordinate || a.kind.localeCompare(b.kind));
              return (
                <div key={profile.sections.join('|')} className="overflow-x-auto rounded-lg border border-amber-200 dark:border-amber-900/60">
                  <div className="p-2 border-b border-amber-200 dark:border-amber-900/60">
                    <p className="font-semibold">{profile.sections.length} section{profile.sections.length === 1 ? '' : 's'} · {profile.working_days.join(', ')}</p>
                    <p className="mt-0.5 text-[11px] opacity-80">{profile.sections.join(', ')}</p>
                  </div>
                  <table className="w-full min-w-[480px] text-left text-[11px]">
                    <thead>
                      <tr className="bg-amber-100/70 dark:bg-amber-900/30">
                        <th className="px-2 py-1.5 font-semibold">Type</th>
                        <th className="px-2 py-1.5 font-semibold">Grid</th>
                        <th className="px-2 py-1.5 font-semibold">Days</th>
                        <th className="px-2 py-1.5 font-semibold">Start</th>
                        <th className="px-2 py-1.5 font-semibold">End</th>
                        <th className="px-2 py-1.5 font-semibold">Minutes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row) => (
                        <tr key={`${row.kind}-${row.label}-${row.coordinate}-${row.start_time}-${row.days.join(',')}`} className="border-t border-amber-200/70 dark:border-amber-900/50">
                          <td className="px-2 py-1.5">{row.kind}{row.label ? ` · ${row.label}` : ''}</td>
                          <td className="px-2 py-1.5">{row.label || row.coordinate}</td>
                          <td className="px-2 py-1.5">{row.days.join(', ')}</td>
                          <td className="px-2 py-1.5 tabular-nums">{row.start_time}</td>
                          <td className="px-2 py-1.5 tabular-nums">{row.end_time}</td>
                          <td className="px-2 py-1.5 tabular-nums">{row.duration_minutes}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              );
            })}
          </div>
        )}
        {(calendarConfiguration.diagnostics ?? []).length > 0 && (
          <ul className="list-disc pl-4 space-y-0.5 text-red-800 dark:text-red-200" aria-label="Calendar review diagnostics">
            {calendarConfiguration.diagnostics?.map((diagnostic, index) => (
              <li key={`${diagnostic.code}-${diagnostic.coordinates?.join('-') ?? index}`}>
                {diagnostic.message}
              </li>
            ))}
          </ul>
        )}
        {calendarConfiguration.warnings.length > 0 && (
          <ul className="list-disc pl-4 space-y-0.5">
            {calendarConfiguration.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        )}
        <div className="pt-1">
          <Link
            href="/configure?tab=institution"
            className="inline-flex items-center font-semibold underline underline-offset-2 hover:opacity-80"
          >
            Configure Year &amp; Shift Calendars →
          </Link>
        </div>
      </div>
    </section>
  );
}
