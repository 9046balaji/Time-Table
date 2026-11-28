'use client';
import { authenticatedFetch } from '@/lib/auth';

import { useEffect, useState } from 'react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { AdvancedDiagnostics, EntitySelect } from './StudioUI';
import { StudioResultsTable } from './StudioResultsTable';
import { FileText, RefreshCw, AlertTriangle } from 'lucide-react';

type Row = Record<string, string | number>;
type Version = { id: number; version_label?: string };
const reports = [
  { value: 'coverage', label: 'Course backup coverage' },
  { value: 'faculty', label: 'Faculty workload and free periods' },
  { value: 'curriculum', label: 'Curriculum fulfilment' },
  { value: 'rooms', label: 'Room utilisation' },
  { value: 'protected', label: 'Protected periods' },
  { value: 'comparison', label: 'Saved version comparison' },
];

export function StudioOperations({ versionId }: { versionId?: number }) {
  const [kind, setKind] = useState('coverage');
  const [compare, setCompare] = useState('');
  const [section, setSection] = useState('');
  const [versions, setVersions] = useState<Version[]>([]);
  const [result, setResult] = useState<{ title: string; rows: Row[] } | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void timetableApi
      .getVersions()
      .then((r) => setVersions(Array.isArray(r.data) ? r.data : []))
      .catch(() => setVersions([]));
  }, []);

  useEffect(() => {
    setResult(null);
  }, [versionId, kind, compare, section]);

  async function run() {
    if (!versionId) return;
    setBusy(true);
    setError('');
    setResult(null);
    try {
      const params = new URLSearchParams({ kind, version_id: String(versionId) });
      if (kind !== 'faculty' && section.trim()) params.set('scope', section.trim());
      if (kind === 'comparison') params.set('compare_id', compare);
      const response = await authenticatedFetch(getApiBaseUrl() + '/api/v1/agent/reports/operations?' + params);
      const data = (await response.json()) as { rows?: Row[]; detail?: string };
      if (!response.ok) throw new Error(data.detail || 'Could not load report.');
      setResult({ title: reports.find((r) => r.value === kind)?.label || 'Report', rows: data.rows || [] });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load report.');
    } finally {
      setBusy(false);
    }
  }

  const columns = Object.keys(result?.rows[0] || {}).map((key) => ({
    key,
    label: key,
    value: (row: Row) => row[key] ?? '',
  }));

  return (
    <AdvancedDiagnostics title="Operational reports">
      <div className="space-y-4">
        <div className="flex flex-wrap items-end gap-3 p-3.5 bg-muted/30 rounded-2xl border border-border">
          <EntitySelect label="Report" value={kind} onChange={setKind} options={reports} disabled={busy} />
          {kind !== 'faculty' && (
            <div className="flex flex-col gap-1.5 flex-1 min-w-[170px]">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                Section (optional)
              </label>
              <input
                disabled={busy}
                value={section}
                onChange={(e) => setSection(e.target.value)}
                placeholder="All sections"
                className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary disabled:opacity-50"
              />
            </div>
          )}
          {kind === 'comparison' && (
            <EntitySelect
              label="Compare with"
              value={compare}
              onChange={setCompare}
              disabled={busy}
              options={[
                { value: '', label: 'Choose a version' },
                ...versions
                  .filter((v) => v.id !== versionId)
                  .map((v) => ({ value: String(v.id), label: v.version_label || 'V' + v.id })),
              ]}
            />
          )}
          <button
            type="button"
            disabled={busy || !versionId || (kind === 'comparison' && !compare)}
            onClick={() => void run()}
            className="px-4 py-2 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-bold text-xs transition-all flex items-center gap-1.5 shadow-xs cursor-pointer disabled:opacity-50"
          >
            {busy ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
            <span>{busy ? 'Loading...' : 'View report'}</span>
          </button>
        </div>

        {error && (
          <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-700 dark:text-red-300 flex items-center gap-2" role="alert">
            <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {result &&
          (result.rows.length ? (
            <StudioResultsTable
              key={result.title}
              title={result.title}
              filename="VFSTR_operational_report"
              rows={result.rows}
              columns={columns}
            />
          ) : (
            <p className="text-xs text-muted-foreground py-2">No records match these selections.</p>
          ))}
      </div>
    </AdvancedDiagnostics>
  );
}
