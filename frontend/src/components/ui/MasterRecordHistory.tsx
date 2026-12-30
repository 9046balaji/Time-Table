'use client';

import React, { useEffect, useRef, useState } from 'react';
import { timetableApi } from '@/lib/api';
import { getInstitutionTimezone } from '@/lib/dateUtils';
import { MasterHistoryEntry, MasterImpact } from '@/lib/types';

function formatHistoryValue(value: unknown): string {
  if (value === undefined || value === null || value === '') return 'Not set';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'None';
  if (typeof value === 'object') {
    try { return JSON.stringify(value); } catch { return 'Object'; }
  }
  return String(value);
}

export function MasterRecordHistory({ entityType, entityId }: { entityType: string; entityId: number }) {
  const [entries, setEntries] = useState<MasterHistoryEntry[]>([]);
  const [state, setState] = useState<'closed' | 'loading' | 'ready' | 'error'>('closed');
  const [impact, setImpact] = useState<MasterImpact | null>(null);
  const [impactState, setImpactState] = useState<'closed' | 'loading' | 'ready' | 'error'>('closed');
  const [showAllVersions, setShowAllVersions] = useState(false);
  const generation = useRef(0);
  useEffect(() => {
    generation.current += 1;
    setEntries([]); setState('closed'); setImpact(null); setImpactState('closed'); setShowAllVersions(false);
    return () => { generation.current += 1; };
  }, [entityType, entityId]);
  const loadImpact = async () => {
    const request = generation.current;
    setImpactState('loading');
    try { const response = await timetableApi.getMasterImpact(entityType, entityId); if (request !== generation.current) return; setImpact(response.data); setImpactState('ready'); }
    catch { if (request === generation.current) setImpactState('error'); }
  };
  const load = async () => {
    const request = generation.current;
    setState('loading');
    try {
      const response = await timetableApi.getMasterRecordHistory(entityType, entityId);
      if (request !== generation.current) return;
      setEntries(response.data);
      setState('ready');
    } catch {
      if (request === generation.current) setState('error');
    }
  };
  return <section aria-label="Record history" className="mt-4 border-t border-[#e3e8ee] dark:border-[#23252a] pt-4 text-sm">
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" disabled={impactState === 'loading'} onClick={() => void loadImpact()} className="min-h-9 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-3 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] dark:hover:border-[#34373e] transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">{impactState === 'loading' ? 'Checking impact…' : 'Review change impact'}</button>
      <button type="button" disabled={state === 'loading'} onClick={() => state === 'closed' || state === 'error' ? void load() : setState('closed')} className="min-h-9 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-3 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] dark:hover:border-[#34373e] transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">{state === 'loading' ? 'Loading history…' : state === 'ready' ? 'Hide change history' : 'View change history'}</button>
    </div>
    {impactState === 'error' && <p role="alert" className="my-2 text-xs font-medium text-red-700 dark:text-red-300">The dependency preview could not be loaded. Retry before making a destructive change.</p>}
    {impactState === 'ready' && impact && <div className="my-3 rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs space-y-2.5"><p className="text-[#0d253d] dark:text-[#f7f8f8]">{impact.scope}</p><p className="font-semibold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{impact.references.reduce((count, item) => count + item.count, 0)} recorded references · {impact.affected_versions.length} potentially affected timetable versions</p>{impact.references.length > 0 && <div className="flex flex-wrap gap-1.5">{impact.references.map((item) => <span key={item.relationship} className="inline-flex items-center gap-1 rounded-md border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2 py-0.5 tabular-nums text-[#475569] dark:text-[#8a8f98]"><strong className="text-[#0d253d] dark:text-[#f7f8f8]">{item.count}</strong> {item.relationship.replaceAll('_', ' ').replace(/\bid\b/g, '').replace(/\./g, ' → ').trim()}</span>)}</div>}{impact.affected_versions.length > 0 && <div className="space-y-1.5"><div className="flex flex-wrap items-center gap-1">{(showAllVersions ? impact.affected_versions : impact.affected_versions.slice(0, 8)).map((version) => <span key={version.label} className="inline-flex rounded-full border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2 py-0.5 text-[11px] font-medium tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{version.label}{version.is_current ? ' (current)' : ''}</span>)}{impact.affected_versions.length > 8 && <button type="button" onClick={() => setShowAllVersions((v) => !v)} className="ml-1 text-[11px] font-semibold text-[#533afd] dark:text-indigo-300 hover:underline cursor-pointer">{showAllVersions ? 'Show fewer' : `+${impact.affected_versions.length - 8} more`}</button>}</div></div>}</div>}
    {state === 'error' && <p role="alert" className="mt-2 text-xs font-medium text-red-700 dark:text-red-300">Change history could not be loaded. Retry using the button above.</p>}
    {state === 'ready' && (entries.length === 0 ? <p className="mt-2 text-xs text-[#475569] dark:text-[#8a8f98]">No recorded changes for this record yet. Earlier changes may predate history tracking.</p> : <ol className="mt-3 max-h-72 space-y-2.5 overflow-y-auto">{entries.map((entry) => {
      const fields = [...new Set([...Object.keys(entry.before || {}), ...Object.keys(entry.after || {})])].filter((key) => !['created_at', 'updated_at'].includes(key) && !key.startsWith('__') && JSON.stringify(entry.before?.[key]) !== JSON.stringify(entry.after?.[key]));
      return <li key={entry.id} className="rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs space-y-1"><div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold text-[#0d253d] dark:text-[#f7f8f8] capitalize">{entry.action.replace('MASTER_', '').toLowerCase()} · {entry.actor || 'Unknown actor'}</p><span className="tabular-nums text-[11px] text-[#475569] dark:text-[#8a8f98]">{new Date(entry.timestamp).toLocaleString(undefined, { timeZone: getInstitutionTimezone() })} {getInstitutionTimezone()}</span></div><p className="text-[#475569] dark:text-[#8a8f98]">Changed fields: <span className="font-medium text-[#0d253d] dark:text-[#f7f8f8]">{fields.join(', ') || 'Record metadata'}</span></p><p className="text-[11px] text-[#475569] dark:text-[#8a8f98]">Reason: {String(entry.after?.__reason || entry.before?.__reason || 'Not recorded')}</p><details className="pt-1"><summary className="cursor-pointer font-semibold text-[#533afd] dark:text-indigo-300">Compare before and after</summary><dl className="mt-2 space-y-2 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] p-2.5">{fields.map((field) => <div key={field} className="border-b border-[#e3e8ee]/60 dark:border-[#23252a] pb-1.5 last:border-b-0 last:pb-0"><dt className="font-semibold text-[#0d253d] dark:text-[#f7f8f8]">{field}</dt><dd className="mt-0.5 grid gap-1 text-[11px] sm:grid-cols-2"><span className="text-[#475569] dark:text-[#8a8f98]">Before: <code className="font-mono">{formatHistoryValue(entry.before?.[field])}</code></span><span className="text-[#0d253d] dark:text-[#f7f8f8]">After: <code className="font-mono">{formatHistoryValue(entry.after?.[field])}</code></span></dd></div>)}</dl></details></li>;
    })}</ol>)}
  </section>;
}
