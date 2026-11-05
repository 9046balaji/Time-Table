'use client';

import React, { useEffect, useRef, useState } from 'react';
import { timetableApi } from '@/lib/api';
import { MasterHistoryEntry, MasterImpact } from '@/lib/types';

export function MasterRecordHistory({ entityType, entityId }: { entityType: string; entityId: number }) {
  const [entries, setEntries] = useState<MasterHistoryEntry[]>([]);
  const [state, setState] = useState<'closed' | 'loading' | 'ready' | 'error'>('closed');
  const [impact, setImpact] = useState<MasterImpact | null>(null);
  const [impactState, setImpactState] = useState<'closed' | 'loading' | 'ready' | 'error'>('closed');
  const generation = useRef(0);
  useEffect(() => {
    generation.current += 1;
    setEntries([]); setState('closed'); setImpact(null); setImpactState('closed');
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
  return <section aria-label="Record history" className="mt-4 border-t border-slate-200 pt-4 text-sm dark:border-slate-800">
    <button type="button" disabled={impactState === 'loading'} onClick={() => void loadImpact()} className="mb-2 mr-2 min-h-10 rounded-lg border border-slate-300 px-3 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-slate-700">{impactState === 'loading' ? 'Checking impact…' : 'Review change impact'}</button>
    {impactState === 'error' && <p role="alert" className="my-2 text-red-700 dark:text-red-300">The dependency preview could not be loaded. Retry before making a destructive change.</p>}
    {impactState === 'ready' && impact && <div className="my-3 rounded-lg bg-slate-50 p-3 dark:bg-slate-800"><p>{impact.scope}</p><p className="mt-2 font-semibold">{impact.references.reduce((count, item) => count + item.count, 0)} recorded references · {impact.affected_versions.length} potentially affected timetable versions</p><ul className="mt-2 list-inside list-disc">{impact.references.map((item) => <li key={item.relationship}>{item.count} · {item.relationship.replaceAll('_', ' ')}</li>)}</ul>{impact.affected_versions.length > 0 && <p className="mt-2">Versions: {impact.affected_versions.map((version) => `${version.label}${version.is_current ? ' (current)' : ''}`).join(', ')}</p>}</div>}
    <button type="button" disabled={state === 'loading'} onClick={() => state === 'closed' || state === 'error' ? void load() : setState('closed')} className="min-h-10 rounded-lg border border-slate-300 px-3 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-slate-700">{state === 'loading' ? 'Loading history…' : state === 'ready' ? 'Hide change history' : 'View change history'}</button>
    {state === 'error' && <p role="alert" className="mt-2 text-red-700 dark:text-red-300">Change history could not be loaded. Retry using the button above.</p>}
    {state === 'ready' && (entries.length === 0 ? <p className="mt-2 text-slate-600 dark:text-slate-300">No recorded changes for this record yet. Earlier changes may predate history tracking.</p> : <ol className="mt-3 max-h-72 space-y-3 overflow-y-auto">{entries.map((entry) => {
      const fields = [...new Set([...Object.keys(entry.before || {}), ...Object.keys(entry.after || {})])].filter((key) => !['created_at', 'updated_at'].includes(key) && !key.startsWith('__') && JSON.stringify(entry.before?.[key]) !== JSON.stringify(entry.after?.[key]));
      return <li key={entry.id} className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800"><p className="font-semibold">{entry.action.replace('MASTER_', '').toLowerCase()} · {entry.actor || 'Unknown actor'}</p><p className="text-xs text-slate-500 dark:text-slate-400">{new Date(entry.timestamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST</p><p className="mt-1 text-slate-600 dark:text-slate-300">Changed fields: {fields.join(', ') || 'Record metadata'}</p><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Reason: {String(entry.after?.__reason || entry.before?.__reason || 'Not recorded')}</p><details className="mt-2"><summary className="min-h-8 cursor-pointer font-semibold">Compare before and after</summary><dl className="mt-2 space-y-2">{fields.map((field) => <div key={field}><dt className="font-semibold">{field}</dt><dd className="break-words text-xs text-slate-600 dark:text-slate-300">Before: {JSON.stringify(entry.before?.[field]) ?? 'Not present'}<br />After: {JSON.stringify(entry.after?.[field]) ?? 'Not present'}</dd></div>)}</dl></details></li>;
    })}</ol>)}
  </section>;
}
