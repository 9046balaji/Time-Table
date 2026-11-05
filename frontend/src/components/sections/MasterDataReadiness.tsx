'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { timetableApi } from '@/lib/api';
import { MasterReadiness } from '@/lib/types';

export function MasterDataReadiness() {
  const [data, setData] = useState<MasterReadiness | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const load = async () => {
    setBusy(true); setError(false); setOpen(true);
    try { setData((await timetableApi.getMasterReadiness()).data); } catch { setError(true); }
    finally { setBusy(false); }
  };
  return <section aria-label="Master data readiness" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-sm font-semibold text-slate-900 dark:text-white">Data readiness</h2><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Check saved curriculum coverage, instructor references, cohort venues and required protections.</p></div><button type="button" disabled={busy} onClick={() => void load()} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-slate-700">{busy ? 'Checking…' : data ? 'Refresh checks' : 'Check master data'}</button></div>
    {error && <p role="alert" className="mt-3 text-sm text-red-700 dark:text-red-300">The checks could not be loaded. Use the button above to retry.</p>}
    {open && data && <div className="mt-3 space-y-3"><p role="status" className="text-sm text-slate-700 dark:text-slate-200">{data.issues.length} issues found · {Object.entries(data.counts).map(([key, value]) => `${value} ${key}`).join(' · ')}</p>{data.issues.length === 0 ? <p className="text-sm text-slate-600 dark:text-slate-300">No issues found by these checks. Validate the generated timetable separately before publication.</p> : <ul className="max-h-80 divide-y divide-slate-200 overflow-y-auto dark:divide-slate-800">{data.issues.map((issue, index) => <li key={`${issue.code}-${issue.entity_id}-${index}`} className="flex flex-col gap-2 py-3 text-sm sm:flex-row sm:items-center sm:justify-between"><p className="text-slate-700 dark:text-slate-200">{issue.severity === 'error' ? 'Needs attention: ' : ''}{issue.message}</p><Link href={`/configure?tab=${issue.tab}${issue.tab === 'assignments' && issue.entity_id ? `&section_id=${issue.entity_id}` : ''}`} className="inline-flex min-h-10 shrink-0 items-center rounded-lg border border-slate-300 px-3 font-semibold text-slate-800 dark:border-slate-700 dark:text-slate-100">Review record</Link></li>)}</ul>}<button type="button" onClick={() => setOpen(false)} className="min-h-10 text-sm font-semibold text-slate-600 dark:text-slate-300">Hide checks</button></div>}
  </section>;
}
