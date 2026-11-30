'use client';

import { FormEvent, useEffect, useState } from 'react';
import { authenticatedFetch } from '@/lib/auth';
import { getRecurrenceDays } from './recurrence';

const api = process.env.NEXT_PUBLIC_API_URL ?? '';
type Recipient = { id: number; email: string; role: string };
type Delivery = { id: number; period_key: string; status: string; delivered_count: number; failed_count: number; failure_code: string | null; payload_sha256: string | null };
type Schedule = { id: number; follow_current_version: boolean; version_id: number | null; frequency: string; day_of_week: number | null; day_of_month: number | null; local_time: string; timezone: string; recipient_user_ids: number[]; status: string; deliveries: Delivery[] };

export default function ScheduledAnalyticsReportsPage() {
  const [recipients, setRecipients] = useState<Recipient[]>([]);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [frequency, setFrequency] = useState<'weekly' | 'monthly'>('weekly');
  const [versionScope, setVersionScope] = useState<'current' | 'fixed'>('current');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const timezone = typeof Intl !== 'undefined' ? Intl.DateTimeFormat().resolvedOptions().timeZone : 'Asia/Kolkata';

  async function load() {
    const [peopleRes, schedulesRes] = await Promise.all([authenticatedFetch(`${api}/api/v1/analytics/reports/recipients`), authenticatedFetch(`${api}/api/v1/analytics/reports/schedules`)]);
    if (!peopleRes.ok || !schedulesRes.ok) throw new Error('Could not load recipients and scheduled reports. Check your access and try again.');
    setRecipients(await peopleRes.json() as Recipient[]); setSchedules(await schedulesRes.json() as Schedule[]);
  }
  useEffect(() => { void load().catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load scheduled reports.')); }, []);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    const form = event.currentTarget; const data = new FormData(form); const day = Number(data.get('day'));
    const fixedVersion = Number(data.get('version_id'));
    if (versionScope === 'fixed' && (!Number.isInteger(fixedVersion) || fixedVersion < 1)) { setError('Enter a valid timetable version ID.'); setBusy(false); return; }
    const payload = { follow_current_version: data.get('version_scope') === 'current', version_id: data.get('version_scope') === 'fixed' ? Number(data.get('version_id')) : null,
      frequency, day_of_week: frequency === 'weekly' ? day : null, day_of_month: frequency === 'monthly' ? day : null,
      local_time: String(data.get('local_time')), timezone, recipient_user_ids: selected, consent_confirmed: data.get('consent') === 'on' };
    try {
      const response = await authenticatedFetch(`${api}/api/v1/analytics/reports/schedules`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      if (!response.ok) throw new Error((await response.json()).detail ?? 'Schedule could not be saved.');
      const created = await response.json() as Schedule;
      const activated = await authenticatedFetch(`${api}/api/v1/analytics/reports/schedules/${created.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status: 'ACTIVE' }) });
      if (!activated.ok) { await load(); throw new Error('Schedule saved paused. Activation failed; retry using the schedule controls.'); }
      form.reset(); setVersionScope('current'); setSelected([]); setNotice('Schedule active. Emails are sent only after a complete analytics audit.'); await load();
    } catch (e: unknown) { setError(e instanceof Error ? e.message : 'Schedule could not be saved.'); }
    finally { setBusy(false); }
  }
  async function setStatus(id: number, status: 'ACTIVE' | 'PAUSED' | 'DELETED') {
    const response = await authenticatedFetch(`${api}/api/v1/analytics/reports/schedules/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) });
    if (!response.ok) { setError('Schedule status could not be updated.'); return; }
    setNotice(`Schedule ${status.toLowerCase()}.`); await load();
  }

  return <main className="mx-auto grid w-full max-w-6xl gap-6 p-4 text-[var(--color-text-primary)] sm:p-8">
    <header className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6 shadow-sm"><p className="text-sm font-semibold uppercase tracking-wide text-[var(--color-text-muted)]">Institutional Analytics Observatory</p><h1 className="mt-2 text-3xl font-bold">Scheduled evidence reports</h1><p className="mt-2 text-sm text-[var(--color-text-muted)]">Opt in to aggregate weekly or monthly audit email. Recipients must be active users in your institution. Email delivery requires the institution email provider to be configured; otherwise history will show Provider unavailable and no email will be sent.</p></header>
    {notice && <p role="status" className="rounded-lg border border-[var(--color-border)] p-3">{notice}</p>}{error && <p role="alert" className="rounded-lg border border-[var(--color-border)] p-3">{error}</p>}
    <form onSubmit={create} className="grid gap-5 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 shadow-sm sm:p-7">
      <h2 className="text-xl font-semibold">Create a schedule</h2>
      <fieldset className="grid gap-2"><legend className="mb-2 font-medium">Timetable scope</legend><label className="flex min-h-11 items-center gap-3"><input type="radio" name="version_scope" value="current" checked={versionScope === 'current'} onChange={() => setVersionScope('current')} /> Follow current version</label><div className="flex min-h-11 flex-wrap items-center gap-3"><label className="flex items-center gap-3"><input type="radio" name="version_scope" value="fixed" checked={versionScope === 'fixed'} onChange={() => setVersionScope('fixed')} /> Fixed version ID</label><input aria-label="Fixed timetable version ID" name="version_id" type="number" min="1" required={versionScope === 'fixed'} disabled={versionScope !== 'fixed'} className="w-36 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 disabled:opacity-60" /></div></fieldset>
      <div className="grid gap-4 sm:grid-cols-3"><label className="grid gap-1 text-sm">Frequency<select value={frequency} onChange={e => setFrequency(e.target.value as 'weekly' | 'monthly')} className="min-h-11 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2"><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></label><label className="grid gap-1 text-sm">{frequency === 'weekly' ? 'Weekday' : 'Day of month (1–28)'}<select name="day" className="min-h-11 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2">{getRecurrenceDays(frequency).map(({ label, value }) => <option key={label} value={value}>{label}</option>)}</select></label><label className="grid gap-1 text-sm">Local send time<input required name="local_time" type="time" defaultValue="09:00" className="min-h-11 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2" /><span className="text-xs text-[var(--color-text-muted)]">{timezone}</span></label></div>
      <fieldset className="grid gap-2"><legend className="mb-2 font-medium">Recipients ({selected.length} selected)</legend><div className="grid max-h-64 gap-2 overflow-y-auto rounded-lg border border-[var(--color-border)] p-3 sm:grid-cols-2">{recipients.map(person => <label key={person.id} className="flex min-h-11 items-center gap-3 rounded-md p-2 hover:bg-[var(--color-outcome-surface)]"><input type="checkbox" checked={selected.includes(person.id)} onChange={e => setSelected(curr => e.target.checked ? [...curr, person.id] : curr.filter(id => id !== person.id))} /><span>{person.email}<span className="ml-2 text-xs text-[var(--color-text-muted)]">{person.role}</span></span></label>)}</div></fieldset>
      <label className="flex items-start gap-3 text-sm"><input required name="consent" type="checkbox" className="mt-1" /><span>I confirm recipients are authorized for scheduled institutional analytics evidence by email.</span></label><button disabled={busy || selected.length === 0} className="min-h-11 w-fit rounded-lg bg-[var(--color-primary)] px-5 font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : 'Create and activate schedule'}</button>
    </form>
    <section className="grid gap-4" aria-labelledby="existing-reports"><h2 id="existing-reports" className="text-xl font-semibold">Schedules and evidence history</h2>{schedules.length === 0 && <p className="rounded-xl border border-[var(--color-border)] p-5 text-[var(--color-text-muted)]">No scheduled reports yet.</p>}{schedules.map(schedule => <article key={schedule.id} className="grid gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold">{schedule.frequency === 'weekly' ? `Weekly · ${['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][schedule.day_of_week ?? 0]}` : `Monthly · day ${schedule.day_of_month}`} at {schedule.local_time} ({schedule.timezone})</h3><p className="text-sm text-[var(--color-text-muted)]">{schedule.recipient_user_ids.length} recipients · {schedule.follow_current_version ? 'Current version' : `Version ${schedule.version_id}`} · {schedule.status}</p></div><div className="flex gap-2"><button onClick={() => void setStatus(schedule.id, schedule.status === 'ACTIVE' ? 'PAUSED' : 'ACTIVE')} className="min-h-11 rounded-md border border-[var(--color-border)] px-4">{schedule.status === 'ACTIVE' ? 'Pause' : 'Activate'}</button><button onClick={() => { if (window.confirm('Delete this schedule? Past evidence records will be retained.')) void setStatus(schedule.id, 'DELETED'); }} className="min-h-11 rounded-md border border-[var(--color-border)] px-4">Delete</button></div></div><ul className="grid gap-2">{schedule.deliveries.map(d => <li key={d.id} className="rounded-lg bg-[var(--color-outcome-surface)] p-3 text-sm"><span className="font-medium">{d.period_key} · {d.status}</span><span> · {d.delivered_count} delivered / {d.failed_count} failed</span>{d.failure_code && <span> · {d.failure_code === 'PROVIDER_UNAVAILABLE' ? 'Provider unavailable; no email was sent' : d.failure_code}</span>}{d.payload_sha256 && <p className="mt-1 break-all text-xs text-[var(--color-text-muted)]">Evidence payload SHA-256: {d.payload_sha256}</p>}</li>)}</ul></article>)}</section>
  </main>;
}
