export type ReportDelivery = {
  id: number;
  period_key: string;
  status: string;
  delivered_count: number;
  failed_count: number;
  failure_code: string | null;
  payload_sha256: string | null;
};

export type ReportSchedule = {
  id: number;
  follow_current_version: boolean;
  version_id: number | null;
  frequency: string;
  day_of_week: number | null;
  day_of_month: number | null;
  local_time: string;
  timezone: string;
  recipient_user_ids: number[];
  status: string;
  next_run_at: string | null;
  last_delivery_status: string | null;
  last_failure_code: string | null;
  deliveries: ReportDelivery[];
};

export type ScheduleListStatus = 'loading' | 'error' | 'loaded';

interface ScheduleListProps {
  status: ScheduleListStatus;
  schedules: ReportSchedule[];
  onStatusChange: (id: number, status: 'ACTIVE' | 'PAUSED' | 'DELETED') => void;
}

export function formatNextRun(nextRunAt: string | null, timezone: string): string {
  if (!nextRunAt) return 'Not scheduled';
  const date = new Date(nextRunAt);
  if (Number.isNaN(date.getTime())) return 'Unavailable';
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: timezone,
    }).format(date);
  } catch {
    return 'Unavailable';
  }
}

const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export function ScheduleList({ status, schedules, onStatusChange }: ScheduleListProps) {
  if (status === 'loading') {
    return <p role="status" className="rounded-xl border border-[var(--color-border)] p-5 text-[var(--color-text-muted)]">Loading scheduled reports…</p>;
  }
  if (status === 'error') {
    return <p role="alert" className="rounded-xl border border-[var(--color-border)] p-5 text-[var(--color-text-muted)]">Scheduled reports are unavailable. Refresh the page to try again.</p>;
  }
  if (schedules.length === 0) {
    return <p role="status" className="rounded-xl border border-[var(--color-border)] p-5 text-[var(--color-text-muted)]">No scheduled reports yet.</p>;
  }

  return <div className="grid gap-4">
    {schedules.map((schedule) => {
      const cadence = schedule.frequency === 'weekly'
        ? `Weekly · ${weekdays[schedule.day_of_week ?? 0]}`
        : `Monthly · day ${schedule.day_of_month}`;
      const providerOutcome = schedule.last_failure_code === 'PROVIDER_UNAVAILABLE'
        ? 'Provider unavailable; no email was sent'
        : schedule.last_delivery_status
          ? `Last delivery: ${schedule.last_delivery_status}`
          : 'No provider result yet';
      return <article key={schedule.id} className="grid gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold">{cadence} at {schedule.local_time} ({schedule.timezone})</h3>
            <p className="text-sm text-[var(--color-text-muted)]">{schedule.recipient_user_ids.length} recipients · {schedule.follow_current_version ? 'Current version' : `Version ${schedule.version_id}`} · {schedule.status}</p>
            <p className="mt-1 text-sm text-[var(--color-text-muted)]">Next run: <time dateTime={schedule.next_run_at ?? undefined}>{formatNextRun(schedule.next_run_at, schedule.timezone)} ({schedule.timezone})</time></p>
            <p className="text-sm text-[var(--color-text-muted)]">Provider outcome: {providerOutcome}{schedule.last_failure_code && schedule.last_failure_code !== 'PROVIDER_UNAVAILABLE' ? ` · ${schedule.last_failure_code}` : ''}</p>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={() => onStatusChange(schedule.id, schedule.status === 'ACTIVE' ? 'PAUSED' : 'ACTIVE')} className="min-h-11 rounded-md border border-[var(--color-border)] px-4">{schedule.status === 'ACTIVE' ? 'Pause' : 'Activate'}</button>
            <button type="button" onClick={() => { if (window.confirm('Delete this schedule? Past evidence records will be retained.')) onStatusChange(schedule.id, 'DELETED'); }} className="min-h-11 rounded-md border border-[var(--color-border)] px-4">Delete</button>
          </div>
        </div>
        <ul className="grid gap-2">{schedule.deliveries.map((delivery) => <li key={delivery.id} className="rounded-lg bg-[var(--color-outcome-surface)] p-3 text-sm"><span className="font-medium">{delivery.period_key} · {delivery.status}</span><span> · {delivery.delivered_count} delivered / {delivery.failed_count} failed</span>{delivery.failure_code && <span> · {delivery.failure_code === 'PROVIDER_UNAVAILABLE' ? 'Provider unavailable; no email was sent' : delivery.failure_code}</span>}{delivery.payload_sha256 && <p className="mt-1 break-all text-xs text-[var(--color-text-muted)]">Evidence payload SHA-256: {delivery.payload_sha256}</p>}</li>)}</ul>
      </article>;
    })}
  </div>;
}
