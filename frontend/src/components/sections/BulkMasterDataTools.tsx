"use client";

import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useState } from "react";
import { Download, FileUp, RefreshCw, ShieldCheck } from "lucide-react";
import { timetableApi } from "@/lib/api";
import { BulkMasterStateEditor } from './BulkMasterStateEditor';
import { CSVImportPreview, CSVImportResult, MasterImportEntity } from "@/lib/types";

const entities: Array<{ id: MasterImportEntity; label: string }> = [
  { id: "faculty", label: "Faculty" },
  { id: "rooms", label: "Venues & labs" },
  { id: "subjects", label: "Curriculum courses" },
  { id: "sections", label: "Student sections" },
  { id: "assignments", label: "Section-course faculty assignments" },
];

function errorMessage(error: unknown): string {
  return formatApiError(error);
}

function downloadBlob(blob: Blob, filename: string) {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(url);
}

export function BulkMasterDataTools() {
  const [entity, setEntity] = useState<MasterImportEntity>("faculty");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<CSVImportPreview | null>(null);
  const [result, setResult] = useState<CSVImportResult | null>(null);
  const [busy, setBusy] = useState<"preview" | "commit" | "template" | "export" | null>(null);
  const [error, setError] = useState<string | null>(null);
  usePendingMasterMutation(busy === 'commit');

  const downloadTemplate = async () => {
    setBusy("template");
    setError(null);
    try {
      const response = await timetableApi.downloadCSVTemplate(entity);
      downloadBlob(response.data, `${entity}-template.csv`);
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  const runPreview = async () => {
    if (!file || busy) return;
    setBusy("preview");
    setError(null);
    setResult(null);
    try {
      const response = await timetableApi.previewCSV(entity, file);
      setPreview(response.data);
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
      setPreview(null);
    } finally {
      setBusy(null);
    }
  };

  const commitImport = async () => {
    if (!file || !preview?.can_commit || busy || result?.success) return;
    setBusy("commit");
    setError(null);
    try {
      const response = await timetableApi.importCSVData(entity, file);
      setResult(response.data);
      if (!response.data.success) setError(response.data.errors.join(" ") || response.data.message);
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  const exportBackup = async () => {
    setBusy("export");
    setError(null);
    try {
      const response = await timetableApi.exportMasterData();
      downloadBlob(response.data, "vfstr-master-data-backup.json");
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="space-y-4" aria-labelledby="bulk-master-title">
      <header className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
        <h2 id="bulk-master-title" className="text-base font-bold text-slate-900 dark:text-white">Bulk import &amp; master-data backup</h2>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Preview every row, correct duplicates and invalid references, then commit the whole file as one transaction.</p>
      </header>

      {error && <p role="alert" className="rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200">{error}</p>}
      {result?.success && <p role="status" aria-live="polite" className="rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50 dark:bg-emerald-950/30 p-3 text-sm text-emerald-800 dark:text-emerald-200">{result.message}</p>}

      <div className="grid gap-4 xl:grid-cols-2">
        <article className="space-y-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <div><h3 className="font-bold text-slate-900 dark:text-white">Import CSV</h3><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Supported entities: faculty, venues, courses, sections, and new section-course faculty mappings.</p></div>
          <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Entity
            <select disabled={busy !== null} value={entity} onChange={(event) => { setEntity(event.target.value as MasterImportEntity); setFile(null); setPreview(null); setResult(null); setError(null); }} className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm font-normal text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">
              {entities.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select>
          </label>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void downloadTemplate()} disabled={busy !== null} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 px-3 text-sm font-semibold text-slate-800 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><Download className="h-4 w-4" />{busy === "template" ? "Preparing…" : "Download CSV template"}</button>
          </div>
          <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Choose CSV file
            <input disabled={busy !== null} type="file" accept=".csv,text/csv" onChange={(event) => { setFile(event.target.files?.[0] || null); setPreview(null); setResult(null); setError(null); }} className="mt-1 block min-h-11 w-full cursor-pointer rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 dark:file:bg-slate-800 file:px-3 file:py-1.5 file:font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500" />
          </label>
          {file && <p className="text-sm text-slate-600 dark:text-slate-300">Selected file: <span className="font-semibold">{file.name}</span> · {(file.size / 1024).toFixed(1)} KB</p>}
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void runPreview()} disabled={!file || busy !== null} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><RefreshCw className={`h-4 w-4 ${busy === "preview" ? "animate-spin" : ""}`} />{busy === "preview" ? "Checking rows…" : "Preview import"}</button>
            <button type="button" onClick={() => void commitImport()} disabled={!preview?.can_commit || busy !== null || result?.success === true} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-blue-700 px-3 text-sm font-semibold text-blue-800 dark:text-blue-200 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><FileUp className="h-4 w-4" />{busy === "commit" ? "Committing…" : "Commit validated import"}</button>
          </div>
          {preview && <div className="space-y-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/60 p-3">
            <p role="status" className="text-sm font-semibold text-slate-900 dark:text-white">Preview: {preview.valid_count} of {preview.total_rows} rows valid. {preview.can_commit ? "Ready to commit." : "Fix every reported issue; no rows will be written yet."}</p>
            {preview.accepted_rows.length > 0 && <p className="text-xs text-slate-600 dark:text-slate-300">Accepted row numbers: {preview.accepted_rows.join(", ")}</p>}
            {preview.errors.length > 0 && <ul className="max-h-48 list-inside list-disc space-y-1 overflow-auto text-sm text-red-800 dark:text-red-200" aria-label="CSV row errors">{preview.errors.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>}
          </div>}
        </article>

        <article className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <div><h3 className="font-bold text-slate-900 dark:text-white">Export master-data snapshot</h3><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Download current master records and curriculum links with stable IDs for review and archival.</p></div>
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/60 p-3 text-sm text-slate-700 dark:text-slate-200">
            <p className="flex items-center gap-2 font-semibold"><ShieldCheck className="h-4 w-4" />Included records</p>
            <p className="mt-1 text-xs">Departments, branches, academic years, faculty, rooms, subjects, sections, section-course faculty links, combined cohorts, protected-time locks, and time slots.</p>
          </div>
          <button type="button" onClick={() => void exportBackup()} disabled={busy !== null} className="inline-flex min-h-11 items-center justify-center gap-2 self-start rounded-lg border border-slate-300 dark:border-slate-700 px-3 text-sm font-semibold text-slate-800 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><Download className="h-4 w-4" />{busy === "export" ? "Exporting…" : "Download JSON snapshot"}</button>
        </article>
      </div>
      <BulkMasterStateEditor />
    </section>
  );
}
