'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Layers, Plus, Trash2 } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';
import { authenticatedFetch } from '@/lib/auth';

interface ExportProfileItem {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  section_ids: number[];
  is_active: boolean;
}

interface SectionOption {
  id: number;
  name: string;
}

interface ExportProfilesPanelProps {
  sections: SectionOption[];
}

export function ExportProfilesPanel({ sections }: ExportProfilesPanelProps) {
  const [profiles, setProfiles] = useState<ExportProfileItem[]>([]);
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadProfiles = useCallback(async () => {
    try {
      const res = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/export/profiles`);
      if (!res.ok) {
        setProfiles([]);
        return;
      }
      const data = await res.json();
      setProfiles(Array.isArray(data) ? data : []);
    } catch {
      setProfiles([]);
    }
  }, []);

  useEffect(() => {
    void loadProfiles();
  }, [loadProfiles]);

  const toggleSection = (id: number) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim() || !name.trim() || selectedIds.length === 0) {
      setError('Enter a profile code, name, and select at least one section.');
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/export/profiles`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: code.trim().toUpperCase(),
          name: name.trim(),
          section_ids: selectedIds,
          is_active: true,
        }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError((errBody as { detail?: string }).detail || 'Could not save export profile.');
        return;
      }
      setCode('');
      setName('');
      setSelectedIds([]);
      setNotice('Saved export profile.');
      await loadProfiles();
    } catch {
      setError('Could not save export profile.');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      const res = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/export/profiles/${id}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        setError('Could not delete export profile.');
        return;
      }
      await loadProfiles();
    } catch {
      setError('Could not delete export profile.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900/70 space-y-4">
      <div className="flex items-center gap-2">
        <Layers className="w-4 h-4 text-indigo-600 dark:text-indigo-400" aria-hidden="true" />
        <h2 className="text-sm font-bold text-slate-900 dark:text-white">
          Saved Multi-Section Export Profiles
        </h2>
      </div>
      <p className="text-xs text-slate-600 dark:text-slate-400">
        Define reusable section bundles for your institution (for example, a year group or programme cohort).
      </p>

      {error && (
        <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200">
          {notice}
        </p>
      )}

      <form onSubmit={handleCreate} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
            Profile code
            <input
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. YR2_CS"
              maxLength={40}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
            Display name
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Year 2 Computer Science"
              maxLength={120}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
            />
          </label>
        </div>

        {sections.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {sections.map((sec) => {
              const checked = selectedIds.includes(sec.id);
              return (
                <button
                  key={sec.id}
                  type="button"
                  onClick={() => toggleSection(sec.id)}
                  aria-pressed={checked}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-semibold cursor-pointer ${
                    checked
                      ? 'border-indigo-600 bg-indigo-600 text-white'
                      : 'border-slate-300 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200'
                  }`}
                >
                  {sec.name}
                </button>
              );
            })}
          </div>
        )}

        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" aria-hidden="true" />
          Save Export Profile
        </button>
      </form>

      {profiles.length > 0 && (
        <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {profiles.map((p) => (
            <li key={p.id} className="flex items-center justify-between py-2 text-xs">
              <div>
                <span className="font-bold text-slate-900 dark:text-white">{p.code}</span>
                <span className="ml-2 text-slate-600 dark:text-slate-400">
                  {p.name} ({p.section_ids.length} sections)
                </span>
              </div>
              <button
                type="button"
                onClick={() => void handleDelete(p.id)}
                disabled={busy}
                aria-label={`Delete export profile ${p.code}`}
                className="inline-flex items-center gap-1 rounded-md border border-red-200 px-2 py-1 text-red-700 hover:bg-red-50 dark:border-red-900 dark:text-red-300 dark:hover:bg-red-950/40 cursor-pointer"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
