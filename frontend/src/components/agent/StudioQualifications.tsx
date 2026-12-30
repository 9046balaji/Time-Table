'use client';
import { authenticatedFetch } from '@/lib/auth';
import { useEffect, useMemo, useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { RefreshCw, Save, CheckCircle2, AlertTriangle, Plus, Trash2, Search, FileCode } from 'lucide-react';

export interface QualificationRecord {
  faculty_id: number;
  subject: string;
}

interface FacultyOption {
  id: number;
  name: string;
  department?: string;
}

interface SubjectOption {
  code: string;
  name?: string;
}

export function StudioQualifications({
  facultyOptions = [],
  subjectOptions = [],
}: {
  facultyOptions?: FacultyOption[];
  subjectOptions?: SubjectOption[];
}) {
  const [records, setRecords] = useState<QualificationRecord[]>([]);
  const [rawDraft, setRawDraft] = useState('[]');
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState(false);

  const [newFacultyId, setNewFacultyId] = useState('');
  const [newSubjectCode, setNewSubjectCode] = useState('');
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState<'faculty' | 'subject'>('faculty');

  const facultyById = useMemo(() => {
    const map = new Map<number, FacultyOption>();
    for (const f of facultyOptions) map.set(Number(f.id), f);
    return map;
  }, [facultyOptions]);

  const subjectByCode = useMemo(() => {
    const map = new Map<string, SubjectOption>();
    for (const s of subjectOptions) map.set(String(s.code), s);
    return map;
  }, [subjectOptions]);

  const syncRecords = (next: QualificationRecord[], markDirty = true) => {
    setRecords(next);
    setRawDraft(JSON.stringify(next, null, 2));
    if (markDirty) setDirty(true);
  };

  async function loadQualifications() {
    setBusy(true);
    setMessage('');
    setError(false);
    try {
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/agent/substitute/qualifications`);
      const data = (await response.json()) as { records?: QualificationRecord[]; detail?: string };
      if (!response.ok) throw new Error(data.detail || 'Could not load qualifications.');
      const next = Array.isArray(data.records) ? data.records : [];
      syncRecords(next, false);
      setDirty(false);
      setLoaded(true);
    } catch (e) {
      setError(true);
      setMessage(e instanceof Error ? e.message : 'Could not load qualifications.');
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void loadQualifications();
  }, []);

  async function saveQualifications(overrideRecords?: QualificationRecord[]) {
    const payload = overrideRecords ?? records;
    setBusy(true);
    setMessage('');
    setError(false);
    try {
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/agent/substitute/qualifications`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ records: payload }),
      });
      const data = (await response.json()) as { records?: QualificationRecord[]; detail?: string };
      if (!response.ok) throw new Error(data.detail || 'Could not save qualifications.');
      const next = Array.isArray(data.records) ? data.records : payload;
      syncRecords(next, false);
      setDirty(false);
      setMessage(`Saved ${next.length} approved qualification${next.length === 1 ? '' : 's'}.`);
    } catch (e) {
      setError(true);
      setMessage(e instanceof Error ? e.message : 'Could not save qualifications.');
    } finally {
      setBusy(false);
    }
  }

  const handleAdd = () => {
    const fid = Number(newFacultyId);
    const code = newSubjectCode.trim();
    if (!Number.isInteger(fid) || fid <= 0 || !code) {
      setError(true);
      setMessage('Select both a faculty member and a subject.');
      return;
    }
    if (records.some((r) => r.faculty_id === fid && r.subject === code)) {
      setError(true);
      setMessage('That faculty-subject approval already exists.');
      return;
    }
    setError(false);
    setMessage('');
    syncRecords([...records, { faculty_id: fid, subject: code }]);
    setNewSubjectCode('');
  };

  const handleRemove = (fid: number, code: string) => {
    syncRecords(records.filter((r) => !(r.faculty_id === fid && r.subject === code)));
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return [...records]
      .filter((r) => {
        if (!q) return true;
        const facName = facultyById.get(r.faculty_id)?.name || '';
        const subName = subjectByCode.get(r.subject)?.name || '';
        return (
          facName.toLowerCase().includes(q) ||
          String(r.faculty_id).includes(q) ||
          r.subject.toLowerCase().includes(q) ||
          subName.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        if (sortBy === 'subject') return a.subject.localeCompare(b.subject);
        const fa = facultyById.get(a.faculty_id)?.name || String(a.faculty_id);
        const fb = facultyById.get(b.faculty_id)?.name || String(b.faculty_id);
        return fa.localeCompare(fb);
      });
  }, [records, search, sortBy, facultyById, subjectByCode]);

  return (
    <div className="space-y-3 text-xs">
      {/* Add row */}
      <div className="flex flex-wrap items-end gap-2 p-2.5 rounded-xl bg-muted/40 border border-border">
        <div className="flex flex-col gap-1 flex-1 min-w-[160px]">
          <label htmlFor="qual-faculty" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
            Faculty
          </label>
          <select
            id="qual-faculty"
            value={newFacultyId}
            onChange={(e) => setNewFacultyId(e.target.value)}
            disabled={busy}
            className="h-9 rounded-lg border border-border bg-card px-2.5 text-xs font-semibold text-foreground"
          >
            <option value="">Select faculty…</option>
            {facultyOptions
              .slice()
              .sort((a, b) => a.name.localeCompare(b.name))
              .map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} (#{f.id})
                </option>
              ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 flex-1 min-w-[160px]">
          <label htmlFor="qual-subject" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
            Subject
          </label>
          <select
            id="qual-subject"
            value={newSubjectCode}
            onChange={(e) => setNewSubjectCode(e.target.value)}
            disabled={busy}
            className="h-9 rounded-lg border border-border bg-card px-2.5 text-xs font-semibold text-foreground"
          >
            <option value="">Select subject…</option>
            {subjectOptions
              .slice()
              .sort((a, b) => a.code.localeCompare(b.code))
              .map((s) => (
                <option key={s.code} value={s.code}>
                  {s.code}{s.name ? ` · ${s.name}` : ''}
                </option>
              ))}
          </select>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            disabled={busy || !newFacultyId || !newSubjectCode}
            onClick={handleAdd}
            className="h-9 px-3 rounded-lg bg-primary hover:bg-primary-hover text-primary-foreground font-bold text-xs inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" /> Add
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={() => void loadQualifications()}
            className="h-9 px-3 rounded-lg border border-border bg-card hover:bg-muted text-foreground font-bold text-xs inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} /> Reload
          </button>

          <button
            type="button"
            disabled={busy || !dirty}
            onClick={() => void saveQualifications()}
            className="h-9 px-3 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-xs inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
          >
            <Save className="w-3.5 h-3.5" /> Save{dirty ? ' *' : ''}
          </button>
        </div>
      </div>

      {/* Filter & sort bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative flex-1 min-w-[180px] max-w-xs">
          <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
          <input
            type="text"
            aria-label="Filter approved qualifications"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter faculty or subject…"
            className="w-full h-9 !pl-8 !pr-3 rounded-lg border border-border bg-card text-xs text-foreground placeholder:text-slate-500"
          />
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold text-muted-foreground">{filtered.length} approved</span>
          <select
            aria-label="Sort qualifications"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'faculty' | 'subject')}
            className="h-9 rounded-lg border border-border bg-card px-2.5 text-xs font-bold text-foreground"
          >
            <option value="faculty">Sort: Faculty A–Z</option>
            <option value="subject">Sort: Subject A–Z</option>
          </select>
        </div>
      </div>

      {/* Clean table */}
      {loaded && filtered.length === 0 ? (
        <div className="p-4 rounded-xl border border-dashed border-border text-center text-muted-foreground">
          No approved overrides yet. Add one above to authorize backup faculty.
        </div>
      ) : (
        <div className="overflow-x-auto max-h-56 overflow-y-auto rounded-xl border border-border bg-card">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 bg-muted/90 text-[10px] font-black uppercase tracking-wider text-slate-600 dark:text-slate-400 border-b border-border">
              <tr>
                <th className="py-2 px-3">Faculty</th>
                <th className="py-2 px-3">Subject</th>
                <th className="py-2 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((r) => {
                const fac = facultyById.get(r.faculty_id);
                const sub = subjectByCode.get(r.subject);
                return (
                  <tr key={`${r.faculty_id}-${r.subject}`} className="hover:bg-muted/40">
                    <td className="py-2 px-3 font-semibold text-foreground">
                      {fac ? fac.name : `Faculty #${r.faculty_id}`}
                      {fac?.department && <span className="ml-1.5 text-[10px] text-muted-foreground">· {fac.department}</span>}
                    </td>
                    <td className="py-2 px-3 font-mono font-bold text-foreground">
                      {r.subject}
                      {sub?.name && <span className="ml-1.5 font-sans font-normal text-[11px] text-muted-foreground">{sub.name}</span>}
                    </td>
                    <td className="py-2 px-3 text-right">
                      <button
                        type="button"
                        aria-label={`Remove ${fac?.name || r.faculty_id} for ${r.subject}`}
                        onClick={() => handleRemove(r.faculty_id, r.subject)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-rose-700 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 font-bold text-[11px] cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" /> Remove
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Optional Advanced JSON fallback */}
      <details className="rounded-xl border border-border bg-muted/20 p-2.5">
        <summary className="cursor-pointer font-bold text-muted-foreground flex items-center gap-1.5 select-none">
          <FileCode className="w-3.5 h-3.5 text-primary" /> Bulk edit (JSON)
        </summary>
        <div className="mt-2 space-y-2">
          <textarea
            aria-label="Qualification records JSON"
            rows={4}
            value={rawDraft}
            disabled={busy}
            onChange={(e) => {
              setRawDraft(e.target.value);
              try {
                const parsed = JSON.parse(e.target.value);
                if (Array.isArray(parsed)) {
                  setRecords(parsed);
                  setDirty(true);
                  setError(false);
                }
              } catch {
                // Keep typing until valid JSON
              }
            }}
            className="w-full bg-card border border-border text-foreground font-mono rounded-lg p-2 text-xs"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              try {
                const parsed = JSON.parse(rawDraft);
                if (!Array.isArray(parsed)) throw new Error('JSON must be an array.');
                void saveQualifications(parsed);
              } catch (e) {
                setError(true);
                setMessage(e instanceof Error ? e.message : 'Invalid JSON.');
              }
            }}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 text-white font-bold text-xs cursor-pointer"
          >
            Apply &amp; save JSON
          </button>
        </div>
      </details>

      {message && (
        <div
          role={error ? 'alert' : 'status'}
          className={`p-2.5 rounded-xl border flex items-center gap-2 font-semibold text-xs ${
            error
              ? 'bg-red-500/10 border-red-500/30 text-red-700 dark:text-red-300'
              : 'bg-emerald-500/10 border-emerald-500/30 text-emerald-800 dark:text-emerald-300'
          }`}
        >
          {error ? <AlertTriangle className="w-4 h-4 shrink-0" /> : <CheckCircle2 className="w-4 h-4 shrink-0" />}
          <span>{message}</span>
        </div>
      )}
    </div>
  );
}
