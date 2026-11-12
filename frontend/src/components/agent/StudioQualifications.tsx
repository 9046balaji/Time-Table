'use client';
import { authenticatedFetch } from '@/lib/auth';
import { useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { AdvancedDiagnostics } from './StudioUI';
import { RefreshCw, Save, CheckCircle2, AlertTriangle, FileCode } from 'lucide-react';

export function StudioQualifications() {
  const [draft, setDraft] = useState('[]');
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState(false);

  async function request(save = false) {
    setBusy(true);
    setMessage('');
    setError(false);
    try {
      const token = typeof window !== 'undefined' ? localStorage.getItem('token') : null;
      const response = await authenticatedFetch(getApiBaseUrl() + '/api/v1/agent/substitute/qualifications', {
        method: save ? 'PUT' : 'GET',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: 'Bearer ' + token } : {}),
        },
        ...(save ? { body: JSON.stringify({ records: JSON.parse(draft) }) } : {}),
      });
      const data = (await response.json()) as { records?: unknown[]; detail?: string };
      if (!response.ok) throw new Error(data.detail || 'Could not load qualifications.');
      setDraft(JSON.stringify(data.records || [], null, 2));
      setLoaded(true);
      if (save) setMessage('Approved qualifications saved. Run a new substitute search to use them.');
    } catch (e) {
      setError(true);
      setMessage(e instanceof Error ? e.message : 'Could not update qualifications.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdvancedDiagnostics title="Coordinator-approved qualifications">
      <div className="space-y-3 text-xs">
        <p className="text-muted-foreground">
          Approve a faculty member to cover a course using the faculty ID and exact subject code. These records are checked alongside existing teaching assignments.
        </p>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void request()}
            className="px-3.5 py-1.5 rounded-xl border border-border bg-card hover:bg-muted font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-primary ${busy ? 'animate-spin' : ''}`} />
            <span>Load approved qualifications</span>
          </button>
        </div>

        {loaded && (
          <div className="space-y-3 pt-2">
            <div className="flex flex-col gap-1.5">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                <FileCode className="w-3.5 h-3.5 text-primary" />
                Qualification records (JSON)
              </label>
              <textarea
                rows={6}
                value={draft}
                disabled={busy}
                onChange={(e) => setDraft(e.target.value)}
                placeholder='[{"faculty_id":123,"subject":"COURSE_CODE"}]'
                className="w-full bg-card border border-border text-foreground font-mono rounded-xl p-3 text-xs shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary disabled:opacity-50"
              />
            </div>

            <button
              type="button"
              disabled={busy}
              onClick={() => {
                if (window.confirm('Replace the approved qualification list with these records?')) void request(true);
              }}
              className="px-4 py-2 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-bold text-xs transition-all flex items-center gap-1.5 shadow-xs cursor-pointer disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              <span>Save approved qualifications</span>
            </button>
          </div>
        )}

        {message && (
          <div
            role={error ? 'alert' : 'status'}
            className={`p-3 rounded-xl border flex items-center gap-2 font-semibold text-xs ${
              error
                ? 'bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300'
                : 'bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300'
            }`}
          >
            {error ? <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" /> : <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />}
            <span>{message}</span>
          </div>
        )}
      </div>
    </AdvancedDiagnostics>
  );
}
